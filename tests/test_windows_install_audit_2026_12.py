# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit d'installation Windows/macOS (2026-12-25) : Python 3.12 64 bits seul, sorties PowerShell en UTF-8, REAPER
installé seulement s'il est choisi, arrêt d'un golem qui tourne, golem.cmd en 65001, citations des chemins, bits
d'exécution d'une mise à jour par archive, Info.plist et garde de fenêtre macOS. Lit le code ou appelle les fonctions
pures : rien ne s'installe."""
import importlib
import io
import os
import plistlib
import re
import stat
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "installer"))
W = importlib.import_module("platform_windows")
E = importlib.import_module("elevate_win")


def _src(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ── 1. Python ──────────────────────────────────────────────────────────────────────────
def test_le_controle_python_bloque_hors_de_3_12_64_bits():
    assert W.python_check((3, 12, 10), 64)["ok"]
    for version, bits in (((3, 11, 9), 64), ((3, 13, 1), 64), ((3, 12, 10), 32)):
        c = W.python_check(version, bits)
        assert not c["ok"] and c["blocking"] and "64-bit Python 3.12" in c["detail"]


def test_le_bootstrap_ne_garde_qu_un_python_3_12_64_bits():
    s = _src("provision/bootstrap.ps1")
    assert "sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8" in s
    assert "sys.version_info >= (3, 10)" not in s
    assert "(Test-Path $c) -and (Test-Python $c)" in s


# ── 2. PowerShell en UTF-8 ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("rel", ["provision/desktop.py", "installer/platform_windows.py", "bridge/cards.py",
                                 "bridge/desktop_network.py"])
def test_chaque_sortie_powershell_lue_est_en_utf8(rel):
    s = _src(rel)
    for m in re.finditer(r'subprocess\.run\(\s*\[\s*"powershell(?:\.exe)?"', s):
        call = s[m.start():s.find("creationflags", m.start())]
        if "-File" in call or "capture_output" not in call:
            continue
        assert 'encoding="utf-8"' in call and 'errors="replace"' in call, (rel, call[:120])
        assert "OutputEncoding=[Text.Encoding]::UTF8" in call or '"-Command", cmd]' in call, (rel, call[:120])
    if rel == "bridge/desktop_network.py":
        assert 'cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; ' in s


def test_le_main_dit_une_sortie_illisible(monkeypatch, capsys):
    from provision import desktop as D
    monkeypatch.setattr(sys, "argv", ["desktop", "shortcuts"])
    monkeypatch.setattr(D.sys, "platform", "win32")

    def boom():
        raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid")
    monkeypatch.setattr(D, "install_shortcuts", boom)
    told = []
    monkeypatch.setattr(D, "_tell", lambda msg, error=False: told.append((msg, error)))
    with pytest.raises(SystemExit):
        D.main()
    assert told and told[-1][1] and "could not read a system command's output" in told[-1][0]


# ── 3, 5. étape système : REAPER seulement s'il est choisi ; golem arrêté d'abord ─────────
class _Ctx:
    def __init__(self, S):
        self.S = S
        self.lines = []

    def log(self, line, step=None):
        self.lines.append(line)


def _system(monkeypatch, engine, found=False, reaper_dir=""):
    got = {}
    monkeypatch.setattr(W, "reaper_detect", lambda src: {"found": found, "path": r"C:\R\reaper.exe" if found else None})
    monkeypatch.setattr(W, "run_elevated", lambda ctx, step, sw: got.setdefault("sw", sw) and 0)
    monkeypatch.setattr(W, "stop_running", lambda ctx, step: got.setdefault("stopped", []).append(step))
    monkeypatch.setattr(W, "reaper_locate", lambda src, d: got.setdefault("located", d))
    W.run_step("system", _Ctx({"src": "/s", "dir": "/d", "dry": False, "engine": engine, "reaper_dir": reaper_dir}))
    return got


