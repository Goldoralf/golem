# SPDX-License-Identifier: GPL-3.0-or-later
"""macOS : golem trouve la carte branchée tout seul, au démarrage (2026-11-29, codé à l'aveugle) — la règle de Windows
(test_card_autoswitch_windows.py) et de Linux (test_card_autoswitch_linux.py) sur des périphériques Core Audio. La
carte configurée (reaper.ini coreaudioindevnew) absente de l'inventaire, UNE seule autre interface branchée : golem la
prend et le dit ; l'ancienne revenue est proposée. Faux inventaire, faux REAPER : tourne partout (CI Linux)."""
import asyncio
import sys
import time

import pytest

from bridge import cards, desktop_audio, desktop_midi, monitors, routes_system


@pytest.fixture
def mac(monkeypatch):
    """Un Mac dont la carte configurée est la Volt ; `world` dit ce qui est branché et ce que REAPER a ouvert."""
    for module in (cards, monitors, desktop_audio, routes_system, desktop_midi):
        monkeypatch.setattr(module.sys, "platform", "darwin")
    world = {"interfaces": ["AudioBox iTwo"], "opened": None, "configured": "Volt 276"}
    monkeypatch.setattr(cards, "mac_interfaces", lambda: list(world["interfaces"]))
    monkeypatch.setattr(cards, "mac_opened_input", lambda: world["opened"])
    monkeypatch.setattr(cards, "registry", lambda: [])
    monkeypatch.setattr(monitors, "_CARD_AUTO", {"tried": set(), "back": None, "switched": None, "seen_present": False})
    monkeypatch.setattr(monitors, "_MAC_CARD", {"absent_scans": 0})
    adopted = []

    def adopt(device, why="adopt"):
        adopted.append((device, why))
        world["configured"] = device
        return {"phase": "starting"}
    monkeypatch.setattr(desktop_audio, "adopt", adopt)
    return world, adopted


def scan(world):
    present = world["opened"] is not None and world["opened"] == world["configured"]
    return monitors._mac_cards(world["configured"], present)


def test_la_carte_absente_et_une_seule_autre_branchee_golem_la_prend(mac):
    world, adopted = mac
    first = scan(world)
    assert [c["id"] for c in first["candidates"]] == ["AudioBox iTwo"] and adopted == []   # un relevé ne suffit pas
    scan(world)
    assert adopted == [("AudioBox iTwo", "card-auto")] and world["configured"] == "AudioBox iTwo"
    restarting = scan(world)                                           # REAPER se rouvre : la bascule se dit déjà
    assert restarting["switched"] == {"from": "Volt 276", "to": "AudioBox iTwo"}
    world["opened"] = "AudioBox iTwo"                                  # REAPER rouvert sur l'iTwo
    after = scan(world)
    assert after["switched"] == {"from": "Volt 276", "to": "AudioBox iTwo"} and "back" not in after
    world["interfaces"].append("Volt 276")                             # la Volt revient : proposée, jamais reprise seule
    back = scan(world)
    assert back["back"] == "Volt 276" and adopted == [("AudioBox iTwo", "card-auto")]


def test_la_carte_branchee_mais_pas_ouverte_ne_bascule_pas(mac):
    # REAPER a démarré avant que la Volt finisse de s'énumérer : il tient le micro du Mac, la Volt est là — basculer sur
    # l'iTwo la quitterait
    world, adopted = mac
    world["interfaces"] = ["Volt 276", "AudioBox iTwo"]
    for _ in range(3):
        scan(world)
    assert adopted == []


def test_deux_autres_cartes_rien_ne_bascule_les_deux_sont_proposees(mac):
    world, adopted = mac
    world["interfaces"] = ["AudioBox iTwo", "Scarlett 2i2 USB"]
    for _ in range(3):
        out = scan(world)
    assert adopted == [] and [c["id"] for c in out["candidates"]] == ["AudioBox iTwo", "Scarlett 2i2 USB"]


def test_debranchee_pendant_le_jeu_rien_ne_bascule(mac):
    world, adopted = mac
    world["interfaces"], world["opened"] = ["Volt 276", "AudioBox iTwo"], "Volt 276"
    scan(world)                                                        # la Volt a joué
    world["interfaces"], world["opened"] = ["AudioBox iTwo"], None     # débranchée sur scène
    for _ in range(3):
        scan(world)
    assert adopted == []                                               # le bandeau propose, rien ne change seul


def test_les_peripheriques_du_systeme_ne_basculent_jamais(mac):
    world, adopted = mac
    world["configured"] = desktop_audio.DEFAULT_DEVICE
    for _ in range(3):
        monitors._mac_cards(world["configured"], False)
    assert adopted == []


def test_une_bascule_essayee_ne_se_refait_pas(mac, monkeypatch):
    world, adopted = mac
    calls = []

    def refuse(device, why="adopt"):
        calls.append(device)
        raise RuntimeError("REAPER is restarting")
    monkeypatch.setattr(desktop_audio, "adopt", refuse)
    for _ in range(5):
        out = scan(world)
    assert calls == ["AudioBox iTwo"] and "switched" not in out


def test_le_releve_mac_tourne_hors_de_la_boucle(mac, monkeypatch):
    # system_profiler (~1 s) ne doit jamais tourner sur la boucle asyncio : _poll_cards passe par l'exécuteur
    import inspect
    src = inspect.getsource(monitors._poll_cards)
    assert "run_in_executor(None, _mac_cards" in src and "cards_mod.connected() if c[\"id\"] != driver" not in src


