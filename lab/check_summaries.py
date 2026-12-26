"""Run only in Daniel's disposable demo container. Uses the two hardcoded lab identities."""
import io
import json
import os
import time
import uuid
import sys
import tempfile
from http import HTTPStatus
from contextlib import ExitStack

import httpx
import psycopg
from PIL import Image

URL = "http://127.0.0.1:5180"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


CARD = {"report_type": "found", "category_code": "bags"}


def fixture(allow, expected=None):
    """Operator-only fixture in the disposable sandbox. Never accessible via HTTP."""
    native = os.getenv("LL_LAB_NATIVE") == "yes"
    with psycopg.connect(host="127.0.0.1" if native else "database", port=55438 if native else 5432,
                         user="postgres", dbname="lostlink_e1_sandbox", connect_timeout=3) as db:
        rows = db.execute("""
            select l.id::text, f.id::text from public.reports l cross join public.reports f
            where l.report_type='lost' and f.report_type='found'
              and l.owner_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
              and f.owner_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
              and current_database()='lostlink_e1_sandbox'
            limit 2""").fetchall()
        require(len(rows) == 1 and (expected is None or list(rows[0]) == expected),
                "Il faut exactement une paire de demonstration A/B dans un labo neuf.")
        if allow:
            db.execute("""insert into lostlink_private.summary_grants(loss_id,found_id)
                          values (%s,%s) on conflict do nothing""", rows[0])
        else:
            db.execute("delete from lostlink_private.summary_grants where loss_id=%s and found_id=%s", rows[0])
    print("LAB_PAIR_OK" if allow else "LAB_UNPAIR_OK", flush=True)


