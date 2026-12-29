"""AB#110. Blind, paired Hebrew text comparison. Only --live contacts Gemini."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import getpass
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import warnings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = Path.home() / "LostLink-J09B-110"
BASE = "341b237"
MODEL = "gemini-3.5-flash-lite"
MODULES = ("matching_gemini", "matching_engine", "matching_validation",
           "matching_key", "matching_text")
PINS = {
    "J09": "359ccbe41debb3c570754d2df8ae3da7e5686d55c852579de3273e756d1e5faa",
    "J09A": "671d4990bd98d273afeea2475bb22fedbb9d700a125fd6960a24adde42a5192d",
}
BLOCKED = {"no_query_text", "no_candidate_text", "batch_too_large"}
INVALID = {"invalid_match", "invalid_evidence", "invalid_candidate",
           "invalid_gemini_response", "response_too_large"}
ERRORS = {"gemini_certificate", "gemini_transport", "gemini_unavailable",
          "invalid_gemini_key", "timeout", "interrupted", "unexpected_failure"}
PAUSE = 13


class Stop(Exception):
    """Only display controlled, non-sensitive diagnostics."""


def require(ok, message="Format J09B invalide. Verifier les fichiers originaux."):
    if not ok:
        raise Stop(message)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(data):
    return sha256(data).hexdigest()


def unique_fields(items):
    require(len(dict(items)) == len(items))
    return dict(items)


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)


def read(path):
    require(path.is_file() and path.stat().st_size <= 4_000_000,
            "Fichier absent ou trop grand. Verifier le chemin.")
    return path.read_bytes()


def public_cases(data):
    sample = decode(data)
    require(isinstance(sample, dict) and set(sample) == {"schema", "cases", "commitment"})
    require(sample["schema"] == "J09B-1" and isinstance(sample["commitment"], str)
            and re.fullmatch("[a-f0-9]{64}", sample["commitment"]))
    cases = sample["cases"]
    require(isinstance(cases, list) and 2 <= len(cases) <= 100)
    seen = set()
    for i, case in enumerate(cases, 1):
        require(isinstance(case, dict) and set(case) == {"id", "category", "query", "candidates"})
        require(case["id"] == f"B{i:03}" and case["category"] in ("bags", "keys", "electronics"))
        choices = case["candidates"]
        require(isinstance(choices, list) and len(choices) == 5)
        for text in [case["query"], *choices]:
            require(isinstance(text, str) and 3 <= len(text) <= 500 and text.strip() == text
                    and re.search("[א-ת]", text) and len(text.splitlines()) == 1
                    and not re.search(r"[\x00-\x1f\x7f-\x9f]", text))
            text.encode("utf-8")
            normalized = unicodedata.normalize("NFKC", " ".join(text.split())).lower()
            require(normalized not in seen, "Description repetee dans l'echantillon.")
            seen.add(normalized)
    return sample


def answers(sample, raw):
    # Hash the original bytes, including the author's random nonce, before parsing.
    require(digest(raw) == sample["commitment"], "Reponses differentes du fichier fixe au depart.")
    key = decode(raw)
    require(isinstance(key, dict) and set(key) == {"schema", "nonce", "answers"}
            and key["schema"] == "J09B-1" and isinstance(key["nonce"], str)
            and re.fullmatch("[0-9a-f]{32}", key["nonce"]))
    rows = key["answers"]
    require(isinstance(rows, list) and len(rows) == len(sample["cases"]))
    expected = {}
    for case, row in zip(sample["cases"], rows):
        require(isinstance(row, dict) and set(row) == {"id", "expected"}
                and row["id"] == case["id"] and type(row["expected"]) is int
                and 0 <= row["expected"] <= 5)
        expected[row["id"]] = row["expected"]
    require(0 in expected.values() and any(expected.values()), "Il faut les deux types de cas.")
    return expected


def git(*args):
    exe = shutil.which("git.exe" if os.name == "nt" else "git")
    require(exe and not Path(exe).resolve().is_relative_to(ROOT), "Verifier Git.")
    result = subprocess.run(
        [exe, "--no-optional-locks", "-c", "protocol.allow=never", *args],
        cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1"))
    require(result.returncode == 0, "Historique Git requis. Verifier 341b237 et la branche J09A.")
    return result.stdout


def load_engine(name, source):
    """Load just the five verified Git blobs, with a fresh module cache per engine."""
    fingerprint = digest("".join(digest(source[m]) for m in MODULES).encode("ascii"))
    require(fingerprint == PINS[name], "Version du moteur inattendue | " + name)
    previous = {m: sys.modules.pop(m) for m in MODULES if m in sys.modules}
    try:
        with tempfile.TemporaryDirectory(prefix="lostlink-110-") as directory:
            for module in MODULES:
                (Path(directory) / (module + ".py")).write_bytes(source[module])
            sys.path.insert(0, directory)
            try:
                engine = importlib.import_module("matching_engine")
                require(engine.matching_gemini.MODEL == MODEL, "Modele modifie.")
                return engine
            finally:
                sys.path.pop(0)
    finally:
        for module in MODULES:
            sys.modules.pop(module, None)
        sys.modules.update(previous)


def versions():
    paths = {m: f"backend/{m}.py" for m in MODULES}
    commits = {
        "J09": git("rev-parse", "--verify", BASE + "^{commit}").decode("ascii").strip(),
        "J09A": git("log", "-1", "--format=%H", "HEAD", "--", *paths.values()).decode("ascii").strip(),
    }
    engines = {}
    for name, commit in commits.items():
        require(re.fullmatch("[a-f0-9]{40,64}", commit), "Identifiant Git absent.")
        files = {m: git("cat-file", "blob", commit + ":" + path).replace(b"\r\n", b"\n")
                 for m, path in paths.items()}
        if name == "J09A":
            require(all((ROOT / path).read_bytes().replace(b"\r\n", b"\n") == files[m]
                        for m, path in paths.items()), "Moteur local different de la version Git.")
        engines[name] = load_engine(name, files)
    return engines, commits


def secret():
    require(sys.stdin.isatty() and sys.stderr.isatty(), "Terminal interactif requis.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            key = getpass.getpass("Cle Gemini masquee (Entree pour annuler) > ").strip()
        except (getpass.GetPassWarning, EOFError, OSError):
            raise Stop("Saisie masquee indisponible.") from None
    require(re.fullmatch(r"[!-~]+", key), "Saisie annulee ou invalide.")
    return key


def problem(code):
    if code in INVALID:
        return "invalid"
    if code in BLOCKED:
        return "blocked"
    if code in ERRORS or re.fullmatch(r"gemini_http_[0-9]{3}", code):
        return "error"
    return None


def predict(engine, case, key):
    positions = {str(n): text for n, text in enumerate(case["candidates"], 1)}
    try:
        hits = engine.rank_text(case["query"], positions, api_key=key)
        ranking = [m.label for m in hits]
        if any(p not in positions for p in ranking) or len(set(ranking)) != len(ranking):
            raise ValueError("invalid_candidate")
        return "ok", "", [int(p) for p in ranking]
    except TimeoutError:
        return "error", "timeout", []
    except (ValueError, ConnectionError) as exc:
        code = str(exc)
        status = problem(code)
        if status:
            return status, code, []
        return "error", "unexpected_failure", []


@contextmanager
def exclusive():
    OUT.mkdir(exist_ok=True)
    require(not OUT.is_symlink(), "Dossier de sortie inattendu.")
    with (OUT / "run.lock").open("a+b") as f:
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("Une session est deja ouverte ou le verrou est indisponible.") from None
        yield


def write(path, data):
    """Publish a complete record or leave the previous one in place."""
    path.parent.mkdir(exist_ok=True)
    require(path.parent.resolve() in (OUT.resolve(), OUT.resolve() / "J09", OUT.resolve() / "J09A"))
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, data):
    write(path, json.dumps(data, indent=2, sort_keys=True).encode("utf-8"))


def runfile(version):
    return OUT / version / "run.json"


def read_history(version, meta, cases):
    state = decode(read(runfile(version)))
    require(state["meta"] == meta and state["version"] == version,
            "Serie incompatible. Verifier les versions et le jeu initial.")
    history = state["history"]
    require(isinstance(history, dict) and set(history) <= {c["id"] for c in cases})
    for attempts in history.values():
        require(isinstance(attempts, list) and attempts)
        for i, row in enumerate(attempts):
            require(set(row) == {"at", "status", "ranking", "reason", "ms"})
            rank, status, reason = row["ranking"], row["status"], row["reason"]
            require(isinstance(rank, list) and all(type(p) is int and 1 <= p <= 5 for p in rank)
                    and len(set(rank)) == len(rank) and type(row["ms"]) is int and row["ms"] >= 0
                    and re.fullmatch(r"[0-9T:+.-]+", row["at"]) and isinstance(reason, str))
            require((status == "ok" and reason == "") or
                    (status in ("error", "blocked", "invalid") and not rank and problem(reason) == status))
            require(i + 1 == len(attempts) or status == "error")
    return state


def todo(cases, states):
    for i, case in enumerate(cases):
        # Alternate which engine goes first, not the candidate order.
        for version in (tuple(PINS) if not i % 2 else tuple(reversed(PINS))):
            history = states[version]["history"].get(case["id"])
            if not history or history[-1]["status"] == "error":
                yield version, case


def collect(engines, states, batch, key):
    for i, (version, case) in enumerate(batch):
        if i:
            time.sleep(PAUSE)
        # An interrupted request is never scored as a valid empty list.
        row = dict(at=utc(), ms=0, status="error", reason="interrupted", ranking=[])
        state = states[version]
        cid = case["id"]
        state["history"].setdefault(cid, []).append(row)
        save(runfile(version), state)
        start = time.monotonic()
        status, reason, ranking = predict(engines[version], case, key)
        row.update(status=status, reason=reason, ranking=ranking,
                   ms=round((time.monotonic() - start) * 1000))
        save(runfile(version), state)
        print(f"J09B | {cid} | {version} | {status} {reason} | {row['ms']} ms", flush=True)
        if status == "error":
            print("J09B | Pause. Resultats conserves. Verifier acces/quota avant --live.")
            return 2
    return 0


def receipt():
    return {v: digest(read(runfile(v))) for v in PINS}


def seal(states, partial, note=""):
    require(all(state["history"] for state in states.values()), "Il faut avoir essaye les deux versions.")
    save(OUT / "locked.json", dict(at=utc(), hashes=receipt(), partial=partial, note=note))
    print("J09B | Series figees" + (" (partielles)" if partial else "") +
          " | Demander answers.json au coequipier. Bilan local avec --report --answers.")


def report(states, sample, meta, path, lock):
    # No answer file is opened before BOTH histories have been locked.
    require(lock is not None and lock["hashes"] == receipt(), "Series non figees ou modifiees.")
    expected = answers(sample, read(path))
    runs = {v: {cid: rows[-1] for cid, rows in state["history"].items()} for v, state in states.items()}
    sys.path.insert(0, str(HERE))
    try:
        from metrics import render
    finally:
        sys.path.pop(0)
    info = dict(meta, partial=lock["partial"], note=lock["note"], at=lock["at"])
    table, md = render(sample["cases"], expected, runs, info)
    retries = [f"- `{v}` · `{cid}` × {len(rows)}" for v, state in states.items()
               for cid, rows in state["history"].items() if len(rows) > 1]
    if retries:
        md += "\n## ניסיונות חוזרים\n\nרק הניסיון האחרון בכל מקרה נכלל בטבלה.\n\n" + "\n".join(retries) + "\n"
    files = {OUT / "J09B-110.csv": table.encode("utf-8-sig"), OUT / "J09B-110.md": md.encode("utf-8")}
    require(all(not p.exists() or read(p) == b for p, b in files.items()),
            "Un rapport a ete modifie. Fichiers conserves.")
    for dest, data in files.items():
        if not dest.exists():
            write(dest, data)
    print("J09B | Bilan local | $HOME/LostLink-J09B-110 | J09B-110.csv | J09B-110.md")


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="AB#110 | J09 et J09A | texte seul")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verification locale par defaut")
    mode.add_argument("--live", action="store_true", help="collecter ou reprendre sans les reponses")
    mode.add_argument("--seal-partial", choices=("quota", "service", "other"),
                      help="figer definitivement les resultats partiels")
    mode.add_argument("--report", action="store_true", help="noter les series figees hors ligne")
    parser.add_argument("--cases", type=Path, help="cases.json public, requis au premier --live")
    parser.add_argument("--answers", type=Path, help="answers.json prive, uniquement apres gel")
    parser.add_argument("--limit", type=int, help="maximum d'appels par lancement, deux par cas")
    args = parser.parse_args(argv)
    require(args.report == (args.answers is not None), "Utiliser --report et --answers ensemble.")
    require(not (args.report or args.seal_partial) or args.cases is None, "Echantillon deja enregistre.")
    require(args.limit is None or (args.live and 1 <= args.limit <= 200), "Verifier --limit avec --live.")
    engines, commits = versions()
    print(f"J09B | J09 {commits['J09'][:12]} | J09A {commits['J09A'][:12]} | {MODEL}")
    frozen = OUT / "cases.json"
    checking = not (args.live or args.report or args.seal_partial)
    if not frozen.exists() and args.cases is None:
        require(checking, "Premier lancement avec --cases suivi du chemin de cases.json.")
        print("J09B | Moteurs verifies hors ligne | aucun echantillon | aucun appel")
        return 0
    raw = read(args.cases if args.cases else frozen)
    sample = public_cases(raw)
    cases = sample["cases"]
    print(f"J09B | Echantillon {digest(raw)[:12]} | {len(cases)} groupes de 5 candidats")
    runner = digest(b"\0".join(read(HERE / f).replace(b"\r\n", b"\n") for f in ("compare.py", "metrics.py")))
    meta = dict(commits=commits, engines={k: v[:12] for k, v in PINS.items()},
                model=MODEL, dataset=digest(raw), runner=runner)
    if checking and not frozen.exists():
        print("J09B | OK | aucun appel | aucune notation")
        return 0
    with exclusive():
        lockfile = OUT / "locked.json"
        if not frozen.exists():
            require(args.live and not lockfile.exists() and not any(runfile(v).exists() for v in PINS),
                    "Dossier incomplet. Conserver les fichiers existants.")
            print(f"J09B | Donnees fictives | {min(args.limit or 200, 2*len(cases))} appel(s) Gemini maximum")
            key = secret()
            try:
                for version in PINS:
                    save(runfile(version), dict(meta=meta, version=version, history={}))
                write(frozen, raw)
            except BaseException:
                if not frozen.exists():
                    for version in PINS:
                        runfile(version).unlink(missing_ok=True)
                raise
        else:
            key = None
            require(read(frozen) == raw, "Autre echantillon. La premiere serie reste intacte.")
        states = {v: read_history(v, meta, cases) for v in PINS}
        jobs = list(todo(cases, states))
        lock = decode(read(lockfile)) if lockfile.exists() else None
        if lock is not None:
            require(lock["hashes"] == receipt() and lock["partial"] is bool(jobs), "Series modifiees.")
        print(f"J09B | {2*len(cases)-len(jobs)}/{2*len(cases)} traites | {len(jobs)} en attente")
        if checking:
            print("J09B | Controle hors ligne | aucun appel | " + ("fige" if lock else "en cours"))
        elif args.report:
            report(states, sample, meta, args.answers, lock)
        elif lock is not None:
            raise Stop("Series deja figees. Aucun appel. Utiliser --report avec --answers.")
        elif args.seal_partial:
            require(jobs, "Aucune comparaison en attente. Terminer avec --live.")
            seal(states, partial=True, note=args.seal_partial)
        else:
            batch = jobs[:args.limit]
            if batch:
                print(f"J09B | Donnees fictives | {len(batch)} appel(s) Gemini maximum | {PAUSE} s entre appels")
                if collect(engines, states, batch, key or secret()):
                    return 2
            remaining = len(list(todo(cases, states)))
            if remaining:
                print(f"J09B | {remaining} en attente | reprise avec --live")
            else:
                seal(states, partial=False)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as exc:
        print("J09B | " + str(exc))
    except KeyboardInterrupt:
        print("J09B | Interrompu. Verifier avec --check avant de reprendre.")
    except Exception:
        print("J09B | Arret. Verifier les fichiers, les droits et la version de Python.")
    sys.exit(1)
