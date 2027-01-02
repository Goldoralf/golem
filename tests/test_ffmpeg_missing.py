# SPDX-License-Identifier: GPL-3.0-or-later
"""Sans ffmpeg (Windows et macOS : aucun installateur ne le pose, audit 2026-12-25), chaque site échoue PROPREMENT :
une raison lisible (« ffmpeg is not installed »), jamais « [WinError 2] », jamais une passe du monteur avortée, jamais
une prise marquée montée ou découpée sans son. Et golem.fm l'apprend par le battement (`caps.ffmpeg`)."""
import json
import os
import struct
import wave

import pytest

from bridge import config as C
from bridge import blockstatus, diag, kits, reamp, takecut, takes, uploader
from bridge.engine import ardour, take_finalize

NOPE = "/nonexistent/golem-test/ffmpeg"


def _wav(path, seconds=1, rate=8000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<h", 1000) * (rate * seconds))
    return str(path)


@pytest.fixture(autouse=True)
def forget_ffmpeg():
    """has_ffmpeg garde sa réponse 30 s : sans ceci, le « pas de ffmpeg » d'ici passait au fichier de tests suivant."""
    yield
    C._HAS_FFMPEG["at"] = -1e9


@pytest.fixture
def no_ffmpeg(monkeypatch):
    """Le résolveur rend un binaire qui n'existe pas, et has_ffmpeg dit non."""
    monkeypatch.setattr(C, "ffmpeg", lambda: NOPE)
    monkeypatch.setattr(C, "ffprobe", lambda: NOPE + "probe")
    monkeypatch.setattr(C, "has_ffmpeg", lambda fresh=False: False)


# ── le résolveur ──────────────────────────────────────────────────────────────────────────
def test_resolver_prefers_the_golem_folder_over_path(tmp_path, monkeypatch):
    import shutil
    exe = "ffmpeg.exe" if C.sys.platform == "win32" else "ffmpeg"
    monkeypatch.setenv("GOLEM_FFMPEG_DIR", str(tmp_path))
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/" + n)
    assert C.ffmpeg() == "/usr/bin/ffmpeg"                # rien dans le dossier golem : le PATH
    (tmp_path / exe).write_bytes(b"")
    assert C.ffmpeg() == os.path.join(str(tmp_path), exe)
    assert C.has_ffmpeg(fresh=True) is True


def test_resolver_falls_back_to_the_bare_name(monkeypatch, tmp_path):
    import shutil
    monkeypatch.setenv("GOLEM_FFMPEG_DIR", str(tmp_path))
    monkeypatch.setattr(C, "FFMPEG_LOCAL_DIR", str(tmp_path / "none"))
    monkeypatch.setattr(C, "_ffmpeg_fallback_dirs", lambda: [])
    monkeypatch.setattr(shutil, "which", lambda n: None)
    assert C.ffmpeg() == "ffmpeg" and C.ffprobe() == "ffprobe"
    assert C.has_ffmpeg(fresh=True) is False


# ── le monteur ────────────────────────────────────────────────────────────────────────────
def test_to_flac_says_ffmpeg_is_missing(tmp_path, no_ffmpeg):
    src = _wav(tmp_path / "Mix.wav")
    with pytest.raises(C.FfmpegMissing, match="ffmpeg is not installed"):
        uploader.to_flac(src, str(tmp_path / "out" / "Mix.flac"))
    assert not os.path.exists(tmp_path / "out" / "Mix.flac.part")


@pytest.fixture
def take(tmp_path, monkeypatch):
    monkeypatch.setattr(takes, "RECORDINGS", str(tmp_path))
    monkeypatch.setattr(uploader, "CACHE", str(tmp_path / ".upload"))
    monkeypatch.setattr(uploader, "can_run", lambda: (True, None))
    from bridge import golemfm
    monkeypatch.setattr(golemfm, "_cfg", lambda: ("http://x", "tok"))
    sent = []
    monkeypatch.setattr(golemfm, "_req", lambda *a, **k: sent.append(a) or (500, "should not be called"))
    d = tmp_path / "perf-20261225-120000"
    d.mkdir()
    _wav(d / "Mix.wav", 2)
    json.dump({"kind": "take", "mode": "tracks", "started_at": "2026-12-25T12:00:00",
               "band": {"id": "b_x", "name": "X"}, "files": ["Mix.wav"]}, open(d / "take.json", "w"))
    return d, sent


def test_upload_take_waits_without_ffmpeg_and_never_sends_a_silent_take(take, no_ffmpeg):
    d, sent = take
    rep = uploader.upload_take(d.name)
    assert rep["ok"] is False and rep["reason"] == C.FFMPEG_MISSING
    assert sent == []                                     # rien déclaré : pas une prise sans son chez golem.fm
    up = json.load(open(d / "take.json"))["upload"]
    assert up["state"] == "refused" and up["code"] == "no_ffmpeg" and up["retry"] is True   # passager


def test_one_take_raising_does_not_abort_the_pass(take, monkeypatch, tmp_path):
    d, _sent = take
    d2 = tmp_path / "perf-20261225-130000"
    d2.mkdir()
    _wav(d2 / "Mix.wav", 2)
    json.dump({"kind": "take", "band": {"id": "b_x"}, "files": ["Mix.wav"]}, open(d2 / "take.json", "w"))
    seen = []

    def boom(name, kinds=None):
        seen.append(name)
        if name == d.name:
            raise C.FfmpegMissing()
        return {"ok": True, "uid": takes.uid_of(name)}
    monkeypatch.setattr(uploader, "upload_take", boom)
    rep = uploader.tick()
    assert rep["ok"] is True and sorted(seen) == sorted([d.name, d2.name])
    failed = {r["uid"]: r for r in rep["failed"]}
    assert failed[takes.uid_of(d.name)]["reason"] == C.FFMPEG_MISSING
    assert [r["uid"] for r in rep["uploaded"]] == [takes.uid_of(d2.name)]
    assert json.load(open(d / "take.json"))["upload"]["code"] == "no_ffmpeg"


def test_set_state_goes_through_winfs(take, monkeypatch):
    d, _ = take
    calls = []
    real = uploader._replace
    monkeypatch.setattr(uploader, "_replace", lambda a, b: (calls.append(b), real(a, b)))
    uploader._set_state(d.name, {"state": "queued"})
    assert calls and calls[0].endswith("take.json")


# ── la coupe ──────────────────────────────────────────────────────────────────────────────
def test_is_silent_and_slice_raise_a_clear_reason(tmp_path, no_ffmpeg):
    src = _wav(tmp_path / "Mix.wav")
    with pytest.raises(C.FfmpegMissing):
        takecut.is_silent(src, 0, 1)
    with pytest.raises(C.FfmpegMissing):
        takecut._slice(src, str(tmp_path / "out.wav"), 0, 1)


def test_cut_without_ffmpeg_leaves_the_take_untouched(tmp_path, monkeypatch, no_ffmpeg):
    monkeypatch.setattr(takes, "RECORDINGS", str(tmp_path))
    monkeypatch.setattr(takecut, "song_of", lambda pid: None)
    d = tmp_path / "perf-20261225-200000"
    d.mkdir()
    _wav(d / "Mix.wav", 90)
    marks = [{"sec": s, "kind": "preset", "value": p, "name": p} for s, p in ((0, "a"), (30, "b"), (60, "a"))]
    json.dump({"kind": "take", "marks": marks, "files": ["Mix.wav"]}, open(d / "take.json", "w"))
    rep = takecut.cut(d.name)
    assert rep == {"ok": False, "reason": C.FFMPEG_MISSING}
    man = json.load(open(d / "take.json"))
    assert "cut" not in man and (man.get("upload") or {}).get("state") != "cut"   # pas « coupée » sans morceaux
    assert sorted(os.listdir(tmp_path)) == [d.name]       # aucun morceau à moitié fait


# ── reamp, le Golem Engine ────────────────────────────────────────────────────────────────
def test_reamp_wav_info_says_ffmpeg_is_missing(tmp_path, no_ffmpeg):
    flac = tmp_path / "x.flac"
    flac.write_bytes(b"fLaC")
    with pytest.raises(C.FfmpegMissing, match="ffmpeg is not installed"):
        reamp.wav_info(str(flac))


def test_backing_load_keeps_the_stem_as_it_is(tmp_path, no_ffmpeg):
    mp3 = tmp_path / "drums.mp3"
    mp3.write_bytes(b"ID3fake")
    out = ardour.backing_load({"files": {"drums": str(mp3)}}, cache_dir=str(tmp_path / "cache"))
    assert out["files"]["drums"] == str(mp3)


def test_take_finalize_names_the_missing_ffmpeg(tmp_path):
    a, b = _wav(tmp_path / "m%L.wav"), _wav(tmp_path / "m%R.wav")
    (tmp_path / "presets").mkdir()
    m = tmp_path / "presets" / ".engine-take.json"
    m.write_text(json.dumps({"root": str(tmp_path), "file": "recordings/perf-x", "mode": "tracks", "sample_rate": 8000,
                             "tracks": [{"name": "Mix", "segments": [{"pos": 0, "len": 8000, "files": [a, b]}]}]}))
    done, err = take_finalize.finalize(str(m), ffmpeg=NOPE)
    assert done == [] and err == "the take could not be assembled: ffmpeg is not installed"
    assert os.path.isfile(a) and os.path.isfile(b)        # les fichiers du moteur restent : rien de perdu


# ── le battement ──────────────────────────────────────────────────────────────────────────
def test_caps_say_ffmpeg_and_drop_the_jobs_that_need_it(monkeypatch):
    monkeypatch.setattr(blockstatus, "inventory", lambda: None)
    monkeypatch.setattr(blockstatus, "unavailable_types", lambda: [])
    monkeypatch.setattr(C, "has_ffmpeg", lambda fresh=False: False)
    caps = blockstatus.caps()
    assert caps["ffmpeg"] is False
    assert not set(blockstatus.FFMPEG_JOBS) & set(caps["jobs"])
    assert "patch-preview-di" in caps["jobs"] and "factory-reset" in caps["jobs"]
    assert "separation" not in caps
    monkeypatch.setattr(C, "has_ffmpeg", lambda fresh=False: True)
    caps = blockstatus.caps()
    assert caps["ffmpeg"] is True and caps["jobs"] == list(blockstatus.JOB_CAPS)


# ── les samples, le paquet diag ──────────────────────────────────────────────────────────
def test_sample_paths_use_forward_slashes(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "ROOT", str(tmp_path))
    sd = tmp_path / "assets" / "samples"
    monkeypatch.setattr(kits, "SAMPLES_DIR", str(sd))
    monkeypatch.setattr(kits, "KINDS_FILE", str(sd / ".kinds.json"))
    r = kits.save_sample("Kick One.wav", open(_wav(tmp_path / "k.wav"), "rb").read())
    assert r["ok"] and "\\" not in r["file"] and r["file"].startswith("assets/samples/")
    files = [s["file"] for s in kits.list_samples()]
    assert files == [r["file"]]
    assert kits.sample_kind(r["file"].replace("/", os.sep)) == "short"
    assert list(json.load(open(sd / ".kinds.json"))) == [r["file"]]


def test_diag_bundle_carries_the_lua_errors_log(tmp_path, monkeypatch):
    pres = tmp_path / "presets"
    pres.mkdir()
    (pres / ".lua-errors.log").write_text("golem_rig.lua:12: attempt to index nil\n", encoding="utf-8")
    monkeypatch.setattr(diag.C, "PRESETS_DIR", str(pres))
    monkeypatch.setattr(diag.sys, "platform", "darwin")
    monkeypatch.setattr(diag.C, "reaper_resource_dir", lambda: str(tmp_path / "none"))
    monkeypatch.setenv("HOME", str(tmp_path))
    logs, missing = diag.collect_logs(3600, sc=lambda ln: ln)
    assert "attempt to index nil" in logs["lua-errors.log"] and "lua-errors.log" not in missing
