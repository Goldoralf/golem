# SPDX-License-Identifier: GPL-3.0-or-later
"""Un clip MUET ou TRONQUÉ n'est pas une démo (le mainteneur, 2026-12-14) : il partait chez golem.fm comme réussi. Et le niveau
brut de chaque scène est dit (raw_lufs, raw_peak_db), puisque le clip, lui, est toujours ramené à -16 LUFS."""
import shutil
import subprocess

import pytest

from bridge import preview as PV
from tests.test_patch_listen import pv  # noqa: F401 — la fixture du rendu sans moteur


def _run(pv, monkeypatch, secs, peaks=None):  # noqa: F811
    monkeypatch.setattr(PV, "_want_seconds", lambda di, midi_len, tail: 16.3)
    it = iter(secs)
    monkeypatch.setattr(PV, "_clip_duration", lambda p: next(it))
    if peaks:
        pk = iter(peaks)
        monkeypatch.setattr(PV, "_peak_db", lambda wav: next(pk))
    monkeypatch.setattr(PV, "_raw_loudness", lambda wav, start=0.0, max_s=None: {"raw_lufs": -31.0, "raw_peak_db": -12.5})
    ready = []
    PV.generate("patch:jazz", 1, in_key="2", on_scene=lambda sc, rel: ready.append(sc))
    return PV.status(), ready


def test_un_rendu_tronque_est_refuse_l_autre_scene_reste(pv, monkeypatch):  # noqa: F811
    st, ready = _run(pv, monkeypatch, [7.3, 16.2])
    assert st["phase"] == "done" and ready == ["B"]
    assert "short render: 7.3 s of 16.3 s" in st["failed"]["A"] and "B" not in st["failed"]
    assert st["levels"] == {"B": {"raw_lufs": -31.0, "raw_peak_db": -12.5}}


def test_muet_deux_fois_est_une_erreur(pv, monkeypatch):  # noqa: F811
    st, ready = _run(pv, monkeypatch, [16.3] * 4, peaks=[-240.0] * 4)
    assert st["phase"] == "error" and ready == []
    assert "scene A: silent render" in st["error"] and "scene B: silent render" in st["error"]


def test_les_erreurs_d_un_rendu_ne_restent_pas_au_suivant(pv, monkeypatch):  # noqa: F811
    assert _run(pv, monkeypatch, [7.3, 16.2])[0]["failed"]
    assert _run(pv, monkeypatch, [16.2, 16.2])[0]["failed"] == {}


def test_seul_le_golem_engine_promet_une_duree(monkeypatch):
    from bridge import engine

    class E:
        id = "reaper"
    monkeypatch.setattr(engine, "get", lambda *a: E)
    assert PV._want_seconds("/x.wav", 11.3, 5.0) is None
    E.id = "ardour"
    assert PV._want_seconds("/x.wav", 11.3, 5.0) == pytest.approx(16.3)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
def test_le_niveau_brut_voit_l_ecart_que_le_clip_efface(tmp_path):
    def tone(name, vol):
        f = str(tmp_path / name)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=997:duration=4:sample_rate=48000", "-af",
                        f"volume={vol}dB", "-ac", "2", f], check=True)
        return PV._raw_loudness(f)
    loud, soft = tone("a.wav", 0), tone("b.wav", -20)
    assert loud["raw_lufs"] - soft["raw_lufs"] == pytest.approx(20, abs=0.3)
    assert loud["raw_peak_db"] - soft["raw_peak_db"] == pytest.approx(20, abs=0.3)
    mute = tone("c.wav", -120)
    assert mute["raw_lufs"] is None