def run(phase):
    require(os.getenv("LL_LAB") == "isolated-demo" and not os.getenv("SUPABASE_URL"),
            "Ce test est reserve a la base temporaire du labo.")
    if phase in ("pair", "unpair"):
        fixture(phase == "pair")
        return
    with ExitStack() as stack:
        def client():
            return stack.enter_context(httpx.Client(base_url=URL, headers={"Origin": URL},
                                                    trust_env=False, timeout=12, follow_redirects=False))
        a, b, old = client(), client(), client()
        for _ in range(90):
            try:
                if a.get("/openapi.json").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError("Serveur du labo indisponible.")

        def expect(r, code, label):
            require(r.status_code == code, f"{label} - recu {r.status_code}, attendu {code}")
            require(r.headers.get("cache-control") == "no-store", f"{label} - cache inattendu")
            print(f"OK {code}  {label}", flush=True)
            if code == HTTPStatus.NO_CONTENT:
                return {}
            info = r.json()
            require(not ("private_clues" in info or "photo_id" in info or "object_key" in info
                         or "jpeg" in info or "LL_PRIVATE_TEST" in r.text), "Contenu prive inattendu")
            if code == 404:
                require(info == {"code": "request_failed"}, "Erreur de lecture inattendue")
            if code == 401:
                require(info.get("code") == "not_authenticated", "Session non refusee")
            return info

        def signin(user, label):
            payload = {"email": label.lower() + "@example.org", "password": "lab-only"}
            signed = expect(user.post("/api/auth/login", json=payload), 200, "Connexion " + label)
            actual = expect(user.get("/api/auth/session"), 200, "Session " + label)
            require(signed == actual and user.cookies.get("ll_session"), "Identite de session incoherente")
            return signed

        ia, ib = signin(a, "A"), signin(b, "B")
        require(ia != ib, "Identites confondues")
        root = "/api/reports"
        ids_file = os.path.join(tempfile.gettempdir(), "lostlink_lab_refs.json")

        def check_view(expected, label):
            url = root + "/" + refs[0] + "/found-summaries"
            require(expect(a.get(url), 200, label) == {"summaries": expected}, "Mauvais contenu du resume")
            expect(b.get(url), 404, "La perte de A reste inaccessible a B")
            expect(old.get(url), 401, "Lecture du resume hors session refusee")

        if phase == "create":
            payload = {"category_code": "bags", "event_start": "2026-12-16T11:30:00+02:00",
                       "report_type": "lost", "location_kind": "unknown"}
            def save(user, data, photo=None):
                body = [("data", (None, json.dumps(data)))]
                if photo is not None:
                    body.append(("photo", ("fixture.png", photo, "image/png")))
                return user.post(root, files=body)
            expect(save(a, payload), 422, "Contenu vide refuse")
            item = dict(payload, description="TEST_PERTE_LL")
            expect(save(a, item, b"not an image"), 422, "Image invalide refusee")
            lost = expect(save(a, item), 201, "Perte avec texte et lieu inconnu")
            picture = io.BytesIO()
            Image.new("RGB", (24, 24), "teal").save(picture, "PNG")
            found = expect(save(b, dict(payload, report_type="found", location_kind="known",
                                       location_label="Campus"), picture.getvalue()), 201,
                           "Trouvaille avec photo seule")
            for info, kind in [(lost, "lost"), (found, "found")]:
                require(info["report_type"] == kind and info["status"] == "pending_match"
                        and info["match_status"] == "pending"
                        and info["needs_more_clues"] is (kind == "found"), "Recu incoherent")
            refs = [str(uuid.UUID(info["report_id"])) for info in [lost, found]]
            require(refs[0] != refs[1], "References identiques")
            require(found.get("summary") == CARD and "summary" not in lost, "Resume du trouveur")
            check_view([], "Meme categorie sans autorisation")
            fixture(True, refs)
            check_view([CARD], "Resume autorise, sans identifiant, avant ajout d'indice")
            note_url = root + "/" + refs[1] + "/clues"
            note = {"private_clues": "LL_PRIVATE_TEST"}
            expect(a.post(note_url, json=note), 404, "Ajout par un tiers refuse")
            expect(b.post(note_url, json=note), 200, "Complement par le trouveur")
            expect(b.post(note_url, json=note), 409, "Second complement refuse")
            with open(ids_file, "x", encoding="utf-8") as file:
                json.dump(refs, file)
        elif phase == "restart":
            with open(ids_file, encoding="utf-8") as file:
                refs = json.load(file)
        else:
            raise RuntimeError("Phase inconnue")
        for index, (owner, other) in enumerate([(a, b), (b, a)]):
            path = root + "/" + refs[index]
            kind = ["lost", "found"][index]
            info = expect(owner.get(path), 200, kind + " / lecture par le proprietaire")
            require(info["report_id"] == refs[index] and info["report_type"] == kind and
                    info["needs_more_clues"] is False and info["has_photo"] is (index == 1)
                    and info["match_status"] == "pending", "Lecture incoherente")
            require(index or info["description"] == "TEST_PERTE_LL", "Description inattendue")
            expect(other.get(path), 404, kind + " / lecture par un tiers refusee")
        require(info.get("summary") == CARD, "Relecture de la trouvaille")
        check_view([CARD], "Resume autorise apres ajout de l'indice")
        if phase == "restart":
            fixture(False, refs)
            check_view([], "Autorisation retiree, aucune carte visible")
        old.cookies.update(a.cookies)
        expect(a.post("/api/auth/logout"), 204, "Deconnexion A")
        former = old.get(root + "/" + refs[0])
        require("ll_session=" in former.request.headers.get("cookie", ""), "Ancienne session non transmise")
        expect(former, 401, "Ancienne session A refusee")
        expect(old.get(root + "/" + refs[0] + "/found-summaries"), 401, "Ancien cookie sans acces au resume")
        require(expect(b.get("/api/auth/session"), 200, "Session B maintenue") == ib, "Identite B modifiee")
        expect(b.post("/api/auth/logout"), 204, "Deconnexion B")
        print("LAB_" + phase.upper() + "_OK", flush=True)


if __name__ == "__main__":
    run(sys.argv[1])