def test_reaper_n_est_installe_que_s_il_est_le_moteur(monkeypatch):
    assert "-Reaper" not in _system(monkeypatch, "ardour")["sw"]
    got = _system(monkeypatch, "reaper", reaper_dir='"D:\\Mon REAPER\\"')
    sw = got["sw"]
    assert "-Reaper" in sw and sw[sw.index("-ReaperDir") + 1] == "D:\\Mon REAPER"
    assert got["stopped"] == ["system"]


def test_le_bridge_arrete_golem_avant_le_setup(monkeypatch):
    seen = []
    monkeypatch.setattr(W, "stop_running", lambda ctx, step: seen.append(step))
    monkeypatch.setattr(W, "step_bridge", lambda ctx, target: 0)
    assert W.run_step("bridge", _Ctx({"src": "/s", "dir": "/d", "dry": False})) == 0
    assert seen == ["bridge"]


def test_stop_running_lance_provision_desktop_stop(monkeypatch, tmp_path):
    (tmp_path / "provision").mkdir()
    (tmp_path / "provision" / "desktop.py").write_text("")
    calls = []
    monkeypatch.setattr(W, "golem_answers", lambda port=8770: True)
    monkeypatch.setattr(W.subprocess, "run", lambda argv, **kw: calls.append((argv, kw.get("cwd"))))
    W.stop_running(_Ctx({"dir": str(tmp_path), "dry": False}), "system")
    assert calls and calls[0][0][-3:] == ["-m", "provision.desktop", "stop"] and calls[0][1] == str(tmp_path)
    calls.clear()
    monkeypatch.setattr(W, "golem_answers", lambda port=8770: False)
    monkeypatch.setattr(W, "_reaper_running", lambda: False)
    W.stop_running(_Ctx({"dir": str(tmp_path), "dry": False}), "system")
    assert calls == []


def test_les_textes_disent_les_ports_ouverts():
    assert "8770" in W.DONE_NOTE and "5353" in W.DONE_NOTE and "OPEN" in W.DONE_NOTE
    js = _src("installer/ui/installer.js")
    assert "st.engine === 'reaper'" in js and "UDP 5353" in js


# ── 4. A2 ──────────────────────────────────────────────────────────────────────────────
def test_l_avertissement_a2_suit_le_temoin_du_nam_golem(monkeypatch, tmp_path):
    monkeypatch.setenv("CommonProgramFiles", str(tmp_path))
    warns = lambda: [n for n in W.ui()["next"] if n[1] == "A2 amp captures"]
    assert warns()
    mark = tmp_path / "VST3" / "NeuralAmpModeler.vst3"
    mark.mkdir(parents=True)
    (mark / "golem-nam-version.txt").write_text("0.8.2\n")
    assert not warns()


# ── 6, 7. bootstrap ────────────────────────────────────────────────────────────────────
def test_le_bootstrap_ne_ferme_pas_la_fenetre_et_evite_l_api():
    s = _src("provision/bootstrap.ps1")
    die = s[s.index("function Die"):s.index("function Verify-Release")]
    assert "if ($PSCommandPath) { exit 1 }" in die and "throw" in die
    assert s.index("releases/latest\"") < s.index("Invoke-RestMethod \"$api/releases/latest\"")
    assert "redirect_url" in s
    assert all(ord(c) < 128 for c in s)              # PowerShell 5 lit un fichier sans BOM en ANSI


# ── 8, 9. golem.cmd, citations ─────────────────────────────────────────────────────────
def test_golem_cmd_passe_en_utf8_d_abord():
    assert W.launcher_script(r"C:\Users\Hélène\golem", r"C:\py\python.exe").startswith("@chcp 65001>nul\r\n")


