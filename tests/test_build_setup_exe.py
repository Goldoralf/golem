# SPDX-License-Identifier: GPL-3.0-or-later
"""golem-setup.exe (docs/installer.md §1 bis, 2026-12-01) : le fichier Windows à double-cliquer, NON signé Authenticode.
Ce qui se vérifie sans Windows : il embarque le bootstrap.ps1 DU REF demandé, octet pour octet ; il reste un lanceur
visible et sans élévation ; la release le joint avec sa signature ; et, quand le compilateur croisé est là, deux
constructions donnent les mêmes octets."""
import hashlib
import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_setup_exe", ROOT / "tools" / "build_setup_exe.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
SRC = ROOT / "installer" / "windows-setup"


def _bytes_of(header):
    body = header.split("{", 1)[1].rsplit("}", 1)[0]
    return bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", body))


def test_l_en_tete_porte_le_script_octet_pour_octet():
    script = "Write-Host 'é'\r\n$x = 1\n".encode("utf-8") * 7
    h = B.header("v1.2.3", script)
    assert _bytes_of(h) == script
    assert f'#define BOOTSTRAP_LEN {len(script)}u' in h
    assert hashlib.sha256(script).hexdigest() in h and '#define GOLEM_TAG L"v1.2.3"' in h


def test_le_script_embarque_est_celui_du_ref_pas_l_arbre_de_travail():
    want = subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:provision/bootstrap.ps1"], capture_output=True, check=True).stdout
    assert B.bootstrap_at("HEAD") == want


def test_version_et_ref():
    assert B.version_of("v0.7.6") == (0, 7, 6) and B.version_of("HEAD") == (0, 0, 0)
    assert B.TAG_RE.match("v0.7.6") and not B.TAG_RE.match("v0.7") and not B.TAG_RE.match("main")


def test_un_lanceur_visible_sans_elevation():
    c = (SRC / "setup.c").read_text(encoding="utf-8")
    assert "GetSystemDirectoryW" in c and "WindowsPowerShell\\\\v1.0\\\\powershell.exe" in c   # jamais celui du PATH
    assert "-File" in c and "Hidden" not in c and "URLDownload" not in c and "WinHttp" not in c
    assert 'L"GOLEM_REF"' in c                                                 # la release de CE fichier
    assert "not signed" in c                                                   # il le dit lui-même
    m = (SRC / "setup.manifest").read_text(encoding="utf-8")
    assert 'level="asInvoker"' in m and "requireAdministrator" not in m


def test_la_release_le_joint_avec_sa_signature():
    sh = (ROOT / "tools" / "release.sh").read_text(encoding="utf-8")
    assert '"$OUT/golem-setup.exe" "$OUT/golem-setup.exe.sig"' in sh
    # le compilateur se vérifie AVANT le tag (un tag publié ne se déplace jamais)
    assert sh.index("x86_64-w64-mingw32-gcc") < sh.index("tag -s")


@pytest.mark.skipif(not (shutil.which(B.CC) and shutil.which(B.WINDRES)), reason="no MinGW-w64 cross-compiler here")
def test_construction_reproductible(tmp_path):
    a = B.build("HEAD", tmp_path / "a").read_bytes()
    b = B.build("HEAD", tmp_path / "b").read_bytes()
    assert a == b and a[:2] == b"MZ"
    assert B.bootstrap_at("HEAD") in a                                         # le script est là, en clair
