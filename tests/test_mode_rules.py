# SPDX-License-Identifier: GPL-3.0-or-later
"""Qui décide du son dans un mode, et ce qu'un joueur peut y faire (docs/modes.md §4.7, docs/rehearsal.md §3)."""
import json

import pytest

from bridge import modes, rehearsal, store
from bridge.state import state


@pytest.fixture
def rack(tmp_path, monkeypatch):
    monkeypatch.setattr(modes, "LOCAL_DIR", str(tmp_path))
    monkeypatch.setattr(modes, "STATE_FILE", str(tmp_path / ".mode.json"))
    monkeypatch.setattr("bridge.rigstatus.push_soon", lambda *a, **k: None)
    saved = state.mode, state.preset_id
    yield tmp_path
    state.mode, state.preset_id = saved


@pytest.fixture
def client(rack, monkeypatch):
    from fastapi.testclient import TestClient
    from bridge import app, auth
    monkeypatch.setattr(auth, "allowed_http", lambda r: True)
    return TestClient(app.app)


def _mode(mid):
    return next(m for m in modes.list_modes() if m["id"] == mid)


def test_les_modes_livres_disent_leurs_regles():
    got = {m["id"]: (m["sound"], m["own_stomps"], m["edit_structure"]) for m in modes._read_dir(modes.MODES_DIR).values()}
    assert got == {"pedalboard": ("player", True, False), "studio": ("player", True, True), "accompaniment": ("player", True, True),
                   "rehearsal": ("player", True, True), "gig": ("preset", True, False)}


def test_une_surcharge_d_avant_garde_les_regles_livrees(rack):
    (rack / "gig.json").write_text(json.dumps({"id": "gig", "name": "Gig", "desc": "On stage — locked UI, nothing touchable can break the set"}))
    (rack / "mine.json").write_text(json.dumps({"id": "mine", "name": "Mine", "desc": "On stage — locked UI, nothing touchable, mine"}))
    g, mine = _mode("gig"), _mode("mine")
    assert g["sound"] == "preset" and g["desc"] == modes.factory_def("gig")["desc"] and g["tagline"]
    assert mine["sound"] == "player" and mine["desc"].endswith("mine")           # le texte d'un mode à soi ne bouge pas


def test_un_aller_retour_rend_le_mode_livre(rack):
    m = _mode("rehearsal")
    modes.commit(modes.apply_update(m, {"sound": "preset", "own_stomps": False}))
    assert _mode("rehearsal")["_modified"] and not modes.players_lead(_mode("rehearsal"))
    modes.commit(modes.apply_update(_mode("rehearsal"), {"sound": "player", "own_stomps": True}))
    assert not _mode("rehearsal")["_modified"]


def test_une_valeur_inconnue_est_refusee(rack):
    assert [k for k, _ in modes.validate_update({"sound": "foot", "own_stomps": 1, "edit_structure": "no"})] == ["sound", "own_stomps", "edit_structure"]
    m = modes.apply_update(_mode("gig"), {"sound": "foot", "own_stomps": 1})
    assert m["sound"] == "preset" and m["own_stomps"] is True


def test_le_mode_actif_ne_ferme_pas_une_repete_qui_joue(client):
    state.mode, state.preset_id = _mode("rehearsal"), store.REHEARSAL_ID
    r = client.post("/api/mode/update", json={"id": "rehearsal", "sound": "preset"})
    assert r.status_code == 409 and "make it a song first" in r.json()["error"] and modes.players_lead(_mode("rehearsal"))
    assert client.post("/api/mode/update", json={"id": "studio", "sound": "preset"}).status_code == 200      # un autre mode : libre


def test_structure_fixe(rack):
    state.mode = _mode("pedalboard")
    with pytest.raises(rehearsal.Refused, match="fixed in Pedalboard"):
        rehearsal.edit_section({"op": "add", "name": "Verse"})


def test_stomps_du_telephone_quand_le_preset_decide(client, monkeypatch):
    from bridge import auth
    monkeypatch.setattr(auth, "device_of", lambda r: {"kind": "Phone", "role": "Bass"})
    state.preset_id = None
    ask = lambda: client.post("/api/lane/stomp", json={"block": "x"}).json()["error"]
    state.mode = {**_mode("gig"), "own_stomps": False}
    assert ask() == "in Gig the preset switches the pedals"
    state.mode = _mode("gig")
    assert "the preset switches" not in ask()
    state.mode = {**_mode("rehearsal"), "own_stomps": False}                     # chacun son son : ce réglage ne joue pas
    assert "the preset switches" not in ask()
