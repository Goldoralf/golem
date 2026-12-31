# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux : changer de carte son sans rester bloqué au démarrage (2026-11-29). La Volt rangée, l'iTwo branchée, golem
relancé : le Golem Engine s'arrêtait sur « carte introuvable », l'écran de chargement (qui remplace toute l'app) disait
« pick another card below » sans rien proposer ; « Use iTwo » ne relançait que REAPER ; et le moteur relancé par le
bridge rouvrait l'ancienne carte, lue une fois pour toutes à l'import. Rien de réel n'est touché : config et ini en
tmp_path, faux moteur."""
import asyncio
import json
import sys
import time

import pytest

from bridge import monitors

VOLT = {"id": "V276", "name": "Universal Audio Volt 276"}
ITWO = {"id": "iTwo", "name": "PreSonus AudioBox iTwo", "known": True}
MOTU = {"id": "UltraLite", "name": "MOTU UltraLite", "known": False}


def scan(active="V276", present=False, cands=(ITWO,)):
    return {"active": active, "active_present": present, "active_name": VOLT["name"] if active == "V276" else active,
            "candidates": list(cands), "known": [dict(VOLT, connected=not present), dict(ITWO)]}


@pytest.fixture
def auto(monkeypatch):
    adopted = []
    from bridge import routes_system
    monkeypatch.setattr(monitors, "_LINUX_CARD", {"tried": set(), "back": None, "switched": None,
                                                  "seen_present": False, "absent_scans": 0})

    async def fake(cid, why="settings", restart=True):
        adopted.append((cid, why))
        return {"ok": True, "card": {"id": cid}, "restarting": True}
    monkeypatch.setattr(routes_system, "adopt_alsa", fake)
    return adopted


def run(cur):
    return asyncio.run(monitors._linux_card_auto(cur))


def test_une_seule_autre_carte_golem_la_prend_une_fois(auto):
    assert run(scan()) == {} and auto == []                    # un relevé : l'USB s'énumère peut-être encore
    run(scan())
    assert auto == [("iTwo", "card-auto")]
    run(scan())
    assert len(auto) == 1                                       # jamais deux fois la même bascule
    out = run(scan(active="iTwo", present=True, cands=()))
    assert out["switched"] == {"from": "Universal Audio Volt 276", "to": "PreSonus AudioBox iTwo"}


def test_deux_cartes_golem_propose_sans_choisir(auto):
    run(scan(cands=(ITWO, MOTU)))
    run(scan(cands=(ITWO, MOTU)))
    assert auto == []


def test_debranchee_pendant_le_jeu_rien_ne_bascule(auto):
    run(scan(present=True, cands=()))                          # la carte a joué depuis le départ du bridge
    run(scan())
    run(scan())
    assert auto == []                                           # proposée par le bandeau, pas prise


def test_l_ancienne_carte_revenue_est_proposee(auto):
    run(scan()); run(scan())
    out = run(scan(active="iTwo", present=True, cands=({"id": "V276", "name": VOLT["name"], "known": True},)))
    assert out["back"] == "V276" and out["back_name"] == "Universal Audio Volt 276"
    run(scan(active="V276", present=True, cands=()))            # revenu dessus : plus rien à proposer
    assert monitors._LINUX_CARD["back"] is None


def test_une_bascule_refusee_ne_dit_pas_qu_elle_a_bascule(auto, monkeypatch):
    from fastapi.responses import JSONResponse
    from bridge import routes_system

    async def refuse(cid, why="settings", restart=True):
        return JSONResponse({"error": "no audio"}, status_code=400)
    monkeypatch.setattr(routes_system, "adopt_alsa", refuse)
    run(scan()); out = run(scan())
    assert "switched" not in out and monitors._LINUX_CARD["switched"] is None


# ── le moteur suit la carte ────────────────────────────────────────────────────────────────────────────────────────

def test_le_moteur_relit_la_carte_a_chaque_lancement(monkeypatch):
    from bridge.engine import ardour
    monkeypatch.setattr(ardour, "DEVICE", None)
    monkeypatch.setattr(ardour, "BACKEND", None)
    card = {"name": "Universal Audio Volt 276"}
    monkeypatch.setattr(ardour, "card_device", lambda: card["name"])
    assert ardour.launch_target()[1] == "Universal Audio Volt 276"
    card["name"] = "PreSonus AudioBox iTwo"                     # « Use iTwo » : la carte change, le bridge tourne
    assert ardour.launch_target()[1] == "PreSonus AudioBox iTwo"
    card["name"] = None
    assert ardour.launch_target() == ("None (Dummy)", "")
    monkeypatch.setattr(ardour, "DEVICE", "Sine Wave 1K, 1/3 Oct")   # un banc l'épingle
    monkeypatch.setattr(ardour, "BACKEND", "None (Dummy)")
    assert ardour.launch_target() == ("None (Dummy)", "Sine Wave 1K, 1/3 Oct")


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="adopt_alsa is the Linux path; the input map follows the OS's own card")
def test_use_relance_le_golem_engine_sur_la_nouvelle_carte(monkeypatch, tmp_path):
    from bridge import boot_progress, cards, engine, engines, install_receipt, midi_out, modes, routes_system
    from bridge import config as C
    (tmp_path / "io.json").write_text(json.dumps({"device": "hw:V276", "midi_out": "Volt MIDI"}))
    ini = tmp_path / "reaper.ini"
    ini.write_text("[audioconfig]\nalsa_indev=hw:V276\nalsa_outdev=hw:V276\n")
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(routes_system, "REAPER_INI", str(ini))
    monkeypatch.setattr(cards, "remember", lambda cid: {"id": cid, "name": "PreSonus AudioBox iTwo",
                                                        "inputs": 2, "outputs": 2})
    monkeypatch.setattr(cards, "midi_out_port", lambda cid: None)
    monkeypatch.setattr(install_receipt, "prior", lambda k, v: None)
    monkeypatch.setattr(midi_out, "reset_ports", lambda: None)
    monkeypatch.setattr(modes, "for_card", lambda dev: None)
    monkeypatch.setattr(boot_progress, "reset", lambda *a, **k: None)
    monkeypatch.setattr(routes_system, "_rack_reaper_pids", lambda: [])
    reaper = []
    monkeypatch.setattr(routes_system, "_restart_reaper_async", lambda **kw: reaper.append(kw))
    monkeypatch.setattr(engines, "current", lambda: "ardour")
    calls = []

    class Eng:
        def restart(self, why="requested"):
            calls.append((why, json.loads((tmp_path / "io.json").read_text())["device"]))
    monkeypatch.setattr(engine, "get", lambda: Eng())
    r = asyncio.run(routes_system.adopt_alsa("iTwo"))
    assert r["ok"] and r["restarting"]
    end = time.time() + 3
    while not calls and time.time() < end:
        time.sleep(0.02)
    assert calls == [("settings", "hw:iTwo")]                   # le moteur, relancé APRÈS io.json écrit
    assert reaper == []                                         # pas REAPER : il ne tourne pas sous le Golem Engine
    assert "alsa_indev=hw:iTwo" in ini.read_text()              # revenir à REAPER garde la bonne carte
    from bridge.state import state
    assert state.inputmap.get("card") == "hw:iTwo"              # la carte d'entrées de la NOUVELLE carte, pas la Volt


# ── golem neuf : aucune carte jamais choisie (2026-12-31, premier rack, XR18 et Golem Engine seul) ──────────────────

XR18 = {"id": "XR18", "name": "BEHRINGER XR18", "known": False}


def test_golem_neuf_la_seule_carte_branchee_est_inscrite(auto, monkeypatch):
    from bridge import config as C
    from bridge import routes_system
    monkeypatch.setattr(C, "alsa_card", lambda: "XR18")
    seen = []

    async def fake(cid, why="settings", restart=True):
        seen.append((cid, why, restart))
        return {"ok": True}
    monkeypatch.setattr(routes_system, "adopt_alsa", fake)
    neuf = scan(active="", present=False, cands=(XR18,))
    run(neuf)
    assert seen == []                                           # un relevé : l'USB s'énumère peut-être encore
    assert "switched" not in run(neuf)
    run(neuf)
    assert seen == [("XR18", "card-first", False)]              # le moteur joue déjà dessus : rien n'est coupé


def test_golem_neuf_deux_cartes_golem_ne_choisit_pas(auto):
    neuf = scan(active="", present=False, cands=(XR18, MOTU))
    run(neuf); run(neuf)
    assert auto == []


def _adoption(monkeypatch, tmp_path, engine_id):
    from bridge import cards, engine, engines, install_receipt, midi_out, modes, routes_system
    from bridge import config as C
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(routes_system, "REAPER_INI", str(tmp_path / "absent" / "reaper.ini"))
    monkeypatch.setattr(cards, "remember", lambda cid: {"id": cid, "name": "BEHRINGER XR18", "inputs": 18, "outputs": 18})
    monkeypatch.setattr(cards, "midi_out_port", lambda cid: None)
    monkeypatch.setattr(install_receipt, "prior", lambda k, v: None)
    monkeypatch.setattr(midi_out, "reset_ports", lambda: None)
    monkeypatch.setattr(modes, "for_card", lambda dev: None)
    monkeypatch.setattr(routes_system, "_rack_reaper_pids", lambda: [])
    monkeypatch.setattr(engines, "current", lambda: engine_id)
    calls = []
    monkeypatch.setattr(routes_system, "_restart_reaper_async", lambda **kw: calls.append("reaper"))

    class Eng:
        def restart(self, why="requested"):
            calls.append("engine")
    monkeypatch.setattr(engine, "get", lambda: Eng())
    return routes_system, calls


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="adopt_alsa is the Linux path")
def test_adopter_sans_reaper_installe(monkeypatch, tmp_path):
    rs, calls = _adoption(monkeypatch, tmp_path, "ardour")
    r = asyncio.run(rs.adopt_alsa("XR18", why="card-first", restart=False))
    assert r["ok"] and r["restarting"] is False and calls == []
    io = json.loads((tmp_path / "io.json").read_text())
    assert io["device"] == "hw:XR18" and io["outputs_count"] == 18
    assert not (tmp_path / "absent").exists()                   # aucun reaper.ini inventé


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="adopt_alsa is the Linux path")
def test_sous_reaper_un_ini_absent_reste_une_erreur(monkeypatch, tmp_path):
    rs, calls = _adoption(monkeypatch, tmp_path, "reaper")
    r = asyncio.run(rs.adopt_alsa("XR18"))
    assert getattr(r, "status_code", None) == 500 and calls == []


def test_le_releve_des_cartes_marche_sans_io_json(monkeypatch, tmp_path):
    """Le vrai _poll_cards : l'absence d'io.json rendait None, donc jamais de candidate ni de bannière."""
    from bridge import cards
    from bridge import config as C
    if sys.platform != "linux":
        pytest.skip("the Linux poll")
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(cards, "registry", lambda: [])
    monkeypatch.setattr(cards, "connected", lambda: [{"index": 1, "id": "XR18", "name": "BEHRINGER XR18"}])
    seen = []

    async def stop(cur):
        seen.append(cur)
        raise asyncio.CancelledError
    monkeypatch.setattr(monitors, "_linux_card_auto", stop)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(monitors._poll_cards())
    assert seen[0]["active"] == "" and [c["id"] for c in seen[0]["candidates"]] == ["XR18"]
