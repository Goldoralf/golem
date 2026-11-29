# SPDX-License-Identifier: GPL-3.0-or-later
"""La mesure de latence au câble sous macOS (bridge/roundtrip_coreaudio.py, codée à l'aveugle le 2026-11-29) : le
processus de mesure sur un FAUX PortAudio « Core Audio » qui reboucle la sortie sur l'entrée avec un retard connu, le
silence numérique que macOS rend sans l'autorisation du micro, la séance guidée sur le périphérique Core Audio de golem,
et l'affichage qui prend la mesure au câble au buffer ouvert. Tourne partout (CI Linux)."""
import sys
import time

import numpy as np
import pytest

from bridge import latency_check as LC
from bridge import roundtrip as RT
from bridge import roundtrip_coreaudio as RC
from tests.test_latency_asio import FakeSD


class FakeCoreAudio(FakeSD):
    """La carte de test_latency_asio, rangée sous l'API hôte « Core Audio », avec les réglages Core Audio."""

    def __init__(self, *a, silent=False, **kw):
        super().__init__(*a, **kw)
        self.settings = []
        sd, inner = self, self.Stream

        class Stream(inner):
            def __init__(self, *a, extra_settings=None, **kw):
                sd.settings.append(extra_settings)
                super().__init__(*a, **kw)

            def __enter__(self):
                if silent:                                  # macOS sans l'autorisation du micro : des zéros exacts
                    sd.delay = 10 ** 9
                return super().__enter__()
        self.Stream = Stream

    class CoreAudioSettings:
        def __init__(self, **kw):
            self.kw = kw

    def query_hostapis(self, i):
        return {"name": ["Core Audio", "Core Audio"][i]}

    def query_devices(self):
        return [{"name": "MacBook Pro Microphone", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0},
                {"name": self.name, "hostapi": 1, "max_input_channels": self.nin, "max_output_channels": self.nout}]


@pytest.fixture
def fake_ca(monkeypatch):
    def install(**kw):
        sd = FakeCoreAudio(**kw)
        monkeypatch.setitem(sys.modules, "sounddevice", sd)
        return sd
    return install


def test_le_processus_de_mesure_retrouve_le_retard_du_cable(fake_ca):
    sd = fake_ca(delay=128 * 2 + 150, name="Volt 276")
    r = RC._work({"op": "measure", "dev": "Volt 276", "period": 128, "out": 1, "in": 2})
    assert abs(r["frames"] - (128 * 2 + 150)) <= 1 and r["spread"] <= 2 and r["clicks"] >= 8
    assert sd.opened == [(128, (2, 1))]
    # PortAudio règle le périphérique (48 kHz, la taille demandée) et refuse un convertisseur de taux caché
    assert sd.settings[0].kw == {"change_device_parameters": True, "fail_if_conversion_required": True}
    w = RC.row(128, 2, r)
    assert w["size"] == "128x2" and w["clean"] and w["declared_ms"] == round(r["declared_frames"] / 48, 2)


def test_le_son_de_test_dit_quelle_entree_revient(fake_ca):
    fake_ca(delay=300, loop_in=2, name="Volt 276")
    r = RC._work({"op": "levels", "dev": "Volt 276", "out": 1, "seconds": 1})
    assert r["inputs"][0] < -100 and -13 < r["inputs"][1] < -11 and "error" not in r


def test_le_silence_numerique_dit_l_autorisation_du_micro(fake_ca):
    fake_ca(delay=300, name="Volt 276", silent=True)
    r = RC._work({"op": "levels", "dev": "Volt 276", "out": 1, "seconds": 1})
    assert r["inputs"] == [None, None] and "Privacy & Security ▸ Microphone" in r["error"]


def test_un_peripherique_sans_sortie_ou_absent(fake_ca):
    fake_ca(delay=300, name="Volt 276")
    assert "not found" in RC._work({"op": "channels", "dev": "Scarlett 2i2 USB"})["fatal"]
    assert "has no outputs" in RC._work({"op": "levels", "dev": "MacBook Pro Microphone", "out": 1})["fatal"]
    assert RC._work({"op": "channels", "dev": "volt 276"}) == {"inputs": 2, "outputs": 2}


def test_core_audio_tourne_a_un_tampon_par_sens():
    assert RC.parse_sizes(None) == [(64, 2), (128, 2), (256, 2), (512, 2)]
    with pytest.raises(ValueError, match="one buffer each way"):
        RC.parse_sizes("128x3")
    with pytest.raises(ValueError, match="one buffer each way"):
        RC.measure("Volt 276", 128, 3, 1, 2)


def test_reaper_lance_refuse_la_mesure(monkeypatch):
    monkeypatch.setattr(RC, "held", lambda: ["REAPER"])
    with pytest.raises(RT.Busy, match="REAPER"):
        RC.measure("Volt 276", 128, 2, 1, 2)


def test_la_mesure_est_rangee_hors_du_registre_et_relue_au_buffer_ouvert(monkeypatch, tmp_path):
    from bridge import cards, desktop_audio, monitors
    monkeypatch.setattr(cards, "CARDS_DIR", str(tmp_path))
    p = RC.save("Volt 276", {"128x2": 432}, inputs=2, outputs=2)
    assert "coreaudio" in p and p.endswith("Volt_276.json") and cards.registry() == []
    RC.save("Volt 276", {"256x2": 657})
    assert RC.profile("Volt 276")["frames"] == {"128x2": 432, "256x2": 657}
    for module in (monitors, cards, desktop_audio):
        monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(cards, "mac_opened_input", lambda: "Volt 276")
    monkeypatch.setattr(monitors, "_WIN_LAT", {"measured": False, "split": None})
    assert monitors._asio_measured(48000, 128, None) == 9.0
    assert monitors._WIN_LAT["split"] == {"buffers_ms": 5.3, "card_ms": 3.7}
    assert monitors._asio_measured(48000, 64, None) is None                  # pas mesuré à ce buffer
    monkeypatch.setattr(cards, "mac_opened_input", lambda: None)             # débranchée : REAPER tient le micro du Mac
    assert monitors._asio_measured(48000, 128, None) is None


