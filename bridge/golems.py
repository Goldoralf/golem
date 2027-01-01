# SPDX-License-Identifier: GPL-3.0-or-later
"""LES AUTRES GOLEMS DU RÉSEAU (Settings ▸ Connect ▸ Golems, docs/golems-around.md) : les voir, se connecter à eux, les
ouvrir, les redémarrer ou les éteindre.

  · LES VOIR : chaque golem s'annonce déjà en mDNS (reach.py, `GoleM…._http._tcp.local.`). On écoute, puis on demande à
    chacun qui il est : `GET /api/hello` (ouvert : un identifiant et un nom ; le reste seulement avec un jeton).
  · S'Y CONNECTER : ce golem devient UN APPAREIL de l'autre, par le code à six chiffres de Devices — la même porte que
    pour un téléphone. Le jeton reste ICI (config/golems.json, 0600, jamais rendu par l'API).
  · L'OUVRIR : l'autre donne un code à usage unique (60 s, /api/auth/handoff) que la fenêtre échange sur
    /app/connect.html. Le navigateur ne voit donc jamais passer notre jeton avant d'être chez lui.

Sert aussi SANS bridge : la fenêtre « Connect to another golem » (provision/golems_window.py) importe ce module. Il ne
dépend donc de FastAPI nulle part. Toutes les routes sont au palier admin (auth.ADMIN_PREFIX) : qui peut ouvrir un
golem connecté d'ici reçoit ses droits là-bas."""
import concurrent.futures
import hashlib
import ipaddress
import json
import os
import platform
import re
import socket
import threading
import time
import urllib.error
import urllib.request

from . import config as C
from .golog import get

log = get("golems")

PORT = int(os.environ.get("GOLEM_PORT", "8770"))
PATH = os.path.join(C.CONFIG_DIR, "golems.json")
SEEN_EVERY = 600                 # la date « seen » ne se réécrit pas à chaque rafraîchissement de l'écran
_LOCK = threading.RLock()
_FOUND = {}                      # nom mDNS -> [(ip, port)…]
_ZC = {"on": False}
_CACHE = {"at": 0.0, "rows": None}


class GolemError(Exception):
    def __init__(self, msg, status=400, **extra):
        super().__init__(msg)
        self.status, self.extra = status, extra


# ── qui je suis ──────────────────────────────────────────────────────────────────────────────────
def my_id():
    """Public, et différent de connect.rack_id() (qui n'est jamais montré) : son empreinte."""
    from .connect import rack_id
    return hashlib.sha256(("golem-hello:" + rack_id() + os.environ.get("GOLEM_NAME", "")).encode()).hexdigest()[:16]


def my_name():
    """Le nom de la machine. GOLEM_NAME : deux bancs sur un même PC se distinguent."""
    n = re.sub(r"[^a-z0-9-]", "-", (os.environ.get("GOLEM_NAME") or socket.gethostname().split(".")[0]).lower()).strip("-")
    return n[:40] or "golem"


# ── les connus ───────────────────────────────────────────────────────────────────────────────────
def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            d = json.load(f)
        return [g for g in d.get("golems", []) if isinstance(g, dict) and g.get("id")]
    except (OSError, ValueError, AttributeError):
        return []


def _save(rows):
    tmp = f"{PATH}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)     # il contient des jetons
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"golems": rows}, f, indent=1)
    os.replace(tmp, PATH)
    _CACHE["rows"] = None


def _update(gid, **kw):
    with _LOCK:
        rows = _load()
        g = next((x for x in rows if x["id"] == gid), None)
        if g is None:
            g = {"id": gid}
            rows.append(g)
        g.update(kw)
        _save(rows)
        return g


# ── parler à un autre golem ──────────────────────────────────────────────────────────────────────
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                      # un jeton ne suit jamais une redirection


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def call(base, path, body=None, token=None, method=None, timeout=1.5):
    """(statut, corps) ; statut 0 = personne ne répond."""
    req = urllib.request.Request(base + path, method=method or ("GET" if body is None else "POST"),
                                 data=None if body is None else json.dumps(body).encode())
    req.add_header("User-Agent", f"golem ({platform.system()} computer)")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("x-golem-token", token)
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            raw, st = r.read(200_000), r.status
    except urllib.error.HTTPError as e:
        raw, st = e.read(20_000), e.code
    except (OSError, ValueError):
        return 0, {}
    try:
        d = json.loads(raw)
    except ValueError:
        d = {}
    return st, d if isinstance(d, dict) else {}


