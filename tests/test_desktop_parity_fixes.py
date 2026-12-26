# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit de parité Linux / Windows / macOS (2026-12-25) : ce que le bureau faisait moins bien que le rack."""
import signal

import pytest

from bridge import config as C
from bridge.state import state


# ── macOS : « Restart REAPER » sur un REAPER dont les scripts n'ont pas démarré ──────────────────────
def test_mac_ferme_de_force_le_reaper_de_golem_et_lui_seul(monkeypatch):
    from provision import desktop, desktop_window
    monkeypatch.setattr(desktop_window.sys, "platform", "darwin")
    monkeypatch.setattr(desktop, "_golem_reaper_pids", lambda: {111})
    alive = {"pids": {111, 222}}
    monkeypatch.setattr(desktop, "reaper_pids", lambda: set(alive["pids"]))
    sent = []

    def kill(pid, sig):
        sent.append((pid, sig))
        if sig == signal.SIGTERM:
            alive["pids"].discard(pid)
    monkeypatch.setattr("os.kill", kill)
    assert desktop_window.force_close_reaper({111, 222}) == 1      # 222 = un REAPER ouvert à la main
    assert sent == [(111, signal.SIGTERM)]
    sent.clear()
    assert desktop_window.force_close_reaper(set()) == 1           # aucun PID enregistré (open -j) : celui de golem
    assert sent == [(111, signal.SIGTERM)]


def test_mac_un_reaper_qui_resiste_recoit_sigkill(monkeypatch):
    from provision import desktop, desktop_window
    monkeypatch.setattr(desktop_window.sys, "platform", "darwin")
    monkeypatch.setattr(desktop, "_golem_reaper_pids", lambda: {111})
    monkeypatch.setattr(desktop, "reaper_pids", lambda: {111})
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)         # absent du module sous Windows
    sent = []
    monkeypatch.setattr("os.kill", lambda pid, sig: sent.append(sig))
    assert desktop_window._mac_force_close(set(), grace=0.3) == 1
    assert sent == [signal.SIGTERM, signal.SIGKILL]


# ── carte débranchée : la reprise automatique ne brûle pas sa tentative ──────────────────────────────
@pytest.fixture
def cards(monkeypatch):
    before = state.cards
    yield
    state.cards = before


def test_windows_pilote_disparu_est_une_carte_debranchee(cards, monkeypatch):
    from bridge import monitors
    monkeypatch.setattr(monitors.sys, "platform", "win32")
    state.cards = {"active": "Volt", "active_name": "Volt", "active_present": False, "active_gone": True}
    assert monitors._active_card_missing() == "Volt"
    state.cards = {**state.cards, "active_gone": False}             # REAPER a ouvert autre chose : pas « débranchée »
    assert monitors._active_card_missing() is None


def test_mac_peripherique_absent_est_une_carte_debranchee(cards, monkeypatch):
    from bridge import monitors
    monkeypatch.setattr(monitors.sys, "platform", "darwin")
    state.cards = {"active": "Volt 2", "active_name": "Volt 2", "active_present": False}
    assert monitors._active_card_missing() == "Volt 2"
    state.cards = {**state.cards, "active_present": None}           # inconnu : on ne conclut rien
    assert monitors._active_card_missing() is None


