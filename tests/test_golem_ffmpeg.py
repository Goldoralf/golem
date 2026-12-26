# SPDX-License-Identifier: GPL-3.0-or-later
"""ffmpeg posé par l'installation sous Windows et macOS (provision/golem_ffmpeg.py, audit 2026-12-25)."""
import hashlib
import io
import json
import os
import tarfile
import zipfile
from pathlib import Path

import pytest

from provision import golem_ffmpeg as G

REPO = Path(__file__).resolve().parent.parent


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    return buf.getvalue()


def _tgz(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n, data in files.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def test_chaque_systeme_et_processeur_a_son_epingle_dans_golem_binaries():
    for plat, archs in (("win32", ("x86_64",)), ("darwin", ("arm64", "x86_64"))):
        for machine in archs:
            p = G.pin(plat, machine)
            assert p["url"].startswith(f"https://github.com/Goldoralf/golem-binaries/releases/download/ffmpeg-{G.VERSION}/")
            assert len(p["sha256"]) == 64
    # un Mac Apple ne prend pas le binaire Intel
    assert "arm64" in G.pin("darwin", "arm64")["url"] and "x86_64" in G.pin("darwin", "x86_64")["url"]
    for f in ("windows", "macos"):
        assert json.loads((REPO / "provision" / f / "pins.json").read_text(encoding="utf-8"))["ffmpeg"]["version"] == G.VERSION


def test_linux_n_est_pas_concerne():
    assert G.needed(platform="linux") is False
    with pytest.raises(RuntimeError):
        G.pin("linux")


def test_windows_pose_bin_a_plat_avec_les_dll(tmp_path, monkeypatch):
    data = _zip({"bin/ffmpeg.exe": b"a", "bin/ffprobe.exe": b"b", "bin/avcodec-63.dll": b"c", "LICENSE.txt": b"l"})
    sha = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(G, "pin", lambda *a, **k: {"url": "https://x/ffmpeg-windows.zip", "sha256": sha})
    G.install(fetch=lambda u: data, log=lambda *_: None, root=tmp_path, platform="win32")
    b = tmp_path / "native" / "ffmpeg" / "bin"
    assert sorted(p.name for p in b.iterdir()) == ["avcodec-63.dll", "ffmpeg.exe", "ffprobe.exe"]
    assert G.found(tmp_path, "win32") and not G.needed(tmp_path, "win32")
    assert not (tmp_path / "native" / "ffmpeg" / "bin.part").exists()


def test_macos_rend_les_binaires_executables(tmp_path):
    G.place(_tgz({"bin/ffmpeg": b"x", "bin/ffprobe": b"y", "COPYING.GPLv3": b"g"}), "f.tar.gz", tmp_path,
            log=lambda *_: None)
    b = tmp_path / "native" / "ffmpeg" / "bin"
    assert (b / "ffmpeg").is_file() and (b / "ffprobe").is_file()
    if os.name == "posix":                                          # NTFS n'a pas de bit d'exécution
        assert (b / "ffmpeg").stat().st_mode & 0o111 and (b / "ffprobe").stat().st_mode & 0o111
    assert G.installed_version(tmp_path) == G.VERSION


def test_une_autre_version_posee_est_reposee(tmp_path):
    G.place(_tgz({"bin/ffmpeg": b"x", "bin/ffprobe": b"y"}), "f.tar.gz", tmp_path, log=lambda *_: None)
    (tmp_path / "native" / "ffmpeg" / "VERSION").write_text("8.0\n", encoding="utf-8")
    assert G.needed(tmp_path, "darwin")


def test_une_archive_changee_en_amont_n_est_pas_posee(tmp_path):
    with pytest.raises(RuntimeError, match="changed upstream"):
        G.install(fetch=lambda u: b"autre chose", log=lambda *_: None, root=tmp_path, platform="win32")
    assert not G.found(tmp_path, "win32")


def test_une_archive_sans_ffprobe_ou_avec_un_chemin_qui_sort_est_refusee(tmp_path):
    with pytest.raises(RuntimeError, match="ffprobe"):
        G.place(_zip({"bin/ffmpeg.exe": b"a"}), "f.zip", tmp_path, log=lambda *_: None)
    with pytest.raises(RuntimeError, match="unsafe"):
        G.place(_zip({"../bin/ffmpeg.exe": b"a", "bin/ffprobe.exe": b"b"}), "f.zip", tmp_path, log=lambda *_: None)


def test_le_dossier_pose_est_celui_que_le_bridge_cherche_en_premier():
    from bridge import config as C
    assert Path(C.FFMPEG_LOCAL_DIR) == G.home(C.ROOT) / "bin"
    assert C._ffmpeg_dirs()[-1] == C.FFMPEG_LOCAL_DIR


def test_setup_et_la_relance_apres_mise_a_jour_le_posent():
    src = (REPO / "provision" / "desktop.py").read_text(encoding="utf-8")
    assert "golem_ffmpeg.install()" in src and "_pending_ffmpeg()" in src
    assert "native/ffmpeg/" in (REPO / ".gitignore").read_text(encoding="utf-8")
