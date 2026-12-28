"""J09 / US08. Evaluate the frozen text engine on J02's fictional F03 pools.

No network by default. Only --live can collect predictions. Only --report reads
the answer key. Run this file from the LostLink checkout with Python -I -B.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import warnings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = Path.home() / "LostLink-J09-108"
sys.path[:0] = [str(HERE), str(ROOT / "backend")]

import matching_engine
import matching_gemini
import score

# Immutable J02 inputs. Normalize only line endings for Windows checkouts.
FROZEN = {
    "cases.json": "f30d265e5709ea9815df172e2eb98b8b2972d38942d9d0c1506eb252a1e53812",
    "pools.json": "140fa28a2a4b209d1af52bf481c70874c9a2dda0d532f09116d2f46835150167",
    "expected.csv": "410d19208a3a429dfe468fa2ec6cf416789ff1bddf6593caf1a33fa28709230c",
}
ENGINE = ("matching_gemini", "matching_engine", "matching_validation",
          "matching_key", "matching_text")
INVALID = {"invalid_evidence", "invalid_gemini_response", "invalid_match",
           "invalid_candidate", "response_too_large"}
RETRYABLE = {"running", "interrupted", "error"}
PAUSE = 13  # Conservative local pacing. Quotas vary by project.


class Stop(Exception):
    """Only static, non-sensitive messages can be displayed by the CLI."""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(data):
    return sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def dataset_file(name):
    data = (HERE / name).read_bytes()
    if digest(data) != FROZEN[name]:
        raise Stop("Fichier J02 different | " + name)
    return data.decode("utf-8")


def inputs():
    rows = json.loads(dataset_file("cases.json"))
    cases = {row["case_id"]: row for row in rows}
    pools = json.loads(dataset_file("pools.json"))
    if len(rows) != 40 or set(cases) != {f"F03-{i:03}" for i in range(1, 41)} or (
            set(cases) != set(pools)):
        raise Stop("Identifiants de cas inattendus.")
    for cid, pool in pools.items():
        if (len(pool) != 5 or len(set(pool)) != 5 or cid not in pool or
                any(k not in cases or cases[k]["category"] != cases[cid]["category"]
                    for k in pool)):
            raise Stop("Groupe de candidats invalide.")
    if set(Counter(k for pool in pools.values() for k in pool).values()) != {5}:
        raise Stop("Repartition des candidats invalide.")
    return cases, pools


def versions():
    git = shutil.which("git.exe" if os.name == "nt" else "git")
    if not git or Path(git).resolve().is_relative_to(ROOT):
        raise Stop("Git introuvable hors du depot.")

    def read_git(*args):
        proc = subprocess.run(
            [git, "--no-optional-locks", "-c", "protocol.allow=never", *args],
            cwd=ROOT, capture_output=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"))
        if proc.returncode:
            raise Stop("Verifier le commit Git du moteur.")
        return proc.stdout

    commit = read_git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    hashes = []
    for name in ENGINE:
        path = f"backend/{name}.py"
        data = digest((ROOT / path).read_bytes())
        if data != digest(read_git("cat-file", "blob", commit + ":" + path)):
            raise Stop("Moteur different de HEAD | " + path)
        hashes.append(data)
    return {
        "commit": commit,
        "model": matching_gemini.MODEL,
        "engine": digest("".join(hashes).encode()),
        "prompt": digest(matching_gemini._INSTRUCTIONS.encode()),
        "dataset": digest("".join(FROZEN.values()).encode()),
        "runner": digest(b"\0".join((HERE / n).read_bytes() for n in ("evaluate.py", "score.py"))),
    }


def secret():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Stop("Terminal interactif requis. Aucun appel.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass("Cle Gemini (saisie masquee, Entree pour annuler) > ").strip()
        except (getpass.GetPassWarning, EOFError, OSError):
            raise Stop("Saisie masquee indisponible. Aucun appel.") from None
    if not re.fullmatch(r"[!-~]+", value):
        raise Stop("Saisie annulee ou invalide. Aucun appel.")
    return value


def predict(cases, pool, cid, key):
    """Preserve the five positions. Discard internal evidence after validation."""
    choices = {f"p{i}": cases[k]["found"] for i, k in enumerate(pool)}
    lookup = dict(zip(choices, pool))
    try:
        hits = matching_engine.rank_text(cases[cid]["lost"], choices, api_key=key)
        return "ok", "", [lookup[m.label] for m in hits]
    except TimeoutError:
        return "error", "timeout", []
    except (ValueError, ConnectionError) as exc:
        code = str(exc)
        if code in INVALID:
            return "invalid", code, []
        if code in ("no_query_text", "no_candidate_text", "batch_too_large"):
            return "blocked", code, []
        if re.fullmatch(r"gemini_http_[0-9]{3}", code) or code in (
                "gemini_certificate", "gemini_transport", "gemini_unavailable", "invalid_gemini_key"):
            return "error", code, []
        return "error", "unexpected_failure", []


@contextmanager
def exclusive():
    """Use an OS lock, released even if a terminal is closed mid-call."""
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "run.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("Une evaluation est deja ouverte ou le verrou est indisponible.") from None
        yield


def save(name, text, encoding="utf-8"):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=OUT, mode="w", encoding=encoding,
                                         newline="", delete=False) as f:
            tmp = Path(f.name)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(OUT / name)
    except PermissionError:
        raise Stop("Fermer le fichier et verifier les droits | " + name) from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def load_state(meta, cases):
    path = OUT / "run.json"
    if not path.exists():
        return {"meta": dict(meta, started=utc()), "history": {}}
    state = json.loads(path.read_text(encoding="utf-8"))
    if any(state["meta"][k] != v for k, v in meta.items() if k != "commit"):
        raise Stop("Version modifiee depuis la premiere execution. Resultats conserves.")
    if not set(state["history"]) <= set(cases):
        raise Stop("Historique incompatible.")
    return state


def pending(cases, history):
    return [cid for cid in cases if cid not in history or history[cid][-1]["status"] in RETRYABLE]


def collect(cases, pools, state, limit):
    history = state["history"]
    batch = pending(cases, history)[:limit]
    if not batch:
        print("J09 | Aucun cas en attente. Utiliser --report.")
        return 0
    print(f"J09 | Gemini | {len(batch)} appel(s) reel(s) maximum | donnees fictives")
    key = secret()
    for i, cid in enumerate(batch):
        if i:
            time.sleep(PAUSE)
        row = dict(status="running", detail="", order=[], utc=utc(), ms=None)
        history.setdefault(cid, []).append(row)
        save("run.json", json.dumps(state, indent=2))
        start = time.monotonic()
        try:
            status, detail, order = predict(cases, pools[cid], cid, key)
        except KeyboardInterrupt:
            status, detail, order = "interrupted", "cancelled", []
        row.update(status=status, detail=detail, order=order,
                   ms=round((time.monotonic() - start) * 1000))
        save("run.json", json.dumps(state, indent=2))
        print(f"J09 | {cid} | {status} {detail} | {row['ms']} ms", flush=True)
        if status in RETRYABLE:
            print("J09 | Pause. Avancement conserve. Verifier acces/quota avant de reprendre.")
            return 2
    count = len(pending(cases, history))
    print(f"J09 | {40-count}/40 traites | {count} en attente | "
          + ("reprise avec --live" if count else "bilan avec --report"))
    return 0


def report(cases, pools, state):
    if not state["history"]:
        raise Stop("Aucune prediction enregistree. Aucun rapport genere.")
    # Join predictions to the answer key only here, in a separate offline process.
    results = {cid: rows[-1] for cid, rows in state["history"].items()}
    md, table, summary = score.render(cases, pools, dataset_file("expected.csv"), results, state["meta"])
    repeated = {cid: len(rows) for cid, rows in state["history"].items() if len(rows) > 1}
    if repeated:
        md += "\n\n## ניסיונות חוזרים\n\nהטבלה מציגה את הניסיון האחרון. מספר הניסיונות לכל מקרה שהורץ שוב\n\n"
        md += "\n".join(f"- `{cid}` × {n}" for cid, n in repeated.items()) + "\n"
    save("J09-108.csv", table, "utf-8-sig")
    save("J09-108.md", md)
    print("J09 | " + summary)
    print("J09 | $HOME/LostLink-J09-108 | J09-108.csv | J09-108.md")


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="J09 | F03 | evaluation du texte seul")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="controle hors ligne (par defaut)")
    mode.add_argument("--live", action="store_true", help="appels reels avec saisie masquee")
    mode.add_argument("--report", action="store_true", help="bilan local sans requete")
    parser.add_argument("--limit", type=int, help="maximum de cas de cette session (1 a 40)")
    args = parser.parse_args(argv)
    if args.limit is not None and (not args.live or not 1 <= args.limit <= 40):
        raise Stop("Utiliser --limit 1 a 40 avec --live uniquement.")
    cases, pools = inputs()
    meta = versions()
    print(f"J09 | {meta['commit'][:12]} | {meta['model']} | 40 groupes de 5 candidats")
    if not args.live and not args.report:
        print("J09 | OK | hors ligne | aucun appel | aucune notation")
        return 0
    with exclusive():
        state = load_state(meta, cases)
        if args.report:
            report(cases, pools, state)
            return 0
        return collect(cases, pools, state, args.limit or 40)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as exc:
        sys.exit("J09 | STOP | " + str(exc))
    except KeyboardInterrupt:
        sys.exit("J09 | Interruption | les cas deja enregistres sont conserves.")
    except Exception as exc:
        sys.exit("J09 | STOP | " + type(exc).__name__ + " | details masques")
