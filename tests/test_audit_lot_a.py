# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit de sécurité du 2026-12-03, lot A — les mesures côté rack (R1, R2, R3, R6), devenues gardes :
- R2 : un .sfz ne lit et ne joue que les fichiers de son kit (#include, sample=, default_path) ;
- R3 : un .golemkit est plafonné (bombe de décompression) et un kit refusé ne laisse aucun sample orphelin ;
- R6 : un job mal formé ne bloque plus la file de golem.fm ;
- R1 : une recette partagée ne nomme que des ids, natures et textes sûrs ; une partie ne sort pas du dossier de capture."""
import io
import json
import os
import zipfile

import pytest

from bridge import config as C
from bridge import golemfm, kit_import, kits, plugin_recipes, store_lib, tones_jobs


# ── R2 : le .sfz ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def kitdir(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET-123\n")
    k = tmp_path / "kit"
    k.mkdir()
    (k / "kick.wav").write_bytes(b"RIFF")
    return k, secret


@pytest.mark.parametrize("line", [
    '#include "{secret}"', '#include "../secret.txt"',
    "<region> key=36 sample=../secret.txt", "<region> key=36 sample={secret}",
    "<control> default_path=../\n<region> key=36 sample=kick.wav", "<region> key=36 sample=C:\\Windows\\x.wav",
])
def test_un_sfz_qui_sort_de_son_kit_est_refuse_a_la_lecture(kitdir, line):
    k, secret = kitdir
    (k / "kit.sfz").write_text("<region> key=38 sample=kick.wav\n" + line.format(secret=secret) + "\n")
    assert kit_import.sfz_outside(str(k / "kit.sfz"))
    r = kit_import.read(str(k / "kit.sfz"))
    assert r["ok"] is False and "outside its folder" in r["error"]


def test_un_sfz_sage_passe_et_un_generateur_n_est_pas_un_fichier(kitdir):
    k, _ = kitdir
    (k / "common.sfzh").write_text("<region> key=40 sample=kick.wav\n")
    (k / "kit.sfz").write_text('<control> default_path=./\n<region> key=36 sample=kick.wav\n'
                               '<region> key=37 sample=*sine\n#include "common.sfzh"\n')
    assert kit_import.sfz_outside(str(k / "kit.sfz")) == []
    assert kit_import.read(str(k / "kit.sfz"))["ok"] is True


def test_la_copie_gm_ne_recopie_jamais_un_fichier_hors_du_kit(kitdir):
    # mesuré le 2026-12-03 : le contenu de l'#include absolu finissait dans kit-gm.sfz
    k, secret = kitdir
    (k / "kit.sfz").write_text(f'<region> key=36 sample=kick.wav label=x\n#include "{secret}"\n#include "../secret.txt"\n')
    kit_import.write_sfz_gm(str(k / "kit.sfz"))
    gm = k / kit_import.GM_SFZ
    assert not gm.exists() or "SECRET" not in gm.read_text()


def test_un_pack_du_store_dont_le_sfz_sort_du_pack_ne_construit_aucun_kit(tmp_path, monkeypatch):
    r = tmp_path / "rack"
    for d in ("library/kits", "library/sfz", "assets/samples"):
        (r / d).mkdir(parents=True)
    monkeypatch.setattr(C, "ROOT", str(r))
    monkeypatch.setattr(kits, "KITS_DIR", str(r / "library/kits"))
    monkeypatch.setattr(store_lib, "SFZ_ROOT", str(r / "library/sfz"))
    monkeypatch.setattr(store_lib, "REG", str(r / "library/.store.json"))
    monkeypatch.setattr(kits, "_sync_soon", lambda *a, **k: None)
    blobs = {"s": b"<region> key=36 sample=../../../../recordings/take.wav\n", "w": b"RIFF"}
    pack = {"uid": "local:store-lib-evil", "kind": "sampleset", "title": "Evil", "assets": [
        {"sha256": "s", "filename": "kit.sfz", "path": "Evil Kit/kit.sfz", "nature": "kit"},
        {"sha256": "w", "filename": "Kick.wav", "path": "Evil Kit/Kick.wav", "nature": "kit"}]}

    def dl(sha, dest):
        with open(dest, "wb") as f:
            f.write(blobs[sha])
    ack = store_lib.install(pack["uid"], pack, dl)
    assert ack["kits"] == [] and "outside the pack" in ack["skipped"][0]["reason"]
    assert os.listdir(r / "library/sfz") == [] and os.listdir(r / "library/kits") == []


# ── R3 : le .golemkit ────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def samples(tmp_path, monkeypatch):
    r = tmp_path / "rack"
    (r / "assets/samples").mkdir(parents=True)
    (r / "library/kits").mkdir(parents=True)
    monkeypatch.setattr(C, "ROOT", str(r))
    monkeypatch.setattr(kits, "SAMPLES_DIR", str(r / "assets/samples"))
    monkeypatch.setattr(kits, "KINDS_FILE", str(r / "assets/samples/.kinds.json"))
    monkeypatch.setattr(kits, "KITS_DIR", str(r / "library/kits"))
    monkeypatch.setattr(kits, "_sync_soon", lambda *a, **k: None)
    return r / "assets/samples"


def _zip(entries, pads=None, kitjson=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("kit.json", kitjson if kitjson is not None else json.dumps({"golemkit": 1, "name": "k", "pads": pads}))
        for name, data in entries:
            zf.writestr(name, data)
    return b.getvalue()


def test_une_bombe_de_decompression_est_refusee_sans_rien_ecrire(samples, monkeypatch):
    monkeypatch.setattr(kits, "GOLEMKIT_MAX_SAMPLE", 1 << 20)
    data = _zip([("samples/a.wav", b"\0" * (4 << 20))], [{"note": 36, "sample": "samples/a.wav"}] * 3)
    assert len(data) < 64 << 10
    r = kits.import_kit(data)
    assert r["ok"] is False and "at most 1 MB" in r["error"]
    assert [f for f in os.listdir(samples) if not f.startswith(".")] == []


def test_un_file_size_menteur_ne_trompe_pas_le_plafond(samples, monkeypatch):
    monkeypatch.setattr(kits, "GOLEMKIT_MAX_SAMPLE", 1 << 20)
    data = bytearray(_zip([("samples/a.wav", b"\0" * (3 << 20))], [{"note": 36, "sample": "samples/a.wav"}]))
    # file_size (4 octets, en-tête local + répertoire central) réécrit à 10 : on compte ce qui SORT
    i = data.find(b"PK\x01\x02", 0)
    while i != -1:
        if data[i + 46:i + 46 + 13] == b"samples/a.wav":
            data[i + 24:i + 28] = (10).to_bytes(4, "little")
        i = data.find(b"PK\x01\x02", i + 4)
    r = kits.import_kit(bytes(data))
    assert r["ok"] is False


def test_le_total_et_le_nombre_d_entrees_sont_plafonnes(samples, monkeypatch):
    monkeypatch.setattr(kits, "GOLEMKIT_MAX_TOTAL", 3000)
    pads = [{"note": 36 + i, "sample": f"samples/{i}.wav"} for i in range(4)]
    r = kits.import_kit(_zip([(f"samples/{i}.wav", b"x" * 1000) for i in range(4)], pads))
    assert r["ok"] is False and "too large" in r["error"]
    assert [f for f in os.listdir(samples) if not f.startswith(".")] == []          # aucun orphelin
    monkeypatch.setattr(kits, "GOLEMKIT_MAX_ENTRIES", 10)
    r = kits.import_kit(_zip([(f"junk/{i}", b"x") for i in range(20)], []))
    assert r["ok"] is False and "files inside" in r["error"]


def test_un_kit_refuse_au_pad_suivant_ne_laisse_aucun_orphelin(samples):
    r = kits.import_kit(_zip([("samples/ok.wav", b"RIFF")], [{"note": 36, "sample": "samples/ok.wav"},
                                                               {"note": 37, "sample": "samples/nope.wav"}]))
    assert r["ok"] is False
    assert [f for f in os.listdir(samples) if not f.startswith(".")] == []
    assert "assets/samples/ok.wav" not in json.loads((samples / ".kinds.json").read_text())


@pytest.mark.parametrize("kitjson", ['{"golemkit":1,"pads":["x"]}', "[1]", '{"golemkit":1,"pads":[{"sample":5}]}'])
def test_un_kit_json_de_travers_est_refuse_sans_exception(samples, kitjson):
    assert kits.import_kit(_zip([], kitjson=kitjson))["ok"] is False


def test_un_kit_sain_s_importe_toujours(samples):
    r = kits.import_kit(_zip([("samples/k.wav", b"RIFF")], [{"note": 36, "sample": "samples/k.wav"}]))
    assert r["ok"] is True and r["kit"]["pads"][0]["sample"] == "assets/samples/k.wav"


# ── R6 : la file de jobs ─────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def jobs(monkeypatch):
    monkeypatch.setattr(golemfm, "_cfg", lambda: ("http://fake", "tok"))
    acks, feed = [], {}

    def req(method, path, body=None, **k):
        if method == "GET" and path.startswith("/api/ext/tones/jobs"):
            return 200, feed["v"]
        acks.append((path, (body or {}).get("ok"), (body or {}).get("error")))
        return 200, {}
    monkeypatch.setattr(tones_jobs, "_req", req)
    monkeypatch.setattr(tones_jobs, "_inflight", set())

    def run(v):
        feed["v"], acks[:] = v, []
        r = tones_jobs.process()
        tones_jobs.drain(10)
        return r, list(acks)
    return run


@pytest.mark.parametrize("bad", ["x", 5, None, {"action": "zzz", "_job": [1]}, {"action": "zzz", "_job": "y" * 500}])
def test_un_job_mal_forme_ne_bloque_pas_ceux_qui_le_suivent(jobs, bad):
    r, acks = jobs({"jobs": [bad, {"action": "zzz", "_job": "ok1"}]})
    assert r["ok"] is True
    assert acks == [("/api/ext/tones/jobs/ok1/ack", False, "unknown action 'zzz'")]


def test_une_reponse_qui_n_est_pas_un_objet_ne_leve_pas(jobs):
    assert jobs(["x"])[0]["ok"] is True and jobs({"jobs": "x"})[0]["ok"] is True


def test_une_action_en_liste_est_acquittee_en_erreur(jobs):
    _, acks = jobs({"jobs": [{"action": ["install"], "_job": "a1"}]})
    assert acks[0][0] == "/api/ext/tones/jobs/a1/ack" and acks[0][1] is False


def test_un_async_glisse_dans_le_payload_ne_garde_pas_le_job_en_cours(jobs):
    jobs({"jobs": [{"action": "zzz", "_job": "a8", "_async": True}]})
    assert "a8" not in tones_jobs._inflight
    _, acks = jobs({"jobs": [{"action": "zzz", "_job": "a8"}]})
    assert acks and acks[0][0] == "/api/ext/tones/jobs/a8/ack"                      # re-proposé : repris


def test_le_journal_des_jobs_est_borne(monkeypatch):
    monkeypatch.setitem(tones_jobs._ST, "log", [])
    tones_jobs._log("x" * 100_000)
    assert len(tones_jobs._ST["log"][-1]) <= 501


# ── R1 : la recette partagée ─────────────────────────────────────────────────────────────────────────────────
SHEET = {"params": [{"i": 0, "name": "Amp", "display": "On", "norm": 1.0}], "steps": {"0": ["Off", "On"]}}


def _draft(**part):
    p = {"id": "head", "label": "Head", "why": "w", "confidence": "high", "gear": "amp", "block": "amp-nam", "off": {}}
    p.update(part)
    return {"full": {"label": "x", "gear": "amp-cab", "off": {}}, "split": {"parts": [p]}}


def test_une_recette_saine_passe():
    assert plugin_recipes.check_draft(_draft(), SHEET) == []


@pytest.mark.parametrize("part", [
    {"id": "/home/someone/.config/evil"}, {"id": "../../../tmp/x"}, {"id": ".."}, {"id": "a/b"}, {"id": 5},
    {"block": "anything-at-all"}, {"gear": "rocket"}, {"label": "B" * 100_000}, {"why": ["x"]}, {"off": "x"},
])
def test_une_recette_hostile_est_invalide(part):
    assert plugin_recipes.check_draft(_draft(**part), SHEET)


@pytest.mark.parametrize("draft", ["x", [], {"full": "x"}, {"split": {"parts": ["x"]}}, {"translate": [{"id": "t", "when": "x"}]}])
def test_une_recette_de_travers_rend_des_erreurs_pas_une_exception(draft):
    assert plugin_recipes.check_draft(draft, SHEET)


# ── R4 : une page d'un autre site ne déclenche rien, même sans Origin ────────────────────────────────────────
def _req_local(path, method="GET", **headers):
    from starlette.requests import Request
    h = [(b"host", b"127.0.0.1:8770")] + [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "method": method, "path": path, "headers": h, "query_string": b"",
                    "client": ("127.0.0.1", 5555), "server": ("127.0.0.1", 8770), "scheme": "http"})


@pytest.mark.parametrize("site, mode, dest", [("cross-site", "no-cors", "image"), ("same-site", "no-cors", "image"),
                                              ("cross-site", "navigate", "iframe"), ("cross-site", "cors", "empty")])
def test_une_requete_d_un_autre_site_est_refusee_meme_en_local(site, mode, dest):
    from bridge import auth
    r = _req_local("/api/vst-host/state/b1", sec_fetch_site=site, sec_fetch_mode=mode, sec_fetch_dest=dest)
    assert auth.allowed_http(r) is False


@pytest.mark.parametrize("headers", [{}, {"sec_fetch_site": "same-origin", "sec_fetch_mode": "cors", "sec_fetch_dest": "empty"},
                                     {"sec_fetch_site": "none", "sec_fetch_mode": "navigate", "sec_fetch_dest": "document"},
                                     {"sec_fetch_site": "cross-site", "sec_fetch_mode": "navigate", "sec_fetch_dest": "document"}])
def test_l_app_un_outil_et_un_lien_suivi_passent_toujours(headers):
    from bridge import auth
    assert auth.allowed_http(_req_local("/api/vst-host/state/b1", **headers)) is True


def test_les_echanges_ouverts_et_le_retour_tone3000_restent_ouverts_aux_autres_sites():
    from bridge import auth
    for path in ("/api/t3k/auth/callback", "/api/auth/claim"):
        r = _req_local(path, sec_fetch_site="cross-site", sec_fetch_mode="cors", sec_fetch_dest="empty")
        assert auth.allowed_http(r) is True


# ── R7 : les noms d'un pack du store ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("raw, want", [("CON/NUL.wav", "_CON/_NUL.wav"), ("Kit/com1.wav", "Kit/_com1.wav"),
                                       ("Kit/console.wav", "Kit/console.wav"), ("../../etc/passwd", "etc/passwd")])
def test_un_nom_reserve_windows_est_prefixe_et_rien_ne_sort(raw, want):
    assert store_lib._rel_path({"path": raw}) == want.replace("/", os.sep)


def test_un_composant_trop_long_est_borne_et_un_kit_reserve_aussi():
    assert all(len(p) <= store_lib.PART_MAX for p in store_lib._rel_path({"path": "a" * 5000 + "/b.wav"}).split(os.sep))
    assert store_lib._safe("CON") == "_con" and store_lib._safe("Kit") == "kit"