def parse_address(text):
    """« golem-rack », « 192.168.1.20 », « http://golem-rack.local:8770/app/ » → les `hôte:port` à essayer, dans l'ordre."""
    m = re.fullmatch(r"(?:https?://)?([A-Za-z0-9](?:[A-Za-z0-9._-]{0,252}))(?::(\d{1,5}))?(?:/.*)?", str(text or "").strip())
    if not m:
        raise GolemError("This is not an address. Example: golem-rack.local")
    host, port = m.group(1).lower(), m.group(2) or "8770"
    # un nom tout court : .local d'abord, celui que golem annonce
    return [f"{h}:{port}" for h in ((host,) if "." in host else (f"{host}.local", host))]


def hello(addr, token=None):
    """Ce que dit le golem de cette adresse, ou None. `old` : il répond, mais d'avant /api/hello."""
    st, d = call(f"http://{addr}", "/api/hello", token=token)
    if st == 200 and d.get("golem") and re.fullmatch(r"[0-9a-f]{16}", str(d.get("id"))):
        return d
    if st in (403, 404):                                 # 403 : sans jeton, une route inconnue est refusée (auth.PUBLIC_GET)
        st, d = call(f"http://{addr}", "/api/health")
        if st == 200 and "reaper_connected" in d:
            return {"golem": True, "old": True, "id": None, "name": None}
    return None


# ── écouter le réseau ────────────────────────────────────────────────────────────────────────────
def listen():
    """Une fois, au premier affichage. GOLEM_NO_REACH : les bancs n'écoutent ni n'annoncent rien."""
    with _LOCK:
        if _ZC["on"] or os.environ.get("GOLEM_NO_REACH") == "1" or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        _ZC["on"] = True
    try:
        from zeroconf import IPVersion, ServiceBrowser, Zeroconf
    except ImportError as e:
        log.warning("zeroconf absent (%s) : les golems du réseau ne se listent pas, l'adresse reste possible", e)
        return

    class _Listener:
        def add_service(self, zc, typ, name):
            if not name.lower().startswith("golem"):
                return
            i = zc.get_service_info(typ, name, 2000)
            if i:
                with _LOCK:
                    _FOUND[name] = [(a, i.port) for a in i.parsed_addresses(IPVersion.V4Only)]
                    _CACHE["rows"] = None

        update_service = add_service

        def remove_service(self, zc, typ, name):
            with _LOCK:
                _FOUND.pop(name, None)
    try:
        zc = Zeroconf(ip_version=IPVersion.V4Only)
        _ZC.update(zc=zc, browser=ServiceBrowser(zc, "_http._tcp.local.", _Listener()))
    except OSError as e:
        _ZC["on"] = False                                # pas de réseau encore : on réessaiera au prochain affichage
        log.warning("écoute mDNS impossible : %s", e)


def _my_ips():
    try:
        from . import connect
        return {a["ip"] for a in connect.addresses()["ipv4"]} | {"127.0.0.1"}
    except Exception:
        return {"127.0.0.1"}


def _local_order(addrs, mine):
    """Les adresses d'un golem, celles de NOTRE réseau d'abord (un PC annonce aussi ses ponts docker et virtuels)."""
    nets = [ipaddress.ip_network(f"{ip}/24", strict=False) for ip in mine if not ip.startswith("127.")]
    return sorted(addrs, key=lambda a: not any(ipaddress.ip_address(a[0]) in n for n in nets))


