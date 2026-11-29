# SPDX-License-Identifier: GPL-3.0-or-later
"""La mesure de latence au câble sous Windows (bridge/roundtrip_asio.py) : le processus de mesure sur un FAUX PortAudio
qui reboucle la sortie sur l'entrée avec un retard connu, la séance guidée sur le pilote ASIO, la mesure rangée hors du
registre des cartes, et l'affichage qui prend la mesure au câble au buffer ouvert. Tourne aussi sous Linux (CI)."""
import sys
import time

import numpy as np
import pytest

from bridge import latency_check as LC
from bridge import roundtrip as RT
from bridge import roundtrip_asio as RA


# ── un faux sounddevice : une carte ASIO dont la sortie revient sur l'entrée `LOOP_IN` après `delay` trames ──────────

class FakeSD:
    class CallbackStop(Exception):
        pass

    class PortAudioError(Exception):
        pass

    class _Status:
        input_overflow = output_underflow = False

    def __init__(self, delay, loop_in=2, loop_out=1, nin=2, nout=2, name="Universal Audio Volt"):
        self.delay, self.loop_in, self.loop_out = delay, loop_in, loop_out
        self.nin, self.nout, self.name = nin, nout, name
        self._libname = "nowhere-portaudio.dll"           # _buffer_info -> None : pas de sonde de tailles
        self.opened = []
        sd = self

        class Stream:
            def __init__(self, device, samplerate, blocksize, channels, dtype, latency, callback, **kw):
                self.block, self.cb, (self.ci, self.co) = blocksize, callback, channels
                self.latency = (blocksize / samplerate + 0.001, blocksize / samplerate + 0.001)
                self.active = False
                sd.opened.append((blocksize, channels))

            def __enter__(self):
                hist, t = [], 0                             # tout ce qui est sorti, à l'échantillon près
                while True:
                    ind = np.zeros((self.block, self.ci), np.float32)
                    if sd.loop_in <= self.ci:
                        for f in range(self.block):
                            src = t + f - sd.delay          # le retard du « câble » (≥ un buffer)
                            ind[f, sd.loop_in - 1] = hist[src] if 0 <= src < len(hist) else 0.0
                    outd = np.zeros((self.block, self.co), np.float32)
                    try:
                        self.cb(ind, outd, self.block, None, FakeSD._Status())
                    except FakeSD.CallbackStop:
                        break
                    finally:
                        col = outd[:, sd.loop_out - 1] if sd.loop_out <= self.co else np.zeros(self.block)
                        hist.extend(col.tolist())
                        t += self.block
                return self

            def __exit__(self, *a):
                return False

        self.Stream = Stream

    def query_devices(self):
        return [{"name": "Realtek", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 2},
                {"name": self.name, "hostapi": 1, "max_input_channels": self.nin, "max_output_channels": self.nout}]

    def query_hostapis(self, i):
        return {"name": ["MME", "ASIO"][i]}

    def sleep(self, ms):
        pass


@pytest.fixture
def fake_sd(monkeypatch):
    def install(**kw):
        sd = FakeSD(**kw)
        monkeypatch.setitem(sys.modules, "sounddevice", sd)
        return sd
    return install


def test_le_processus_de_mesure_retrouve_le_retard_du_cable(fake_sd):
    sd = fake_sd(delay=128 * 2 + 150)                     # deux buffers + « la carte »
    r = RA._work({"op": "measure", "dev": "Universal Audio Volt", "period": 128, "out": 1, "in": 2})
    # le callback écrit et lit au même compteur : l'écart mesuré = le retard du câble, à une trame près (corrélation)
    assert abs(r["frames"] - (128 * 2 + 150)) <= 1 and r["spread"] <= 2 and r["clicks"] >= 8
    assert r["declared_frames"] == 2 * round((128 / 48000 + 0.001) * 48000)
    assert sd.opened == [(128, (2, 1))]                   # l'entrée choisie et la sortie choisie, rien de plus
    w = RA.row(128, 2, r)
    assert w["size"] == "128x2" and w["clean"] and w["declared_ms"] == round(r["declared_frames"] / 48, 2)


