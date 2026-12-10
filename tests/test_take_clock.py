# SPDX-License-Identifier: GPL-3.0-or-later
"""L'heure d'une prise (bridge/take_clock.py, docs/recording-timecode.md)."""
import struct
import time
import wave

from bridge import take_clock as tc


def _wav(path, seconds=0.5, rate=48000, ch=2):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch); w.setsampwidth(3); w.setframerate(rate)
        w.writeframes(b"\x01\x02\x03" * ch * int(rate * seconds))


def _epoch(h, m, s, ms):
    return int(time.mktime((2026, 12, 7, h, m, s, 0, 0, -1)) * 1000) + ms


def test_un_wav_sans_bext_en_recoit_un_et_l_audio_ne_bouge_pas(tmp_path):
    p = tmp_path / "Mix.wav"
    _wav(p)
    with wave.open(str(p)) as w:
        avant = w.readframes(w.getnframes())
    assert tc.read_bext(p) is None
    ep = _epoch(21, 4, 7, 250)
    assert tc.stamp_bwf(str(p), ep, 48000)
    b = tc.read_bext(p)
    assert b["date"] == "2026-12-07" and b["time"] == "21:04:07"
    # la milliseconde est dans TimeReference : (21 h 04 min 07,250 s) × 48 000
    assert b["time_reference"] == round((21 * 3600 + 4 * 60 + 7.25) * 48000)
    with wave.open(str(p)) as w:                      # toujours un WAV lisible, même audio
        assert w.readframes(w.getnframes()) == avant
    assert abs(tc.wav_duration(str(p)) - 0.5) < 1e-6
    assert not list(tmp_path.glob("*.part"))


def test_un_bext_existant_est_reecrit_sur_place(tmp_path):
    p = tmp_path / "a.wav"
    _wav(p)
    tc.stamp_bwf(str(p), _epoch(10, 0, 0, 0), 48000)
    taille = p.stat().st_size
    assert tc.stamp_bwf(str(p), _epoch(11, 0, 0, 500), 48000)
    assert p.stat().st_size == taille                  # pas de second bext
    assert tc.read_bext(p)["time_reference"] == round((11 * 3600 + 0.5) * 48000)


def test_ce_qui_n_est_pas_un_wav_n_est_jamais_touche(tmp_path):
    p = tmp_path / "x.mid"
    p.write_bytes(b"MThd" + struct.pack(">I", 6) + b"\0" * 6)
    assert not tc.stamp_bwf(str(p), _epoch(10, 0, 0, 0))
    assert p.read_bytes()[:4] == b"MThd"


def test_l_heure_du_moteur_l_emporte_si_elle_est_plausible():
    at = "2026-12-07T21:04:07"
    approx = _epoch(21, 4, 7, 0)
    assert tc.start_epoch_ms({"started_epoch_ms": approx + 812}, at) == (approx + 812, "engine")
    assert tc.start_epoch_ms({"started_epoch_ms": approx + 60000}, at) == (approx, "seconds")   # absurde
    assert tc.start_epoch_ms({}, at) == (approx, "seconds")
    assert tc.start_epoch_ms({}, "") == (None, None)


def test_la_setlist_minutee():
    s1 = {"slug": "a", "title": "Song A", "line": "L1"}
    s2 = {"slug": "b", "title": "Song B", "line": "L2"}
    marks = [{"kind": "preset", "sec": 0, "song": s1}, {"kind": "scene", "sec": 30},
             {"kind": "preset", "sec": 95.5, "song": s1},          # même morceau rappelé : un seul morceau
             {"kind": "song", "sec": 200.25, "song": s2}]
    assert tc.songs_from_marks(marks, 321.04) == [
        {"title": "Song A", "slug": "a", "line": "L1", "start_s": 0.0, "end_s": 200.25},
        {"title": "Song B", "slug": "b", "line": "L2", "start_s": 200.25, "end_s": 321.0}]
    assert tc.songs_from_marks([{"kind": "scene", "sec": 3}], 10) == []


def test_clock_sync_dit_toujours_quelque_chose():
    r = tc.clock_sync()
    assert r["synced"] in (True, False, None)


def test_une_sortie_hors_utf8_ne_casse_pas_la_lecture(monkeypatch):
    """w32tm sur un Windows français écrit en cp850 ; le bridge lit en UTF-8 : la lecture remplace, ne casse pas."""
    import sys
    from bridge import take_clock as tc
    out = tc._run([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'Source\\xff: time.windows.com\\x82\\n')"])
    assert out is not None and "time.windows.com" in out
    monkeypatch.setattr(tc.sys, "platform", "win32")
    monkeypatch.setattr(tc, "_run", lambda cmd, timeout=4: "Couche�: 5\nSource�: time.windows.com,0x9\n")
    assert tc.clock_sync() == {"synced": True, "via": "w32tm"}
    monkeypatch.setattr(tc, "_run", lambda cmd, timeout=4: "Source�: Local CMOS Clock\n")
    assert tc.clock_sync() == {"synced": False, "via": "w32tm"}