# ── la liste ─────────────────────────────────────────────────────────────────────────────────────
def _row(h, addr, known, now):
    st = "old" if h.get("old") else "on" if h.get("paired") else "new"
    name = h.get("name") or (known or {}).get("name") or addr.split(":")[0]
    host, port = addr.rsplit(":", 1)
    urls = [f"http://{h['name']}.local:{port}"] if h.get("name") else []
    row = {"id": h.get("id") or f"old:{addr}", "name": name, "state": st, "address": addr, "seen": now,
           "urls": list(dict.fromkeys([*urls, f"http://{host}:{port}"])), "dedicated": bool(h.get("dedicated"))}
    if st == "on":
        row["info"] = {k: h.get(k) for k in ("preset", "card", "version", "admin", "recording", "power")}
    return row


def golems(max_age=3.0):
    """Tous les golems, sans les jetons : connus d'abord, puis trouvés. Chaque adresse est interrogée en parallèle."""
    with _LOCK:
        if _CACHE["rows"] is not None and time.monotonic() - _CACHE["at"] < max_age:
            return _CACHE["rows"]
        known, found = {g["id"]: g for g in _load()}, {k: list(v) for k, v in _FOUND.items()}
    mine, me, now = _my_ips(), my_id(), int(time.time())

    def ask_found(addrs):
        for ip, port in _local_order(addrs, mine):
            h = hello(f"{ip}:{port}")
            if h:
                return h, f"{ip}:{port}"
        return None

    def ask_known(g):
        for addr in g.get("addrs") or []:
            h = hello(addr, g.get("token"))
            if h and h.get("id") == g["id"]:
                return h, addr
        return None
    rows = {}
    others = [a for a in found.values() if not any(ip in mine and port == PORT for ip, port in a)]
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        kn = {gid: ex.submit(ask_known, g) for gid, g in known.items()}
        fo = [ex.submit(ask_found, a) for a in others]
        for gid, f in kn.items():
            if f.result():
                rows[gid] = _row(*f.result(), known[gid], now)
        for f in fo:
            if not f.result():
                continue
            h, addr = f.result()
            gid = h.get("id") or f"old:{addr}"
            if gid == me or gid in rows:
                continue
            g = known.get(gid)
            if g:                                        # connu, mais à une nouvelle adresse
                h = hello(addr, g.get("token")) or h
                _update(gid, addrs=list(dict.fromkeys([addr, *(g.get("addrs") or [])]))[:4])
            rows[gid] = _row(h, addr, g, now)
    for gid, g in known.items():
        r = rows.get(gid)
        if r is None:
            rows[gid] = {"id": gid, "name": g.get("name") or "golem", "state": "off", "address": (g.get("addrs") or [""])[0],
                         "seen": g.get("seen"), "urls": [], "dedicated": bool(g.get("dedicated"))}
        elif now - (g.get("seen") or 0) > SEEN_EVERY or r["name"] != g.get("name"):
            _update(gid, seen=now, name=r["name"], dedicated=r["dedicated"])
        rows[gid]["known"] = True
    order = {"on": 0, "new": 1, "old": 1, "off": 2}
    out = sorted(rows.values(), key=lambda r: (order[r["state"]], r["name"]))
    with _LOCK:
        _CACHE.update(at=time.monotonic(), rows=out)
    return out


def listing():
    listen()
    return {"here": {"id": my_id(), "name": my_name()}, "golems": golems()}


# ── les gestes ───────────────────────────────────────────────────────────────────────────────────
def _reach(addrs, token=None, gid=None):
    for a in addrs:
        h = hello(a, token)
        if h and (gid is None or h.get("id") == gid):
            return h, a
    return None, None


def _known(gid):
    g = next((x for x in _load() if x["id"] == gid), None)
    if g is None or not g.get("token"):
        raise GolemError("This golem is not connected yet: type its code first.", 409)
    h, addr = _reach(g.get("addrs") or [], g["token"], gid)
    if h is None:
        raise GolemError(f"{g.get('name') or 'This golem'} does not answer. Is it switched on, and on the same network?", 502)
    if not h.get("paired"):
        raise GolemError(f"{h['name']} no longer knows this golem: type a new code.", 409)
    return g, h, addr