def test_l_affichage_reaper_prend_la_mesure_au_cable(monkeypatch):
    from bridge import cards, desktop_audio, monitors
    for module in (monitors, cards, desktop_audio):
        monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(cards, "engine_card", lambda: None)
    actual = {"MODE": "CoreAudio", "SRATE": "48000", "BSIZE": "128",
              "INPUT_LATENCY_SAMPLES": "180", "OUTPUT_LATENCY_SAMPLES": "200"}
    monkeypatch.setattr(desktop_audio, "_public_actual", lambda: actual)
    monkeypatch.setattr(cards, "mac_opened_input", lambda: "Volt 276")
    monkeypatch.setattr(RC, "profile", lambda d: {"rate": 48000, "frames": {"128x2": 432}} if d == "Volt 276" else None)
    assert monitors._read_latency_ms() == 9.0 and monitors._WIN_LAT["measured"] is True
    monkeypatch.setattr(RC, "profile", lambda d: None)
    assert monitors._read_latency_ms() == round(1000 * 380 / 48000, 1) and monitors._WIN_LAT["measured"] is False


# ── la séance guidée sous macOS ───────────────────────────────────────────────

class Eng:
    id = "reaper"

    def __init__(self):
        self.calls = []

    def stop(self):
        self.calls.append("stop")
        return True

    def restart(self, why="requested"):
        self.calls.append(("restart", why))
        return {"ok": True}


def wait(cond, t=5.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def mac_lab(monkeypatch):
    from bridge import cards, desktop_audio, engine
    from bridge.state import state
    eng = Eng()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(engine, "get", lambda: eng)
    st = {"input_device": "Volt 276", "output_device": "Volt 276"}
    monkeypatch.setattr(desktop_audio, "settings", lambda: dict(st))
    monkeypatch.setattr(desktop_audio, "_public_actual", lambda: {"INPUT_COUNT": 2, "OUTPUT_COUNT": 4})
    monkeypatch.setattr(cards, "known", lambda cid: None)
    monkeypatch.setattr(state, "perf", {})
    monkeypatch.setattr(RC, "held", lambda: [])
    monkeypatch.setattr(RC, "channels", lambda dev: {"inputs": 2, "outputs": 2})
    seen = {"devs": [], "saved": None}

    def measure(dev, p, n, o, i):
        seen["devs"].append(dev)
        return {"frames": p * n + 200, "spread": 0, "clicks": 10, "peak_db": -16, "declared_frames": p * n + 100}
    monkeypatch.setattr(RC, "measure", measure)
    monkeypatch.setattr(RC, "levels", lambda dev, out: {"inputs": [-80.0, -15.0]})
    monkeypatch.setattr(RC, "save", lambda card, frames, rate=48000, inputs=None, outputs=None:
                        seen.update(saved=(card, dict(frames), inputs, outputs)) or "x.json")
    LC._S.clear()
    LC._S["phase"] = "idle"
    yield eng, seen, st
    if LC.active():
        LC.finish()
        wait(lambda: not LC.active())


def test_une_seance_mac_mesure_le_peripherique_et_relance(mac_lab):
    eng, seen, _ = mac_lab
    s = LC.start()
    assert s["available"] and s["backend"] == "coreaudio" and s["card"] == "Volt 276" and s["outputs"] == 4
    assert wait(lambda: LC._S["phase"] == "ready") and eng.calls == ["stop"]
    assert LC._S["outputs"] == 2                              # ce que le périphérique dit, REAPER fermé
    assert LC.level(1)["levels"] == [-80.0, -15.0]
    LC.measure(1, 2)
    assert wait(lambda: LC._S["phase"] == "done")
    assert [r["size"] for r in LC._S["results"]] == ["64x2", "128x2", "256x2", "512x2"]
    assert set(seen["devs"]) == {"Volt 276"}                  # le nom du périphérique, pas « hw:… »
    assert seen["saved"] == ("Volt 276", {"64x2": 328, "128x2": 456, "256x2": 712, "512x2": 1224}, 2, 2)
    LC.finish()
    assert wait(lambda: not LC.active()) and eng.calls[-1] == ("restart", "latency-check")


def test_les_peripheriques_du_systeme_ou_deux_cartes_refusent(mac_lab):
    from bridge import desktop_audio
    _, _, st = mac_lab
    st.update(input_device=desktop_audio.DEFAULT_DEVICE, output_device=desktop_audio.DEFAULT_DEVICE)
    with pytest.raises(ValueError, match="Configure CoreAudio"):
        LC.start()
    st.update(input_device="Volt 276", output_device="MacBook Pro Speakers")
    assert "output too" in LC.status()["why_not"]
    with pytest.raises(ValueError, match="output too"):
        LC.start()
    assert not LC.active()


def test_le_bouton_de_mesure_existe_en_core_audio():
    src = open("app/page-soundcard.js", encoding="utf-8").read()
    assert "sc.card.backend === 'CoreAudio'" in src
    js = open("app/latency-check.js", encoding="utf-8").read()
    assert "st.backend === 'coreaudio'" in js


def test_le_verrou_installe_sounddevice_sur_mac():
    lock = open("bridge/requirements.lock", encoding="utf-8").read()
    for pkg in ("sounddevice==0.5.6", "cffi==2.1.1"):
        line = next(ln for ln in lock.splitlines() if ln.startswith(pkg))
        assert "darwin" in line and "win32" in line
    assert np is not None
