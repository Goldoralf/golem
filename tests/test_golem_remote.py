# SPDX-License-Identifier: GPL-3.0-or-later
"""`golem remote` : la fenêtre de golem desktop sur UN AUTRE golem du réseau (docs/devices-people.md §2 bis)."""
import http.server
import os
import subprocess
import sys
import threading
import time

import pytest

from provision import desktop

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_l_adresse_tapee_devient_la_fenetre_de_ce_golem():
    ok = lambda seen: lambda base: seen.append(base) or True
    seen = []
    for typed in ("golem-rack.local", "http://golem-rack.local:8770/app/", " golem-rack.local:8770 "):
        assert desktop.remote_url(typed, ok(seen)) == "http://golem-rack.local:8770/app/device.html?shell=remote"
    assert desktop.remote_url("10.0.0.5:9000", ok(seen)).startswith("http://10.0.0.5:9000/")
    # un nom tout court : .local d'abord (la clé d'appairage vaut pour UNE adresse), puis tel quel
    assert desktop.remote_url("golem-rack", lambda b: True).startswith("http://golem-rack.local:8770/")
    assert desktop.remote_url("golem-rack", lambda b: ".local" not in b).startswith("http://golem-rack:8770/")
    for bad in ("", "a b", "x;rm -rf", "$(id)"):
        with pytest.raises(RuntimeError, match="Not an address"):
            desktop.remote_url(bad, ok(seen))
    with pytest.raises(RuntimeError, match="No golem answers"):
        desktop.remote_url("golem-rack.local", lambda b: False)


@pytest.mark.skipif(sys.platform != "linux", reason="lanceur Linux")
def test_le_lanceur_linux_ouvre_la_fenetre_sans_rien_demarrer(tmp_path):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    out = tmp_path / "argv"
    chrome = tmp_path / "bin" / "chromium"                 # le PREMIER nom que le lanceur cherche : la CI a aussi un vrai chromium
    chrome.parent.mkdir()
    chrome.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > {out}.tmp; mv {out}.tmp {out}\n')
    chrome.chmod(0o755)
    env = {**os.environ, "HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "share"),
           "PATH": f"{chrome.parent}:/usr/bin:/bin"}
    run = lambda *a: subprocess.run(["bash", os.path.join(ROOT, "provision", "golem"), "remote", *a], env=env,
                                    capture_output=True, text=True, timeout=30)
    port = srv.server_address[1]
    try:
        assert run(f"http://127.0.0.1:{port}/app/").returncode == 0
        for _ in range(100):
            if out.exists():
                break
            time.sleep(0.05)
        argv = out.read_text().splitlines()
        assert f"--app=http://127.0.0.1:{port}/app/device.html?shell=remote" in argv
        prof = next(a for a in argv if a.startswith("--user-data-dir="))
        # `golem stop` ferme les fenêtres par `pkill -f --user-data-dir=<…/browser>` : ce profil n'est pas de celles-là
        assert prof.endswith("/golem-remote")
    finally:
        srv.shutdown()
    bad, dead = run("a b;c"), run(f"127.0.0.1:{port}")
    assert bad.returncode == 2 and "not an address" in bad.stdout
    srv.server_close()
    dead = run(f"127.0.0.1:{port}")
    assert dead.returncode == 1 and "no golem answers" in dead.stdout


def test_a_distance_la_coquille_ne_touche_pas_a_la_fenetre_du_golem():
    src = open(os.path.join(ROOT, "app", "device.html"), encoding="utf-8").read()
    assert "if (!isRemote) import('./shell-geom.js')" in src and "if (isPhone || isRemote) delete window.golemTabletSheet" in src
