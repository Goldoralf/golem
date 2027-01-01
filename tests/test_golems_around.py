# SPDX-License-Identifier: GPL-3.0-or-later
"""Les autres golems du réseau (docs/golems-around.md) : bridge/golems.py contre un faux golem, et ses droits."""
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bridge import auth, golems

GID = "0123456789abcdef"


class Fake:
    """Un golem voisin : hello, code, whoami, transfert, arrêt, retrait d'appareil."""
    def __init__(self, old=False, gid=GID, name="golem-rack"):
        self.tokens, self.calls, self.old, self.gid, self.recording = {"good"}, [], old, gid, False
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _say(self, st, d):
                raw = json.dumps(d).encode()
                self.send_response(st)
                self.end_headers()
                self.wfile.write(raw)

            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                tok = self.headers.get("x-golem-token")
                ok = tok in fake.tokens
                fake.calls.append((self.command, self.path, tok))
                if self.path == "/api/health":
                    return self._say(200, {"ok": True, "reaper_connected": True})
                if self.path == "/api/hello":
                    if fake.old:
                        return self._say(403, {"error": "unauthorized"})
                    d = {"golem": True, "id": fake.gid, "name": name, "dedicated": True, "paired": ok}
                    return self._say(200, {**d, "admin": True, "preset": "Jazz Box", "card": "XR18", "version": "v1", "recording": fake.recording,
                                           "power": True} if ok else d)
                if self.path == "/api/auth/pair":
                    return self._say(200, {"token": "good"}) if body.get("code") == "123456" else self._say(410, {"error": "wrong"})
                if not ok:
                    return self._say(403, {})
                if self.path == "/api/auth/whoami":
                    return self._say(200, {"device": {"id": "dev1"}})
                if self.path == "/api/auth/handoff":
                    return self._say(200, {"code": "once"})
                if self.path == "/api/system/power":
                    if fake.recording and not body.get("force"):
                        return self._say(409, {"error": "a take is recording", "recording": True})
                    return self._say(200, {"ok": True})
                return self._say(200, {})

            do_GET = do_POST = do_DELETE = _do
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addr = f"127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setattr(golems, "PATH", str(tmp_path / "golems.json"))
    golems._CACHE.update(at=0.0, rows=None)
    golems._FOUND.clear()
    made = []

    def make(**k):
        made.append(Fake(**k))
        return made[-1]
    yield make
    for f in made:
        f.close()
    golems._FOUND.clear()
    golems._CACHE.update(at=0.0, rows=None)


def fresh():
    golems._CACHE["rows"] = None
    return golems.golems()


def connected(f):
    golems.add(f.addr)
    fresh()
    assert golems.act("pair", {"id": f.gid, "code": "123 456"}) == (200, {"ok": True})


def test_trouve_puis_connecte_puis_ouvert(fake):
    f = fake()
    ip, port = f.addr.split(":")
    golems._FOUND["GoleM._http._tcp.local."] = [(ip, int(port))]
    row = fresh()[0]
    assert (row["name"], row["state"], row["id"]) == ("golem-rack", "new", GID) and "info" not in row
    assert golems.act("open", {"id": GID})[0] == 409                                  # pas encore connecté
    st, d = golems.act("pair", {"id": GID, "code": "000000"})
    assert st == 410 and "code" in d["error"].lower()
    assert golems.act("pair", {"id": GID, "code": "12"})[0] == 400
    connected(f)
    row = fresh()[0]
    assert row["state"] == "on" and row["info"]["preset"] == "Jazz Box" and row["info"]["admin"] is True
    st, d = golems.act("open", {"id": GID})
    assert st == 200 and d["code"] == "once" and d["urls"] == [f"http://golem-rack.local:{port}", f"http://{f.addr}"]


def test_le_jeton_ne_sort_ni_de_l_api_ni_du_fichier_prive(fake):
    f = fake()
    connected(f)
    assert "good" not in json.dumps(golems.listing()) and "token" not in json.dumps(golems.listing())
    if os.name == "posix":
        assert os.stat(golems.PATH).st_mode & 0o777 == 0o600


def test_un_golem_eteint_reste_dans_la_liste_et_un_jeton_refuse_se_redemande(fake):
    f = fake()
    connected(f)
    f.tokens.clear()                                                                  # retiré dans Devices, là-bas
    assert fresh()[0]["state"] == "new" and golems.act("open", {"id": GID})[0] == 409
    f.close()
    row = fresh()[0]
    assert row["state"] == "off" and row["name"] == "golem-rack" and row["seen"]
    assert golems.act("power", {"id": GID, "action": "restart"})[0] == 502