def test_rien_ne_revient_sur_une_autre_entree(fake_sd):
    fake_sd(delay=300, loop_in=1)
    r = RA._work({"op": "measure", "dev": "Universal Audio Volt", "period": 128, "out": 1, "in": 2})
    assert "no return on input 2" in r["error"]


def test_le_son_de_test_dit_quelle_entree_revient(fake_sd):
    fake_sd(delay=300, loop_in=2)
    r = RA._work({"op": "levels", "dev": "Universal Audio Volt", "out": 1, "seconds": 1})
    assert r["inputs"][0] < -100 and -13 < r["inputs"][1] < -11      # le 1 kHz à −12 dBFS revient sur In 2


def test_un_pilote_absent_ou_trop_peu_de_canaux(fake_sd):
    fake_sd(delay=300)
    assert "not found" in RA._work({"op": "channels", "dev": "Focusrite USB ASIO"})["fatal"]
    assert RA._work({"op": "channels", "dev": "universal audio volt"}) == {"inputs": 2, "outputs": 2}
    assert RA._work({"op": "measure", "dev": "Universal Audio Volt", "period": 64, "out": 3, "in": 1})["error"] \
        == "the card has 2 outputs"


def test_une_taille_que_le_pilote_refuse_n_est_jamais_mesuree(fake_sd, monkeypatch):
    sd = fake_sd(delay=300)
    monkeypatch.setattr(RA, "_buffer_info", lambda sd, i: {"min": 512, "max": 512, "preferred": 512, "granularity": 0})
    r = RA._work({"op": "measure", "dev": "Universal Audio Volt", "period": 256, "out": 1, "in": 2})
    assert "does not open 256" in r["error"] and r["driver_buffer"] == 512 and sd.opened == []


def test_asio_tourne_en_double_tampon():
    assert RA.parse_sizes(None) == [(64, 2), (128, 2), (256, 2), (512, 2)]
    with pytest.raises(ValueError, match="two buffers"):
        RA.parse_sizes("128x3")
    with pytest.raises(ValueError, match="two buffers"):
        RA.measure("Volt", 128, 3, 1, 2)


def test_le_pilote_tenu_refuse_la_mesure(monkeypatch):
    monkeypatch.setattr(RA, "held", lambda: ["REAPER"])
    with pytest.raises(RT.Busy, match="REAPER"):
        RA.measure("Universal Audio Volt", 128, 2, 1, 2)


def test_la_mesure_est_rangee_hors_du_registre_des_cartes(monkeypatch, tmp_path):
    # 2026-11-29 : rangée dans config/cards/<pilote>.json, elle devenait une CARTE du registre — les modes montraient
    # la Volt deux fois (« Universal Audio Volt » et « asio:Universal Audio Volt »)
    from bridge import cards, desktop_audio, monitors
    monkeypatch.setattr(cards, "CARDS_DIR", str(tmp_path))
    p = RA.save("Universal Audio Volt", {"128x2": 432}, inputs=2, outputs=2)
    assert p.endswith("Universal_Audio_Volt.json") and "asio" in p and cards.registry() == []
    RA.save("Universal Audio Volt", {"256x2": 657})                          # fusionné avec la mesure d'avant
    assert RA.profile("Universal Audio Volt")["frames"] == {"128x2": 432, "256x2": 657}
    RA.save("Universal Audio Volt", {"64x2": 300}, rate=44100)               # un autre taux remplace
    assert RA.profile("Universal Audio Volt") == {"rate": 44100, "frames": {"64x2": 300},
                                                  "at": RA.profile("Universal Audio Volt")["at"]}
    RA.save("Universal Audio Volt", {"128x2": 432})
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(desktop_audio, "settings", lambda: {"driver": "Universal Audio Volt"})
    assert monitors._asio_measured(48000, 128, None) == 9.0
    assert monitors._asio_measured(48000, 256, None) is None                 # pas mesuré à ce buffer
    assert monitors._asio_measured(44100, 128, None) is None                 # pas à ce taux
    assert monitors._asio_measured(48000, 128, {"reported_ms": 30}) is None  # le pilote impose son buffer


