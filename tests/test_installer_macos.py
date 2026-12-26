# SPDX-License-Identifier: GPL-3.0-or-later
"""L'installateur macOS (docs/platforms.md, 2026-10-04) — ce qui se vérifie sans Mac."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "installer"))

import platform_macos as M  # noqa: E402

INTERFACE = ("NAME", "PRIVILEGE", "STEPS", "default_dir", "checks", "reaper_detect", "reaper_install",
             "sizes", "ui", "run_step", "open_url")      # la même liste que test_installer_windows.py


def test_same_interface_as_linux_and_windows():
    for attr in INTERFACE:
        assert hasattr(M, attr), attr
    assert M.PRIVILEGE == "uac"                    # une fenêtre du système, aucun mot de passe dans l'écran
    assert [s for s, _ in M.STEPS] == ["source", "system", "bridge", "sounds", "profile"]


def test_server_picks_macos_with_one_platform_test():
    srv = open(os.path.join(ROOT, "installer", "server.py"), encoding="utf-8").read()
    assert '"darwin": "platform_macos"' in srv


def test_the_admin_window_quotes_paths_with_spaces_and_quotes():
    cmd = M.elevated_command("/Users/w/My GoleM/provision/macos/install-system.sh", "/tmp/a b.log",
                             ["--reaper", "--nam"])
    assert cmd[:2] == ["osascript", "-e"]
    script = cmd[2]
    assert script.startswith('do shell script "') and script.endswith("with administrator privileges")
    assert "'/Users/w/My GoleM/provision/macos/install-system.sh'" in script
    assert "--log '/tmp/a b.log' '--reaper' '--nam'" in script


def test_ui_strings_are_english_plain_text():
    u = M.ui()
    blob = json.dumps(u, ensure_ascii=False)
    assert "<b>" not in "".join(u["permission"])          # l'écran échappe : une balise s'afficherait telle quelle
    for word in (" le ", " la ", " les ", " une ", " est "):
        assert word not in blob, word


def test_switches_follow_the_pins(monkeypatch):
    monkeypatch.setattr(M, "reaper_detect", lambda src: {"found": True})
    sw = M.system_switches(ROOT)
    pins = M.pins(ROOT)
    assert "--nam" in sw and "--reaper" not in sw
    assert ("--avldrums" in sw) == ("avldrums" in pins)
    assert ("--vitalium" in sw) == ("pawpaw" in pins)
    assert ("--sfizz" in sw) == ("sfizz" in pins)                  # le lecteur SFZ : piano Keys + kits importés
    # plus de Proteus (2026-11-15 : le bloc boost est retiré, catalogue v48), plus de Dragonfly (2026-11-27 : gfx-reverb
    # joue les trois réverbes)
    assert "--dragonfly" not in sw and "--proteus" not in sw


def test_system_script_knows_every_switch():
    sh = open(os.path.join(ROOT, "provision", "macos", "install-system.sh"), encoding="utf-8").read()
    assert sh.startswith("#!/bin/bash\n") and "\r" not in sh
    for sw in ("--log", "--reaper", "--nam", "--avldrums", "--sfizz", "--vitalium"):
        assert re.search(rf"^\s*{sw}\)", sh, re.M), sw
    assert not re.search(r"^\s*--proteus\)", sh, re.M)            # retiré le 2026-11-15
    assert not re.search(r"^\s*--dragonfly\)", sh, re.M)          # retiré le 2026-11-27


def test_manual_installs_are_listed_on_the_last_page():
    """Vital a sa carte (re-vérifiée en direct) ; le reste est une liste, chaque ligne avec son lien."""
    u = M.ui()
    assert u["vital"] is True and u["vital_installer"] == "macOS installer"
    names = [m[0] for m in u["manual"]]
    assert "Surge XT" in names and not any(n.startswith("Vital") for n in names)
    assert "Dragonfly Reverb" not in names
    # plus de blocs pour eux (catalogue v48) : ni Proteus, ni Spectral Shift, ni TapeDelay2, ni l'EQ x42 ; golem-fx joue
    # les blocs de ZamAudio, de Spectral Compressor et du limiteur / autotune x42 (2026-11-27)
    assert not {"Proteus", "Spectral Shift", "Airwindows TapeDelay2", "ZamAudio plugins", "Spectral Compressor",
                "x42 Limiter and Autotune"} & set(names)
    assert not any("EQ" in n for n in names)
    assert all(url and url.startswith("https://") for _, _, url in u["manual"])


def test_only_the_pythons_the_bridge_lock_installs_are_accepted():
    # onnxruntime 1.23.2 (darwin) : wheels cp312 et cp313 seulement — la 3.15 cassait l'étape bridge (2026-11-04)
    assert M.python_ok((3, 12)) and M.python_ok((3, 13))
    assert not M.python_ok((3, 11)) and not M.python_ok((3, 14)) and not M.python_ok((3, 15))
    cmd = open(os.path.join(ROOT, "install-macos.command"), encoding="utf-8").read()
    assert "(3, 12) <= sys.version_info[:2] <= (3, 13)" in cmd


def test_neither_proteus_nor_dragonfly_is_installed_any_more():
    sh = open(os.path.join(ROOT, "provision", "macos", "install-system.sh"), encoding="utf-8").read()
    # catalogue v48 : le bloc boost (Proteus) est retiré (2026-11-15) ; gfx-reverb joue Reverb, Plate et Room (2026-11-27)
    code = "\n".join(ln for ln in sh.splitlines() if not ln.lstrip().startswith("#"))
    assert "Proteus.vst3" not in code and "Dragonfly" not in code
    pins = M.pins(ROOT)
    assert "proteus" not in pins and "dragonfly" not in pins


def test_the_command_line_tools_are_a_blocking_check(monkeypatch, tmp_path):
    # python-rtmidi n'a pas de wheel macOS : sans les CLT, pip échoue à l'étape bridge (audit 2026-11-04)
    from subprocess import CompletedProcess
    monkeypatch.setattr(M.subprocess, "run", lambda *a, **k: CompletedProcess(a, 0, stdout=f"{tmp_path}\n", stderr=""))
    assert M.clt_ok()
    monkeypatch.setattr(M.subprocess, "run", lambda *a, **k: CompletedProcess(a, 0, stdout=f"{tmp_path}/gone\n", stderr=""))
    assert not M.clt_ok()
    monkeypatch.setattr(M.subprocess, "run", lambda *a, **k: CompletedProcess(a, 2, stdout="", stderr="error"))
    assert not M.clt_ok()


@pytest.mark.skipif(sys.platform == "win32", reason="chemins et droits POSIX de macOS")
def test_a_clone_in_a_protected_folder_is_not_installed_in_place(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("Desktop", "Documents", "Downloads"):
        assert M.tcc_protected(str(tmp_path / name / "golem")) == name
    assert M.tcc_protected(str(tmp_path / "golem")) is None
    assert M.tcc_protected(str(tmp_path / "Desktopish" / "golem")) is None
    server = open(os.path.join(ROOT, "installer", "server.py"), encoding="utf-8").read()
    assert 'getattr(P, "tcc_protected"' in server


@pytest.mark.skipif(sys.platform == "win32", reason="chemins et droits POSIX de macOS")
def test_the_elevated_script_runs_from_a_private_copy(monkeypatch, tmp_path):
    # le bash élevé ne lit pas un dossier protégé (« Operation not permitted (126) », 2026-10-16)
    calls = []
    monkeypatch.setattr(M.subprocess, "run", lambda *a, **k: calls.append(a[0]))
    monkeypatch.setattr(M.tempfile, "tempdir", str(tmp_path))
    stage = M._stage_system_script(ROOT)
    assert sorted(os.listdir(stage)) == ["install-system.sh", "pins.json"]
    assert stage.startswith(str(tmp_path)) and oct(os.stat(stage).st_mode)[-3:] == "700"
    assert calls and calls[0][:3] == ["xattr", "-dr", "com.apple.quarantine"]


def test_the_reaper_version_is_compared_as_major_minor(tmp_path):
    # REAPER 7.82 macOS écrit « 7.82.0_3385784u » : comparé tel quel au pin, l'écran avertissait même à 7.79 exact
    import plistlib
    app = tmp_path / "REAPER.app"
    (app / "Contents").mkdir(parents=True)
    for raw, want in (("7.82.0_3385784u", "7.82"), ("7.79", "7.79"), ("7.79.1", "7.79.1"), ("weird", "weird")):
        with open(app / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump({"CFBundleShortVersionString": raw}, f)
        assert M.app_version(str(app)) == want


def test_the_golem_nam_build_rolls_back_and_belongs_to_root():
    sh = open(os.path.join(ROOT, "provision", "macos", "install-system.sh"), encoding="utf-8").read()
    assert 'mv "$vst.golem-prev" "$vst"' in sh and 'chown -R root:wheel "$vst"' in sh
    # le témoin s'écrit APRÈS la copie réussie
    assert sh.index('chown -R root:wheel "$vst"') < sh.index('> "$mark"')


def test_la_fenetre_de_l_installateur_se_suit_par_son_profil(monkeypatch):
    """app_alive (2026-11-04) : la fenêtre vit tant qu'un navigateur porte NOTRE profil — même quand le processus
    lancé a passé la main ; aucune fenêtre ouverte par nous = False ; une lecture ratée = True (on ne ferme pas)."""
    import subprocess
    from installer import platform_macos as M
    monkeypatch.setattr(M, "_OPEN_PROFILE", None)
    assert M.app_alive() is False
    monkeypatch.setattr(M, "_OPEN_PROFILE", "/Users/x/Library/Application Support/GoleM/installer-browser")
    ps = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome --app=http://127.0.0.1:1 " \
         "--user-data-dir=/Users/x/Library/Application Support/GoleM/installer-browser --no-first-run\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=ps))
    assert M.app_alive() is True
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="/sbin/launchd\n"))
    assert M.app_alive() is False

    def boom(*a, **k):
        raise OSError("ps")
    monkeypatch.setattr(subprocess, "run", boom)
    assert M.app_alive() is True


# ── audit macOS du 2026-12-25 ────────────────────────────────────────────────────────────────────────────────────────
def _sh():
    return open(os.path.join(ROOT, "provision", "macos", "install-system.sh"), encoding="utf-8").read()


def _section(sh, start, end):
    i = sh.index(start)
    return sh[i:sh.index(end, i)]


@pytest.mark.skipif(sys.platform == "win32", reason="chemins et droits POSIX de macOS")
def test_an_external_drive_is_protected_unless_the_home_lives_there(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert M.tcc_protected("/Volumes/USB/golem") == "Volumes"
    assert M.tcc_place("Volumes") == "an external drive" and M.tcc_place("Documents") == "your Documents folder"
    monkeypatch.setattr(M, "VOLUMES", str(tmp_path))          # le dossier personnel SUR le disque externe
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert M.tcc_protected(str(tmp_path / "home" / "golem")) is None


def _installer_server(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("golem_installer_mac", os.path.join(ROOT, "installer", "server.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "P", M)
    return m


@pytest.mark.skipif(sys.platform == "win32", reason="chemins et droits POSIX de macOS")
def test_a_protected_install_folder_is_refused_on_screen(monkeypatch, tmp_path):
    """Le dossier d'INSTALLATION dans Documents/Bureau/Téléchargements : 400 et une phrase, S["dir"] inchangé ; un
    module sans tcc_protected (Linux, Windows) ne refuse rien."""
    import http.client
    import threading
    from http.server import ThreadingHTTPServer
    monkeypatch.setenv("HOME", str(tmp_path))
    m = _installer_server(monkeypatch)
    m.S["src"], m.S["dir"] = ROOT, str(tmp_path / "golem")
    assert "macOS protects your Documents folder" in m._tcc_refusal(str(tmp_path / "Documents" / "golem"))
    assert "~/golem" in m._tcc_refusal("~/Downloads/golem")
    assert m._tcc_refusal(str(tmp_path / "golem")) is None
    srv = ThreadingHTTPServer(("127.0.0.1", 0), m.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def post(body):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
            c.request("POST", "/api/config", body=json.dumps(body),
                      headers={"Content-Type": "application/json", "X-Golem-Token": m.S["token"]})
            r = c.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        code, r = post({"dir": str(tmp_path / "Desktop" / "golem")})
        assert code == 400 and "Desktop" in r["error"] and m.S["dir"] == str(tmp_path / "golem")
        code, r = post({"dir": str(tmp_path / "music" / "golem")})
        assert code == 200 and m.S["dir"] == str(tmp_path / "music" / "golem")
    finally:
        srv.shutdown()
        srv.server_close()

    class NoTcc:
        pass
    monkeypatch.setattr(m, "P", NoTcc)
    assert m._tcc_refusal(str(tmp_path / "Documents" / "golem")) is None


class _Ctx:
    def __init__(self, S):
        self.S, self.lines = S, []

    def log(self, line, step):
        self.lines.append(line)

    def run(self, cmd, step, **k):
        return 0


@pytest.mark.skipif(sys.platform == "win32", reason="chemins et droits POSIX de macOS")
def test_the_source_step_refuses_a_protected_target(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    copied = []
    monkeypatch.setattr(M, "step_source", lambda ctx, src, target: copied.append(target) or 0)
    ctx = _Ctx({"src": ROOT, "dir": str(tmp_path / "Documents" / "golem"), "dry": False})
    assert M.run_step("source", ctx) == 1 and not copied
    assert any("macOS protects" in ln and "~/golem" in ln for ln in ctx.lines)
    ctx = _Ctx({"src": ROOT, "dir": str(tmp_path / "golem"), "dry": False})
    assert M.run_step("source", ctx) == 0 and copied == [str(tmp_path / "golem")]


def test_a_failed_staging_stops_the_log_tail(monkeypatch, tmp_path):
    """_stage_system_script qui lève ne laisse pas le fil du journal tourner (audit 2026-12-25)."""
    threads = []
    real = M.threading.Thread

    def spy(*a, **k):
        t = real(*a, **k)
        threads.append(t)
        return t
    monkeypatch.setattr(M.threading, "Thread", spy)
    monkeypatch.setenv("TMPDIR", str(tmp_path))

    def boom(src):
        raise OSError("disk full")
    monkeypatch.setattr(M, "_stage_system_script", boom)
    with pytest.raises(OSError):
        M.run_elevated(_Ctx({"src": ROOT, "dry": False, "log": []}), "system", ["--nam"])
    assert threads and not threads[0].is_alive()


def test_finish_asks_the_automation_question_and_the_texts_say_why(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(M.subprocess, "Popen", lambda cmd, **k: started.append(cmd))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))                # ce que lit expanduser sous Windows
    (tmp_path / "Library" / "Logs").mkdir(parents=True)
    py = tmp_path / "golem" / ".venv" / "bin" / "python"
    py.parent.mkdir(parents=True)
    py.write_text("")
    assert M.finish(_Ctx({"dry": False, "dir": str(tmp_path / "golem")})) is True
    assert started[0] == M.AUTOMATION_PROBE and "System Events" in started[0][2]
    assert started[1][1:] == ["-m", "provision.desktop", "start"]
    u = M.ui()
    assert "Microphone" in u["first_run"] and "Automation" in u["first_run"]
    # l'étape system pose toujours le NAM bâti par golem (lit l'A2) : plus d'avertissement « A2 »
    assert not any("A2" in "".join(row) for row in u["next"])


def test_sfizz_and_pawpaw_never_stop_the_system_step():
    """sfizz 1.2.3 et PawPaw 1.1 déclarent hostArchitectures="x86_64" (binaires universels) : posés par leurs charges
    utiles, Rosetta + installer en repli, et un échec n'arrête jamais le script."""
    sh = _sh()
    assert "ensure_rosetta()" in sh and "softwareupdate --install-rosetta --agree-to-license" in sh
    assert "pkgutil --expand-full" in sh and "/Library/Audio/Plug-Ins/?*" in sh
    for start, end in (('if [ "$DO_SFIZZ" = 1 ]', '# ── Vitalium'), ('if [ "$DO_VITALIUM" = 1 ]', '# Dragonfly')):
        part = _section(sh, start, end)
        assert "install_plugin_pkg" in part
        assert "fail " not in part and "install_pkg " not in part and "exit 1" not in part
    # Rosetta n'est plus demandée AVANT d'essayer les charges utiles
    fn = _section(sh, "install_plugin_pkg() {", "\n}\n")
    assert fn.index("pkg_payloads") < fn.index("ensure_rosetta")