def test_un_golem_d_avant_se_dit_et_ne_se_connecte_pas(fake):
    f = fake(old=True)
    ip, port = f.addr.split(":")
    golems._FOUND["GoleM._http._tcp.local."] = [(ip, int(port))]
    row = fresh()[0]
    assert row["state"] == "old" and golems.act("pair", {"id": row["id"], "code": "123456"})[0] == 502
    assert golems.act("add", {"address": f.addr})[0] == 409


def test_redemarrer_dit_qu_une_prise_tourne(fake):
    f = fake()
    connected(f)
    f.recording = True
    st, d = golems.act("power", {"id": GID, "action": "restart"})
    assert st == 409 and d["recording"] is True
    assert golems.act("power", {"id": GID, "action": "restart", "force": True})[0] == 200
    assert golems.act("power", {"id": GID, "action": "format"})[0] == 400


def test_oublier_retire_aussi_l_appareil_la_bas(fake):
    f = fake()
    connected(f)
    assert golems.act("forget", {"id": GID}) == (200, {"ok": True, "removed_there": True})
    assert ("DELETE", "/api/auth/devices/dev1", "good") in f.calls and golems.golems(0) == []


def test_ce_golem_ci_ne_se_liste_pas(fake):
    f = fake(gid=golems.my_id())
    ip, port = f.addr.split(":")
    golems._FOUND["GoleM._http._tcp.local."] = [(ip, int(port))]
    assert fresh() == [] and golems.act("add", {"address": f.addr})[0] == 409


def test_les_adresses():
    assert golems.parse_address("golem-rack") == ["golem-rack.local:8770", "golem-rack:8770"]
    assert golems.parse_address(" http://192.168.1.20:9000/app/ ") == ["192.168.1.20:9000"]
    for bad in ("", "a b", "x;y", "http://", "-x"):
        with pytest.raises(golems.GolemError):
            golems.parse_address(bad)


def test_le_nom_dit_par_un_golem_qui_se_connecte(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "_db", {"devices": [], "invites": []})
    monkeypatch.setattr(auth, "_save", lambda *a, **k: None)
    monkeypatch.setattr(auth, "_mac_of", lambda ip: "")
    got = auth.claim_pair(auth.create_pair_code()["code"], ua="golem (Linux computer)", name="golem-studio<script>")
    assert got["kind"] == "Computer" and got["name"] == "golem-studioscript"


def test_les_droits():
    class R:
        def __init__(self, path, method="GET"):
            self.method, self.headers, self.cookies, self.query_params = method, {}, {}, {}
            self.url = type("U", (), {"path": path, "hostname": "192.168.0.22"})()
            self.client = type("C", (), {"host": "192.168.0.25"})()
    assert auth.allowed_http(R("/api/hello")) is True
    assert auth.allowed_http(R("/api/golems")) is False and auth.allowed_http(R("/api/golems/open", "POST")) is False
    assert "/api/golems".startswith(auth.ADMIN_PREFIX) and "/api/golems/open".startswith(auth.SENSITIVE_GET_PREFIX)


def test_la_fenetre_sans_bridge_ne_repond_qu_a_sa_page(fake):
    from provision import golems_window as gw
    srv, url = gw.serve()
    base = url.split("/app/")[0]

    def ask(path, **h):
        body = h.pop("body", None)
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=h), timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    try:
        assert ask("/app/golems.html")[0] == 200 and json.loads(ask("/api/golems")[1])["golems"] == []
        assert ask("/api/golems", Host="evil.example")[0] == 403
        assert ask("/api/golems/forget", body=b'{"id":"x"}')[0] == 403                # sans Origin
        assert ask("/api/golems/forget", body=b'{"id":"x"}', Origin="http://evil.example")[0] == 403
        assert ask("/api/golems/forget", body=b'{"id":"x"}', Origin=base)[0] == 404   # golem inconnu : la page, elle, passe
        for private in ("/config/golems.json", "/app/../config/golems.json", "/app/%2e%2e/config/golems.json", "/app/"):
            assert ask(private)[0] == 404, private
        srv.last -= 100
        gw.wait_idle(srv)                                                              # la page s'est tue : il s'arrête
    finally:
        srv.server_close()