def test_les_chemins_sont_cites(monkeypatch):
    seen = {}
    monkeypatch.setattr(W.subprocess, "run", lambda argv, **kw: seen.setdefault("argv", argv) and None)
    W.exe_version(r"C:\l'app\reaper.exe")
    assert "-LiteralPath 'C:\\l''app\\reaper.exe'" in seen["argv"][-1]
    assert W._reaper_dir({"reaper_dir": ' "D:\\REAPER\\" '}) == "D:\\REAPER"
    assert W._reaper_dir({"reaper_dir": "D:\\"}) == "D:\\"
    assert E._arg("C:\\Mon dossier\\") == '"C:\\Mon dossier\\\\"'
    assert E._arg("C:\\Program Files\\x") == '"C:\\Program Files\\x"'


# ── 10. bits d'exécution ───────────────────────────────────────────────────────────────
@pytest.mark.skipif(os.name == "nt", reason="modes Unix")
def test_l_extraction_garde_le_bit_d_execution(tmp_path):
    from bridge import release_update as U
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        zi = zipfile.ZipInfo("golem-1/provision/reload.sh")
        zi.external_attr = (stat.S_IFREG | 0o755) << 16
        z.writestr(zi, "#!/bin/sh\n")
        z.writestr("golem-1/bridge/app.py", "x")
    zp = tmp_path / "g.zip"
    zp.write_bytes(b.getvalue())
    U.extract(str(zp), str(tmp_path / "x"))
    assert os.stat(tmp_path / "x" / "golem-1" / "provision" / "reload.sh").st_mode & 0o111
    assert not os.stat(tmp_path / "x" / "golem-1" / "bridge" / "app.py").st_mode & 0o111


# ── 11. macOS ──────────────────────────────────────────────────────────────────────────
def test_le_plist_mac_porte_les_raisons_de_confidentialite():
    from provision import desktop as D
    p = plistlib.loads(D.mac_app_plist("golem", "x"))
    for k in ("NSMicrophoneUsageDescription", "NSAppleEventsUsageDescription", "NSLocalNetworkUsageDescription"):
        assert p[k].startswith("golem ")


def test_reaper_mac_ecrit_son_journal(monkeypatch):
    from provision import desktop as D
    seen = {}
    monkeypatch.setattr(D.sys, "platform", "darwin")
    monkeypatch.setenv("GOLEM_REAPER_LOG", "/tmp/x.log")
    monkeypatch.setattr(D.subprocess, "Popen", lambda argv, **kw: seen.setdefault("argv", argv))
    D.launch_reaper(["/Applications/REAPER.app/Contents/MacOS/REAPER", "-nosplash"])
    a = seen["argv"]
    assert a[:2] == ["open", "-j"] and a[a.index("--stdout") + 1] == "/tmp/x.log" == a[a.index("--stderr") + 1]
    assert a[-2:] == ["--args", "-nosplash"]


def test_le_garde_mac_remasque_reaper(monkeypatch):
    from provision import desktop as D
    from provision import desktop_window as DW
    calls = []
    monkeypatch.setattr(DW, "mac_set_reaper_visible", lambda v: calls.append(("vis", v)))
    monkeypatch.setattr(DW, "_osascript", lambda s: calls.append(("osa", s)))
    monkeypatch.setattr(D, "_mac_booting", lambda: True)
    assert D._mac_hide_reaper_tick() == 1.0 and calls == [("vis", False)]
    calls.clear()
    monkeypatch.setattr(D, "_mac_booting", lambda: False)
    assert D._mac_hide_reaper_tick() == 5.0 and "if not frontmost" in calls[0][1]

    def boom(v):
        raise RuntimeError("no System Events")
    monkeypatch.setattr(DW, "mac_set_reaper_visible", boom)
    monkeypatch.setattr(D, "_mac_booting", lambda: True)
    assert D._mac_hide_reaper_tick() == 1.0           # jamais d'exception


def test_le_garde_mac_demarre_sur_darwin(monkeypatch):
    from provision import desktop as D
    started = []
    monkeypatch.setattr(D.sys, "platform", "darwin")
    monkeypatch.delenv("GOLEM_SHOW_REAPER", raising=False)
    monkeypatch.setattr(D, "_start_mac_reaper_hide_guard", lambda: started.append(1))
    D.start_reaper_window_guard()
    assert started == [1]