@pytest.mark.skipif(sys.platform == "win32", reason="bash")
def test_pkg_payloads_lands_each_component_at_its_install_location(tmp_path):
    """pkg_payloads exécuté pour de vrai, pkgutil/ditto/chown simulés : la disposition des paquets épinglés
    (sfizz : un composant par format, install-location = le dossier du format ; vu le 2026-12-25)."""
    import subprocess
    sh = _sh()
    fn = sh[sh.index("warn() {"):sh.index("\n", sh.index("warn() {"))] + "\n" + _section(sh, "pkg_payloads() {", "\n}\n") + "\n}\n"
    fake = tmp_path / "expanded"
    for comp, loc, bundle in (("sfizz-lv2.pkg", "/Library/Audio/Plug-Ins/LV2/", "sfizz.lv2"),
                              ("sfizz-vst3.pkg", "/Library/Audio/Plug-Ins/VST3/", "sfizz.vst3"),
                              ("evil.pkg", "/usr/local/bin/", "evil")):
        (fake / comp / "Payload" / bundle).mkdir(parents=True)
        (fake / comp / "PackageInfo").write_text(f'<pkg-info overwrite-permissions="true" install-location="{loc}" auth="root">\n')
    script = fn + f'''
pkgutil() {{ cp -R "{fake}" "$3"; }}
mkdir() {{ case "$2" in /Library/*|/usr/*) return 0 ;; esac; command mkdir "$@"; }}
ditto() {{ echo "DITTO $(ls "$1") $2"; }}
chown() {{ echo "CHOWN $*"; }}
pkg_payloads x.pkg sfizz; echo "RC=$?"
'''
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    text = out.stdout + out.stderr
    assert "DITTO sfizz.lv2 /Library/Audio/Plug-Ins/LV2" in text
    assert "DITTO sfizz.vst3 /Library/Audio/Plug-Ins/VST3" in text
    assert "CHOWN -R root:wheel /Library/Audio/Plug-Ins/LV2/sfizz.lv2" in text
    assert "evil.pkg skipped" in text and "DITTO evil" not in text
    assert "RC=0" in text


