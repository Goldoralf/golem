# SPDX-License-Identifier: GPL-3.0-or-later
"""« Connect to another golem », depuis l'icône du bureau (docs/golems-around.md) : la MÊME liste que Settings ▸ Connect ▸
Golems, sans démarrer le golem de ce PC. Un petit serveur sur 127.0.0.1, port libre, le temps de choisir : il sert app/ et
/api/golems (bridge/golems.py, même fichier config/golems.json), et s'arrête quand la page ne l'interroge plus.

    python -m provision.golems_window <navigateur> <profil> <largeur> <hauteur>

Gardes : l'hôte doit être CE 127.0.0.1:port (une page web qui viserait le port par un autre nom est refusée), et un
POST doit venir de cette page (Origin)."""
import http.server
import json
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IDLE_S = 25                       # la page interroge toutes les 4 s ; partie sur un golem ou fermée, elle se tait
FIRST_S = 90                      # un premier démarrage de navigateur peut être lent


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def log_message(self, *_):
        pass

    def _here(self):
        return f"127.0.0.1:{self.server.server_address[1]}"

    def _json(self, status, d):
        raw = json.dumps(d).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        from bridge import golems
        if self.headers.get("Host") != self._here():
            return self._json(403, {"error": "forbidden"})
        self.server.last = time.monotonic()
        path = urllib.parse.unquote(self.path.split("?")[0])
        if path == "/api/golems":
            return self._json(200, golems.listing())
        if path == "/api/auth/whoami":                   # lib.js : l'écran local, rien à appairer
            return self._json(200, {"local": True, "device": None, "token": "none"})
        if path.startswith("/app/") and ".." not in path and not path.endswith("/"):
            return super().do_GET()
        return self._json(404, {"error": "not found"})

    do_HEAD = do_GET

    def do_POST(self):
        from bridge import golems
        if self.headers.get("Host") != self._here() or self.headers.get("Origin") != f"http://{self._here()}":
            return self._json(403, {"error": "forbidden"})
        self.server.last = time.monotonic()
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
        except ValueError:
            body = {}
        if not self.path.startswith("/api/golems/"):
            return self._json(404, {"error": "not found"})
        return self._json(*golems.act(self.path[len("/api/golems/"):], body))


def serve():
    """(serveur, adresse de la page) — déjà à l'écoute."""
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    srv.last = None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/app/golems.html"


def wait_idle(srv, idle=IDLE_S, first=FIRST_S):
    t0 = time.monotonic()
    while True:
        time.sleep(0.5)
        now = time.monotonic()
        if (srv.last is None and now - t0 > first) or (srv.last is not None and now - srv.last > idle):
            srv.shutdown()
            return


def browser_args(browser, url, profile, w, h):
    return [browser, f"--app={url}", f"--user-data-dir={profile}", f"--window-size={w},{h}", "--no-first-run",
            "--no-default-browser-check", "--disable-features=Translate,LocalNetworkAccessChecks"]


def main(argv):
    browser, profile, w, h = argv
    Path(profile).mkdir(parents=True, exist_ok=True)
    srv, url = serve()
    subprocess.Popen(browser_args(browser, url, profile, w, h), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    wait_idle(srv)


if __name__ == "__main__":
    main(sys.argv[1:])