def add(text):
    """Un golem que le réseau ne montre pas (autre sous-réseau, mDNS filtré) : par son adresse."""
    addrs = parse_address(text)
    h, addr = _reach(addrs)
    if h is None:
        raise GolemError(f"No golem answers at {addrs[0]}. Is it switched on, and on the same network?", 502)
    if h.get("old"):
        raise GolemError("This golem runs an older version: update it first, in its Settings ▸ About.", 409)
    if h["id"] == my_id():
        raise GolemError("This is the address of this golem.", 409)
    with _LOCK:
        g = next((x for x in _load() if x["id"] == h["id"]), {})
        _update(h["id"], name=h["name"], seen=int(time.time()), dedicated=bool(h.get("dedicated")),
                addrs=list(dict.fromkeys([addr, *(g.get("addrs") or [])]))[:4])
    return {"ok": True, "id": h["id"]}


def pair(gid, code):
    code = re.sub(r"\D", "", str(code or ""))
    if len(code) != 6:
        raise GolemError("The code has six digits.")
    row = next((r for r in golems(max_age=30) if r["id"] == gid), None)
    if row is None or not row["address"] or row["state"] == "old":
        raise GolemError("This golem does not answer. Is it switched on, and on the same network?", 502)
    base = f"http://{row['address']}"
    st, d = call(base, "/api/auth/pair", {"code": code, "name": my_name()}, timeout=6)
    if st != 200 or not d.get("token"):
        raise GolemError("Wrong or expired code. Show a new one on that golem." if st else f"{row['name']} does not answer.",
                         410 if st else 502)
    _, w = call(base, "/api/auth/whoami", token=d["token"], timeout=4)
    _update(gid, name=row["name"], token=d["token"], device=(w.get("device") or {}).get("id"), seen=int(time.time()),
            dedicated=row["dedicated"], addrs=[row["address"]])
    log.info("connecté au golem %s", row["name"])
    return {"ok": True}


def open_code(gid):
    """De quoi OUVRIR ce golem : ses adresses (la fenêtre prend la première qui répond chez elle) et un code de 60 s."""
    g, h, addr = _known(gid)
    st, d = call(f"http://{addr}", "/api/auth/handoff", {}, token=g["token"], timeout=4)
    if st != 200 or not d.get("code"):
        raise GolemError(d.get("error") or f"{h['name']} refused.", 502)
    return {"name": h["name"], "urls": _row(h, addr, g, 0)["urls"], "code": d["code"]}


def power(gid, action, force=False):
    if action not in ("restart", "shutdown"):
        raise GolemError("action must be restart or shutdown")
    g, h, addr = _known(gid)
    st, d = call(f"http://{addr}", "/api/system/power", {"action": action, "force": bool(force)}, token=g["token"], timeout=15)
    _CACHE["rows"] = None
    if st != 200:
        raise GolemError(d.get("error") or f"{h['name']} did not answer.", st or 502, recording=bool(d.get("recording")))
    return {"ok": True}


def forget(gid):
    """Oublié ici, et retiré LÀ-BAS s'il répond : un jeton dont plus personne ne se sert ne reste pas valable."""
    with _LOCK:
        rows = _load()
        g = next((x for x in rows if x["id"] == gid), None)
        if g is None:
            raise GolemError("unknown golem", 404)
        _save([x for x in rows if x["id"] != gid])
    removed = False
    if g.get("token") and g.get("device"):
        _, addr = _reach(g.get("addrs") or [], g["token"], gid)
        removed = bool(addr) and call(f"http://{addr}", f"/api/auth/devices/{g['device']}", method="DELETE",
                                      token=g["token"], timeout=4)[0] == 200
    return {"ok": True, "removed_there": removed}


def act(path, body):
    """Le routage partagé par le bridge et la fenêtre sans bridge : (statut, réponse)."""
    b = body if isinstance(body, dict) else {}
    gid = str(b.get("id") or "")
    todo = {"add": lambda: add(b.get("address")), "pair": lambda: pair(gid, b.get("code")), "open": lambda: open_code(gid),
            "power": lambda: power(gid, b.get("action"), b.get("force")), "forget": lambda: forget(gid)}.get(path)
    if todo is None:
        return 404, {"error": "unknown action"}
    try:
        return 200, todo()
    except GolemError as e:
        return e.status, {"error": str(e), **e.extra}