# ── prises DIN : la carte active les donne quand rien n'est choisi ───────────────────────────────────
def test_la_prise_din_de_la_carte_sert_par_defaut(cards, tmp_path, monkeypatch):
    from bridge import desktop_midi
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(desktop_midi.sys, "platform", "win32")
    for k in ("GOLEM_FCB_PORT", "GOLEM_MIDI_PORT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(desktop_midi, "ports", lambda: {"in": ["Volt 276", "MPK mini"], "out": ["Volt 276"]})
    monkeypatch.setattr(desktop_midi, "card_ports", lambda names, driver=None: {"volt 276"})
    state.cards = {"active": "Universal Audio Volt"}
    assert desktop_midi.din_port("in") == "Volt 276" and desktop_midi.din_source("in") == "card"
    assert desktop_midi.din_port("out") == "Volt 276"
    desktop_midi.set_din_port("in", "MPK mini")                     # un choix à l'écran l'emporte
    assert desktop_midi.din_port("in") == "MPK mini" and desktop_midi.din_source("in") == "screen"
    monkeypatch.setattr(desktop_midi, "card_ports", lambda names, driver=None: set())
    assert desktop_midi.din_port("out") is None                     # une carte sans prise MIDI : rien


def test_linux_n_invente_pas_de_prise(monkeypatch):
    from bridge import desktop_midi
    monkeypatch.setattr(desktop_midi.sys, "platform", "linux")
    assert desktop_midi.card_default("in") is None


# ── Windows : toutes les voies de la carte, pas 1-2 ─────────────────────────────────────────────────
def test_une_autre_carte_ouvre_toutes_ses_voies(monkeypatch):
    from bridge import desktop_audio, roundtrip_asio
    monkeypatch.setattr(roundtrip_asio, "channels", lambda dev: {"inputs": 18, "outputs": 18})
    u = desktop_audio._open_all_channels({"asio_driver_name": '"X18/XR18"', "asio_input0": "0", "asio_input1": "1",
                                          "asio_output0": "0", "asio_output1": "1"})
    assert (u["asio_input1"], u["asio_output1"]) == ("17", "17")


def test_pilote_illisible_la_plage_reste(monkeypatch):
    from bridge import desktop_audio, roundtrip_asio

    def busy(dev):
        raise roundtrip_asio.Busy("the ASIO driver is in use")
    monkeypatch.setattr(roundtrip_asio, "channels", busy)
    u = desktop_audio._open_all_channels({"asio_driver_name": '"Volt"', "asio_input1": "1", "asio_output1": "1"})
    assert (u["asio_input1"], u["asio_output1"]) == ("1", "1")


def test_adopt_garde_la_plage_du_meme_pilote(monkeypatch):
    from bridge import desktop_audio, desktop_midi, engines
    monkeypatch.setattr(desktop_audio.sys, "platform", "win32")
    cur = {"drivers": ["Volt", "X18/XR18"], "driver": "Volt", "sample_rate": 48000, "sample_rate_use": False,
           "buffer_size": 256, "buffer_size_use": True, "input_first": 0, "input_last": 3,
           "output_first": 0, "output_last": 3}
    monkeypatch.setattr(desktop_audio, "settings", lambda: cur)
    monkeypatch.setattr(desktop_midi, "follow_card", lambda d=None: {})
    monkeypatch.setattr(engines, "current", lambda: "reaper")
    got = []
    monkeypatch.setattr(desktop_audio, "start_apply", lambda req, **k: got.append(req) or {"phase": "starting"})
    desktop_audio.adopt("Volt")
    assert got[-1]["input_last"] == 3 and not got[-1].get("full_range")
    desktop_audio.adopt("X18/XR18")
    assert got[-1]["full_range"] is True
    _, updates = desktop_audio.validate(got[-1], {**cur, "asio": {}})
    assert updates.get("_full_range") == "1"


def test_premier_demarrage_seme_toutes_les_voies(tmp_path):
    from provision import desktop
    ini = tmp_path / "reaper.ini"
    ini.write_text("[REAPER]\n", encoding="latin-1")
    desktop.configure_ini(ini, ("X18/XR18", 2, 18, 18))
    text = ini.read_text(encoding="latin-1")
    assert "asio_input1=17" in text and "asio_output1=17" in text
    ini.write_text("[REAPER]\n", encoding="latin-1")
    desktop.configure_ini(ini, ("Volt", 0))                          # voies inconnues : 1-2 comme avant
    assert "asio_input1=1" in ini.read_text(encoding="latin-1")
