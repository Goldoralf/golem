# SPDX-License-Identifier: GPL-3.0-or-later
"""Rack partagé, lot 4 (docs/shared-rack.md §2, §5.4-5.6) : rattacher un groupe depuis l'écran local, les téléphones
d'un autre groupe en lecture seule, la sauvegarde sans les prises des autres, et « envoyer puis supprimer » qui ne
supprime qu'une prise que golem.fm a entière."""
import json
import os
import zipfile

import pytest

from bridge import auth, backup, golemfm, rack_spaces as RS, takes, uploader

KIDS, OWNER_BAND = "b_kids", "b_owner"
DOC = {"band": {"id": OWNER_BAND}, "bands": [
    {"id": OWNER_BAND, "kind": "band", "people": [{"id": "me"}, {"id": "bass"}]},
    {"id": KIDS, "kind": "band", "attached": True, "attached_by": "Bass", "people": [{"id": "kid1"}, {"id": "bass"}]}]}


class Req:
    def __init__(self, method, path, tok=""):
        host = "192.168.0.22:8770"
        self.method = method
        self.headers = {"host": host, **({"x-golem-token": tok} if tok else {})}
        self.cookies, self.query_params = {}, {}
        self.url = type("U", (), {"path": path, "hostname": "192.168.0.22"})()
        self.client = type("C", (), {"host": "192.168.0.25"})()


DEVS = {"kidphone": {"id": "k", "kind": "Phone", "person": "kid1", "conductor": True},
        "bassphone": {"id": "b", "kind": "Phone", "person": "bass", "conductor": True},
        "tablet": {"id": "t", "kind": "Tablet", "person": "kid1"},
        "admin": {"id": "a", "admin": True, "kind": "Phone", "person": "kid1"}}


@pytest.fixture
def world(monkeypatch):
    doc = json.loads(json.dumps(DOC))
    monkeypatch.setattr(RS, "_band_doc", lambda: doc)
    monkeypatch.setattr(auth, "_device_by_token", lambda t: DEVS.get(t))
    return doc


# ── §5.5 les téléphones d'un autre groupe ────────────────────────────────────────────────────────────────────────
def test_le_telephone_d_un_autre_groupe_regarde_seulement(world):
    assert auth.allowed_http(Req("POST", "/api/recall", "kidphone")) is False        # le propriétaire joue
    assert auth.allowed_http(Req("GET", "/api/state", "kidphone")) is True           # regarder, oui
    assert auth.allowed_http(Req("POST", "/api/auth/sign-out", "kidphone")) is True  # se déconnecter, toujours
    assert auth.allowed_http(Req("POST", "/api/recall", "bassphone")) is True        # dans les deux groupes
    assert auth.allowed_http(Req("POST", "/api/recall", "tablet")) is True           # pas un téléphone
    assert auth.allowed_http(Req("POST", "/api/recall", "admin")) is True
    assert auth.rights_of(DEVS["kidphone"])["other_band"] is True
    assert auth.rights_of(DEVS["kidphone"])["control"] is False
    world["band"] = {"id": KIDS}                                                       # les enfants jouent
    assert auth.allowed_http(Req("POST", "/api/recall", "kidphone")) is True
    assert "other_band" not in auth.rights_of(DEVS["kidphone"])


def test_sans_groupe_rattache_rien_ne_change(monkeypatch):
    monkeypatch.setattr(RS, "_band_doc", lambda: {"band": {"id": OWNER_BAND}, "bands": [{"id": OWNER_BAND}]})
    monkeypatch.setattr(auth, "_device_by_token", lambda t: DEVS.get(t))
    assert auth.allowed_http(Req("POST", "/api/recall", "kidphone")) is True


# ── §2 rattacher et détacher : l'écran local seulement ───────────────────────────────────────────────────────────
def test_un_groupe_rattache_ne_touche_pas_a_la_machine(world):
    for method, path in (("POST", "/api/golemfm/attach"), ("GET", "/api/golemfm/attach/status"),
                         ("DELETE", "/api/golemfm/attachments/b_kids")):
        assert auth.allowed_http(Req(method, path, "kidphone")) is False, path        # un groupe rattaché joue, sans plus
        assert auth.allowed_http(Req(method, path, "bassphone")) is True, path        # le côté du propriétaire (2027-01-01)
        assert auth.allowed_http(Req(method, path, "admin")) is True, path


def test_le_code_approuve_tire_le_roster(monkeypatch):
    monkeypatch.setattr(golemfm, "_cfg", lambda: ("http://fm", "gmt_x"))
    calls, synced = [], []

    def req(path, body=None, token=None, base=None, method=None, **k):
        calls.append((method or ("POST" if body is not None else "GET"), path))
        if path == "/api/ext/golem/attach":
            return 200, {"code": "AB12CD", "expires_in": 600, "approve_url": "http://fm/attach?code=AB12CD"}
        if path.startswith("/api/ext/golem/attach/"):
            return 200, {"status": "attached", "band": {"id": KIDS, "name": "Kids"}}
        if path.startswith("/api/ext/golem/attachments/"):
            return 200, {"ok": True}
        return 404, "?"
    monkeypatch.setattr(golemfm, "_req", req)
    from bridge import roster
    monkeypatch.setattr(roster, "sync", lambda: synced.append(1) or {"ok": True})
    assert golemfm.attach_start()["code"] == "AB12CD"
    st = golemfm.attach_status()
    assert st["attached"] and st["band"]["id"] == KIDS and synced == [1]
    assert golemfm.attach_status() == {"active": False}                                # le code est consommé
    assert golemfm.detach_band(KIDS)["ok"] and synced == [1, 1]
    assert ("DELETE", "/api/ext/golem/attachments/b_kids") in calls