def test_the_golem_nam_build_is_sealed_and_its_backup_cleared():
    sh = _section(_sh(), 'mark="/Library/Audio/Plug-Ins/VST3/.golem-nam-version"', "# ── AVL Drumkits")
    # le fichier « Icon\r » de l'archive 0.8.2 casse le scellement : ôté AVANT codesign, et un échec se DIT
    assert sh.index('"$vst/Icon"$\'\\r\'') < sh.index("codesign --force --deep -s -")
    assert "codesign --force --deep -s - \"$vst\" 2>/dev/null\n" not in sh and "|| warn" in sh
    assert 'rm -rf "$tmp" "$vst.golem-prev"' in sh


def test_the_reaper_image_licence_is_answered_without_a_terminal():
    fn = _section(_sh(), "mount_dmg() {", "\n}\n")
    assert "yes | PAGER=cat hdiutil attach" in fn and "-noverify" in fn


def test_the_launcher_prefers_python_3_12():
    # python-rtmidi 1.5.8 : wheels macOS cp312 seulement — en 3.13, pip compile (audit 2026-12-25)
    cmd = open(os.path.join(ROOT, "install-macos.command"), encoding="utf-8").read()
    loop = cmd[cmd.index("for c in"):cmd.index("; do")]
    assert loop.index("python3.12") < loop.index("python3.13")


@pytest.mark.skipif(sys.platform == "win32", reason="bash")
def test_the_linux_bootstrap_sends_a_mac_to_its_own_installer(tmp_path):
    import subprocess
    (tmp_path / "uname").write_text("#!/bin/sh\necho Darwin\n")
    (tmp_path / "uname").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GOLEM_SRC": ""}
    r = subprocess.run(["bash", os.path.join(ROOT, "provision", "bootstrap.sh")], capture_output=True, text=True,
                       env=env, timeout=30, cwd=str(tmp_path))
    assert r.returncode == 1 and "double-click install-macos.command" in r.stderr
