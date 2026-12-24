# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit des échanges rack ⇄ golem.fm (2026-12-24) : ce que le rack envoie et lit, comparé au code du site."""
import hashlib
import io
import json
import time

import pytest

from bridge import config as C


# ── jobs ─────────────────────────────────────────────────────────────────────────────────────────
def test_upload_di_prend_le_public_id_jamais_le_slug(monkeypatch):
    from bridge import tones_jobs, uploader
    got = []
    monkeypatch.setattr(uploader, "queue_di", lambda uid, band=None: got.append(band) or {"queued": [uid]})
    tones_jobs._upload_di({"uid": "perf-1", "band": "night-shift", "space": "b_haw6vqzh5u"})
    tones_jobs._upload_di({"uid": "perf-1", "band": "night-shift"})        # un slug seul : le tag de la prise
    tones_jobs._upload_di({"uid": "perf-1", "band": "b_haw6vqzh5u"})
    assert got == ["b_haw6vqzh5u", None, "b_haw6vqzh5u"]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_un_fichier_telecharge_est_verifie_par_son_sha(tmp_path, monkeypatch):
    from bridge import golemfm, tones_jobs
    good = b"capture NAM"
    sha = hashlib.sha256(good).hexdigest()
    monkeypatch.setattr(golemfm, "_cfg", lambda: ("http://x", "tok"))
    served = {"body": b"capture NAM tronq"}
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(served["body"]))
    dest = tmp_path / "m.nam"
    with pytest.raises(RuntimeError, match="does not match its sha256"):
        tones_jobs._download_raw(sha, str(dest))
    assert not dest.exists() and not (tmp_path / "m.nam.tmp").exists()
    served["body"] = good
    assert tones_jobs._download_raw(sha, str(dest)) == "ok" and dest.read_bytes() == good
    assert tones_jobs._download_raw(sha, str(dest)) == "skip"                  # le BON fichier est sauté
    dest.write_bytes(b"ancienne version")                                       # un autre contenu au même chemin
    assert tones_jobs._download_raw(sha, str(dest)) == "ok" and dest.read_bytes() == good


# ── rapports ─────────────────────────────────────────────────────────────────────────────────────
def test_un_rapport_refuse_ne_bloque_pas_les_suivants(monkeypatch):
    from bridge import diag
    rows = [{"report_id": "a"}, {"report_id": "b"}, {"report_id": "c"}]
    answers = {"a": (False, "HTTP 422: bad zip"), "b": (True, {}), "c": (True, {})}
    sent = []
    monkeypatch.setattr(diag, "auto", lambda: True)
    monkeypatch.setattr(diag, "index", lambda: rows)
    monkeypatch.setattr(diag, "send", lambda rid, timeout=0: sent.append(rid) or answers[rid])
    assert diag.flush_pending() == 2 and sent == ["a", "b", "c"]
    answers["a"] = (False, "HTTP 503: down")                                    # injoignable : on s'arrête
    sent.clear()
    assert diag.flush_pending() == 0 and sent == ["a"]


# ── inventaire ───────────────────────────────────────────────────────────────────────────────────
def test_la_memoire_de_l_inventaire_suit_la_destination(tmp_path, monkeypatch):
    from bridge import inventory
    monkeypatch.setattr(C, "SONGS_DIR", str(tmp_path))
    dest = {"k": "http://dev@dev-1"}
    monkeypatch.setattr(inventory, "_dest", lambda: dest["k"])
    inventory._set_mem({"bk:1": "e1"})
    assert inventory._mem() == {"bk:1": "e1"}
    dest["k"] = "https://golem.fm@prod-7"                                       # autre serveur, autre compte
    assert inventory._mem() == {}                                               # → instantané complet
    json.dump({"bk:1": "e1"}, open(tmp_path / ".inventory.json", "w"))         # fichier d'avant : gardé
    assert inventory._mem() == {"bk:1": "e1"}


# ── battement ────────────────────────────────────────────────────────────────────────────────────
def _light_min(monkeypatch, tmp_path):
    from bridge import rigstatus
    monkeypatch.setattr(C, "ROOT", str(tmp_path))
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path / "config"))
    for name in ("health_state_doc", "engine_state_doc", "power_doc", "engine_doc", "health_doc", "controllers_doc",
                 "cards_doc", "inputs_doc", "captures", "keys_instruments", "xruns_doc", "thermal_doc"):
        monkeypatch.setattr(rigstatus, name, lambda *a, **k: None)
    monkeypatch.setattr(rigstatus, "golem_version", lambda: "v1.9.0")
    monkeypatch.setattr(rigstatus, "reaper_version", lambda: "7.86")
    return rigstatus


def test_le_battement_dit_l_espace_courant(tmp_path, monkeypatch):
    from bridge import roster
    rs = _light_min(monkeypatch, tmp_path)
    doc = {"band": {"id": "b_djsqupcj2e", "name": "x"}}
    monkeypatch.setattr(roster, "read", lambda: doc)
    assert rs.light()["space"] == "b_djsqupcj2e"
    doc["band"] = None                                                          # « Aucun » choisi
    st = rs.light()
    assert "space" in st and st["space"] is None
    doc["band"] = {"id": "sexy-chocolat"}                                       # groupe local pas synchronisé
    assert "space" not in rs.light()                                            # on ne sait pas : absent


def test_les_versions_repartent_une_fois_par_jour(tmp_path, monkeypatch):
    rs = _light_min(monkeypatch, tmp_path)
    v = {"os": "ubuntu 24.04", "components": []}
    monkeypatch.setattr(rs, "versions_doc", lambda: v)
    monkeypatch.setattr(rs, "_versions_sent", {"hash": rs._versions_hash(v), "at": time.time()})
    assert "versions" not in rs.light()
    rs._versions_sent["at"] = time.time() - 90000
    assert rs.light()["versions"] == v


# ── présence ─────────────────────────────────────────────────────────────────────────────────────
def test_la_presence_ne_porte_que_ce_que_golem_fm_accepte(monkeypatch):
    from bridge import connect
    monkeypatch.setattr(connect, "mdns_host", lambda: "golem_1.local")         # « _ » : refusé par golem.fm
    monkeypatch.setattr(connect, "_wifi", lambda: {})
    monkeypatch.setattr(connect, "_band", lambda: None)
    addr = {"ipv4": [{"ip": "203.0.113.7", "dev": "eth0"}, {"ip": "192.168.1.20", "dev": "wlan0"}],
            "ap": False, "ipv6_prefixes": []}
    p = connect.presence_payload(addr)
    assert p["urls"] == ["http://192.168.1.20:%d" % connect.PORT] and p["host"] is None
    monkeypatch.setattr(connect, "mdns_host", lambda: "golem-1.local")
    p = connect.presence_payload(addr)
    assert p["urls"][-1] == "http://golem-1.local:%d" % connect.PORT and p["host"] == "golem-1.local"