def test_un_code_expire_se_ferme(monkeypatch):
    monkeypatch.setattr(golemfm, "_cfg", lambda: ("http://fm", "gmt_x"))
    monkeypatch.setattr(golemfm, "_req", lambda path, **k: (200, {"code": "X", "expires_in": 600})
                        if path == "/api/ext/golem/attach" else (200, {"status": "expired"}))
    golemfm.attach_start()
    assert golemfm.attach_status() == {"active": False, "error": "expired"}


# ── §5.6 la sauvegarde du propriétaire ───────────────────────────────────────────────────────────────────────────
def _take(rec, name, band, files=("Mix.wav",)):
    d = rec / name
    d.mkdir()
    for f in files:
        (d / f).write_bytes(b"RIFF" + f.encode())
    (d / "take.json").write_text(json.dumps({"kind": "take", "band": {"id": band} if band else None}))
    return d


def test_la_sauvegarde_laisse_les_prises_des_autres(world, tmp_path, monkeypatch):
    rec = tmp_path / "recordings"; rec.mkdir()
    monkeypatch.setattr(takes, "RECORDINGS", str(rec))
    monkeypatch.setattr(backup, "RECORDINGS_DIR", str(rec))
    _take(rec, "perf-20261208-200000", OWNER_BAND)
    _take(rec, "perf-20261208-210000", KIDS)
    assert RS.foreign_take_names() == {"perf-20261208-210000"}
    z = tmp_path / "b.zip"
    with zipfile.ZipFile(z, "w") as zf:
        entries = []
        backup._add_dir_files(zf, str(rec), "recordings", entries, exts=backup.AUDIO_EXTS, skip=RS.foreign_take_names())
    names = zipfile.ZipFile(z).namelist()
    assert sorted(names) == ["recordings/perf-20261208-200000/Mix.wav", "recordings/perf-20261208-200000/take.json"]


# ── §5.4 envoyer puis supprimer ──────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def rec(tmp_path, monkeypatch):
    r = tmp_path / "recordings"; r.mkdir()
    monkeypatch.setattr(takes, "RECORDINGS", str(r))
    monkeypatch.setattr(golemfm, "_cfg", lambda: ("http://fm", "gmt_x"))
    return r


def _done(d, files):
    man = json.loads((d / "take.json").read_text())
    man["upload"] = {"state": "done", "files": files}
    (d / "take.json").write_text(json.dumps(man))


def test_une_prise_entiere_chez_golem_fm_quitte_le_rack(rec, monkeypatch):
    d = _take(rec, "perf-20261208-210000", KIDS, files=("Mix.wav", "di-guitar.wav"))
    _done(d, {"Mix.wav": {"filename": "Mix.flac", "sha256": "s1"}})
    man = json.loads((d / "take.json").read_text())
    man["upload_di"] = {"state": "done", "files": {"di-guitar.wav": {"filename": "di-guitar.flac", "sha256": "s2"}}}
    (d / "take.json").write_text(json.dumps(man))
    monkeypatch.setattr(golemfm, "_req", lambda path, **k: (200, {"id": 7, "tracks": [
        {"filename": "Mix.flac", "sha256": "s1", "done": True}, {"filename": "di-guitar.flac", "sha256": "s2", "done": True}]}))
    r = uploader.upload_and_remove_one(d.name)
    assert r["removed"] is True and not d.exists()


def test_un_sha_different_ou_une_piste_absente_garde_la_prise(rec, monkeypatch):
    d = _take(rec, "perf-20261208-210000", KIDS, files=("Mix.wav",))
    _done(d, {"Mix.wav": {"filename": "Mix.flac", "sha256": "s1"}})
    monkeypatch.setattr(golemfm, "_req", lambda path, **k: (200, {"id": 7, "tracks": [
        {"filename": "Mix.flac", "sha256": "AUTRE", "done": True}]}))
    r = uploader.upload_and_remove_one(d.name)
    assert r["removed"] is False and r["missing"] == ["Mix.wav"] and d.exists()
    monkeypatch.setattr(golemfm, "_req", lambda path, **k: (200, {"id": 7, "tracks": [
        {"filename": "Mix.flac", "sha256": "s1", "done": False}]}))
    assert uploader.upload_and_remove_one(d.name)["removed"] is False and d.exists()


def test_un_fichier_jamais_monte_garde_la_prise(rec, monkeypatch):
    d = _take(rec, "perf-20261208-210000", KIDS, files=("Mix.wav", "midi-keys.mid"))
    _done(d, {"Mix.wav": {"filename": "Mix.flac", "sha256": "s1"}})
    monkeypatch.setattr(golemfm, "_req", lambda path, **k: (200, {"id": 7, "tracks": [
        {"filename": "Mix.flac", "sha256": "s1", "done": True}]}))
    r = uploader.upload_and_remove_one(d.name)
    assert r["removed"] is False and r["missing"] == ["midi-keys.mid"] and d.exists()


def test_une_montee_qui_echoue_ne_supprime_rien(rec, monkeypatch):
    d = _take(rec, "perf-20261208-210000", KIDS)
    monkeypatch.setattr(uploader, "upload_take", lambda name, kinds=None: {"ok": False, "reason": "quota"})
    r = uploader.upload_and_remove_one(d.name)
    assert r["removed"] is False and d.exists()
    assert os.path.isdir(d)
