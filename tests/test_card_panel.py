# SPDX-License-Identifier: GPL-3.0-or-later
"""La face d'une console et la paire où golem revient (2026-12-31, XR18). Rien de réel : config en tmp_path, faux moteur."""
import asyncio
import json
import sys

import pytest

from bridge import cards, inputmap
from bridge import config as C

XR18 = {"id": "XR18", "usb": "1397:00d4", "name": "BEHRINGER XR18", "inputs": 18, "outputs": 18}


@pytest.fixture
def rack(monkeypatch, tmp_path):
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(cards, "CARDS_DIR", str(tmp_path / "cards"))
    (tmp_path / "cards").mkdir()
    (tmp_path / "cards" / "XR18.json").write_text(json.dumps(XR18))
    (tmp_path / "cards" / "V276.json").write_text(json.dumps({"id": "V276", "usb": "2b5a:0023", "inputs": 2, "outputs": 2}))
    (tmp_path / "io.json").write_text(json.dumps({"device": "hw:XR18", "outputs_count": 18}))
    monkeypatch.delenv("GOLEM_ALSA_CARD", raising=False)
    monkeypatch.setattr(C, "alsa_card", lambda: "XR18")
    return tmp_path


def test_la_face_du_xr18_couvre_ses_18_entrees(rack):
    p = cards.panel("XR18")
    chans = [c for g in p["inputs"] for c in range(g["from"], g["to"] + 1)]
    assert chans == list(range(1, 19))
    assert [(g["id"], len(g.get("names") or []) or g["count"]) for g in p["outputs"]] == [("aux", 6), ("main", 2), ("phones", 1)]
    assert cards.panel("V276") is None and cards.main_out("V276") == "1-2" and cards.main_out("") == "1-2"


def test_la_paire_de_retour_17_18_par_defaut_puis_choisie(rack, monkeypatch):
    assert cards.main_out("XR18") == "17-18"
    cards.set_main_out("XR18", "15-16")
    assert cards.main_out("XR18") == "15-16"
    monkeypatch.setattr(cards, "probe", lambda cid: dict(XR18, probed=True))
    assert cards.remember("XR18")["main_out"] == "15-16"         # une nouvelle sonde garde le choix
    for bad in ("9-10", "", "17"):
        with pytest.raises(ValueError):
            cards.set_main_out("XR18", bad)
    with pytest.raises(ValueError):
        cards.set_main_out("V276", "1-2")


def test_le_moteur_recoit_la_paire_a_son_lancement(rack, monkeypatch):
    from bridge.engine import ardour
    monkeypatch.setattr(ardour, "DEVICE", None)
    assert ardour.main_out_env() == {"GOLEM_ENGINE_MAIN_OUT": "17"}
    cards.set_main_out("XR18", "1-2")
    assert ardour.main_out_env() == {}
    monkeypatch.setattr(ardour, "DEVICE", "banc")
    cards.set_main_out("XR18", "17-18")
    assert ardour.main_out_env() == {}                           # un banc épingle sa carte


def test_choisir_la_paire_relance_le_golem_engine(rack, monkeypatch):
    from bridge import engine, engines, routes_system
    monkeypatch.setattr(sys, "platform", "linux")
    calls = []

    class Eng:
        def restart(self, why="requested"):
            calls.append((why, cards.main_out("XR18")))
    monkeypatch.setattr(engine, "get", lambda: Eng())
    monkeypatch.setattr(engines, "current", lambda: "ardour")
    monkeypatch.setattr(routes_system.state, "perf", {"recording": False})
    assert asyncio.run(routes_system.cards_main_out({"pair": "13-14"}))["ok"]
    assert calls == [("main-out", "13-14")]                      # écrite AVANT le lancement qui la relit
    assert asyncio.run(routes_system.cards_main_out({"pair": "3-4"})).status_code == 400
    monkeypatch.setattr(routes_system.state, "perf", {"recording": True})
    assert asyncio.run(routes_system.cards_main_out({"pair": "17-18"})).status_code == 409
    monkeypatch.setattr(engines, "current", lambda: "reaper")
    assert asyncio.run(routes_system.cards_main_out({"pair": "17-18"})).status_code == 409
    assert len(calls) == 1


def test_le_nombre_de_prises_usb_se_regle(rack):
    from bridge import routes_system
    assert inputmap.usb_count() == 4
    assert asyncio.run(routes_system.cards_usb_count({"count": 6}))["count"] == 6
    assert [u["ch"] for u in inputmap.usb_ports()] == [f"usb{n}" for n in range(1, 7)]
    assert json.loads((rack / "io.json").read_text())["device"] == "hw:XR18"      # le reste d'io.json survit
    for bad in (0, 9, "5", None, True):
        assert asyncio.run(routes_system.cards_usb_count({"count": bad})).status_code == 400


def test_les_deux_routes_sont_reservees_a_l_admin():
    from bridge import auth
    assert "/api/cards/" in auth.ADMIN_PREFIX


def test_les_instruments_sans_liste_de_golem_fm(monkeypatch, tmp_path):
    """Rack neuf : pas encore de liste reçue — la fiche d'une entrée répondait 500."""
    import importlib

    from bridge import instruments
    fresh = importlib.reload(instruments)
    monkeypatch.setattr(fresh, "REMOTE_FILE", str(tmp_path / "absent.json"))
    assert fresh.for_role("guitar") == [] and fresh.version() == 0