# ── desktop_audio.adopt sous macOS : le chemin de Windows, sur un périphérique Core Audio ──────────────────────────

def _settings():
    return {"platform": "macos", "inputs": [desktop_audio.DEFAULT_DEVICE, "AudioBox iTwo", "USB Mic"],
            "outputs": [desktop_audio.DEFAULT_DEVICE, "AudioBox iTwo", "MacBook Pro Speakers"],
            "input_device": "Volt 276", "output_device": "Volt 276",
            "sample_rate": 48000, "sample_rate_use": True, "buffer_size": 128, "buffer_size_use": True}


def test_adopt_mac_ecrit_entree_et_sortie_et_les_prises_din_suivent(monkeypatch):
    monkeypatch.setattr(desktop_audio.sys, "platform", "darwin")
    monkeypatch.setattr(desktop_audio, "settings", _settings)
    sent, followed = {}, []
    monkeypatch.setattr(desktop_audio, "start_apply", lambda body, **kw: sent.update(body) or {"phase": "starting"})
    monkeypatch.setattr(desktop_midi, "follow_card", lambda d=None: followed.append(d) or {})
    assert desktop_audio.adopt("AudioBox iTwo", why="card-auto") == {"phase": "starting"}
    assert sent["input_device"] == sent["output_device"] == "AudioBox iTwo" and sent["buffer_size"] == 128
    assert followed == ["AudioBox iTwo"]
    sent.clear()
    desktop_audio.adopt("USB Mic")                                     # un micro seul : la sortie reste
    assert sent["input_device"] == "USB Mic" and sent["output_device"] == "Volt 276"
    with pytest.raises(ValueError, match="CoreAudio input"):
        desktop_audio.adopt("Unplugged Card")


def test_la_route_adopt_mac_passe_par_adopt(monkeypatch):
    for module in (desktop_audio, routes_system):
        monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(desktop_audio, "settings", _settings)
    seen = []
    monkeypatch.setattr(desktop_audio, "adopt", lambda d, why="adopt": seen.append(d) or {"phase": "starting"})
    assert asyncio.run(routes_system.cards_adopt({"id": "AudioBox iTwo"}))["ok"] and seen == ["AudioBox iTwo"]
    r = asyncio.run(routes_system.cards_adopt({"id": "Unplugged Card"}))
    assert r.status_code == 400 and seen == ["AudioBox iTwo"]


# ── les prises DIN suivent la carte : CoreMIDI nomme les ports d'une interface d'après elle ─────────────────────────

def test_les_prises_de_la_carte_se_reconnaissent_a_leur_nom():
    names = ["Volt 276", "AudioBox iTwo MIDI In", "AudioBox iTwo MIDI Out", "MPK Mini Mk II", "IAC Driver Bus 1"]
    mine, others = desktop_midi.mac_card_ports_from(names, "AudioBox iTwo", ["Volt 276", "AudioBox iTwo"])
    assert mine == {"audiobox itwo midi in", "audiobox itwo midi out"} and others == {"volt 276"}
    assert desktop_midi.mac_card_ports_from(names, "MIC", [])[0] == set()     # trop court pour rattacher quoi que ce soit


def test_follow_card_mac_passe_le_pedalier_sur_la_nouvelle_carte(monkeypatch):
    monkeypatch.setattr(desktop_midi.sys, "platform", "darwin")
    monkeypatch.setattr(desktop_midi, "ports", lambda: {"in": ["AudioBox iTwo", "MPK Mini Mk II"],
                                                        "out": ["AudioBox iTwo", "MPK Mini Mk II"]})
    monkeypatch.setattr(desktop_midi, "din_port", lambda k: "Volt 276")
    monkeypatch.setattr(desktop_audio, "_CA_CACHE", {"at": 0.0, "val": None})
    moved = {}
    monkeypatch.setattr(desktop_midi, "set_din_port", lambda kind, name: moved.update({kind: name}))
    assert desktop_midi.follow_card("AudioBox iTwo") == {"in": "AudioBox iTwo", "out": "AudioBox iTwo"}
    assert moved == {"in": "AudioBox iTwo", "out": "AudioBox iTwo"}


def test_les_prises_de_la_carte_active_ne_sont_pas_des_controleurs_usb(monkeypatch):
    monkeypatch.setattr(desktop_midi.sys, "platform", "darwin")
    monkeypatch.setattr(desktop_midi, "ports", lambda: {"in": ["Volt 276", "MPK Mini Mk II"], "out": ["Volt 276"]})
    monkeypatch.setattr(desktop_midi, "din_port", lambda k: None)
    monkeypatch.setattr(desktop_midi, "usb_ids", lambda names=None: {})
    monkeypatch.setattr(cards, "mac_opened_input", lambda: "Volt 276")
    monkeypatch.setattr(desktop_audio, "_CA_CACHE", {"at": time.monotonic(), "val": {"details": {
        "Volt 276": {"transport": "usb", "inputs": 2, "outputs": 2}}}})
    monkeypatch.setattr(desktop_midi, "_CARD_PORTS", {"key": None, "val": set(), "iface": set(), "busy": None})
    assert [d["name"] for d in desktop_midi.usb_devices()] == ["MPK Mini Mk II"]
    assert sys.platform == "darwin"