def test_l_affichage_reaper_prend_la_mesure_au_cable(monkeypatch):
    from bridge import cards, desktop_audio, monitors
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(cards, "engine_card", lambda: None)
    actual = {"SRATE": "48000", "BSIZE": "128", "INPUT_LATENCY_SAMPLES": "180", "OUTPUT_LATENCY_SAMPLES": "200"}
    monkeypatch.setattr(desktop_audio, "_public_actual", lambda: actual)
    monkeypatch.setattr(desktop_audio, "driver_override", lambda a=None: None)
    monkeypatch.setattr(desktop_audio, "settings", lambda: {"driver": "Universal Audio Volt"})
    monkeypatch.setattr(RA, "profile", lambda d: {"rate": 48000, "frames": {"128x2": 432}})
    assert monitors._read_latency_ms() == 9.0 and monitors._WIN_LAT["measured"] is True
    monkeypatch.setattr(RA, "profile", lambda d: None)
    assert monitors._read_latency_ms() == round(1000 * 380 / 48000, 1) and monitors._WIN_LAT["measured"] is False


# ── la séance guidée sous Windows ─────────────────────────────────────────────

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
def win_lab(monkeypatch):
    from bridge import cards, desktop_audio, engine
    from bridge.state import state
    eng = Eng()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(engine, "get", lambda: eng)
    monkeypatch.setattr(desktop_audio, "settings",
                        lambda: {"driver": "Universal Audio Volt", "input_last": 1, "output_last": 1})
    monkeypatch.setattr(cards, "known", lambda cid: None)
    monkeypatch.setattr(state, "perf", {})
    monkeypatch.setattr(RA, "held", lambda: [])
    monkeypatch.setattr(RA, "channels", lambda dev: {"inputs": 2, "outputs": 2})
    seen = {"devs": [], "saved": None}

    def measure(dev, p, n, o, i):
        seen["devs"].append(dev)
        return {"frames": p * n + 200, "spread": 0, "clicks": 10, "peak_db": -16, "declared_frames": p * n + 100}
    monkeypatch.setattr(RA, "measure", measure)
    monkeypatch.setattr(RA, "levels", lambda dev, out: {"inputs": [-80.0, -15.0]})
    monkeypatch.setattr(RA, "save", lambda card, frames, rate=48000, inputs=None, outputs=None:
                        seen.update(saved=(card, dict(frames), inputs, outputs)) or "x.json")
    LC._S.clear()
    LC._S["phase"] = "idle"
    yield eng, seen
    if LC.active():
        LC.finish()
        wait(lambda: not LC.active())


def test_une_seance_windows_mesure_le_pilote_asio_et_relance(win_lab):
    eng, seen = win_lab
    s = LC.start()
    assert s["available"] and s["backend"] == "asio" and s["card"] == "Universal Audio Volt"
    assert wait(lambda: LC._S["phase"] == "ready") and eng.calls == ["stop"]
    assert LC.level(1)["levels"] == [-80.0, -15.0]
    LC.measure(1, 2)                                         # les buffers ASIO par défaut
    assert wait(lambda: LC._S["phase"] == "done")
    assert [r["size"] for r in LC._S["results"]] == ["64x2", "128x2", "256x2", "512x2"]
    assert set(seen["devs"]) == {"Universal Audio Volt"}     # le nom du pilote, pas « hw:… »
    assert seen["saved"] == ("Universal Audio Volt", {"64x2": 328, "128x2": 456, "256x2": 712, "512x2": 1224}, 2, 2)
    LC.finish()
    assert wait(lambda: not LC.active()) and eng.calls[-1] == ("restart", "latency-check")


def test_windows_sans_pilote_asio_refuse(win_lab, monkeypatch):
    from bridge import desktop_audio
    monkeypatch.setattr(desktop_audio, "settings", lambda: {"driver": ""})
    with pytest.raises(ValueError, match="ASIO driver"):
        LC.start()
    assert not LC.active()
