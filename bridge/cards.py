# SPDX-License-Identifier: GPL-3.0-or-later
"""Registre des cartes son (docs/gear-registry.md, É1-É3 — 2026-07-26).

Un fichier par carte RENCONTRÉE dans config/cards/<ID>.json : le descriptor décrit le
MATÉRIEL (canaux, MIDI, identité USB), l'input map config/inputmaps/ décrit l'USAGE (rôles).
Doctrine : sonder d'abord (le probe suffit à fonctionner), enrichir ensuite (labels,
phones, buffer sûr — champs facultatifs, jamais requis).

Identité stable = l'ID ALSA (« V276 », « iTwo »…) + le VID:PID USB. JAMAIS l'index
de carte : il change à chaque ré-énumération (vécu : la Volt est passée carte 3 → 1
dans la nuit du 25 au 26).
"""
import glob
import json
import os
import re
import sys

from . import config as C
from .golog import swallowed as _swallowed

CARDS_DIR = os.path.join(C.CONFIG_DIR, "cards")


def engine_card(now=None):
    """La carte que le Golem Engine tient, quand c'est LUI le moteur choisi — None sinon (REAPER : sa télémétrie fait
    foi). Sous Windows, REAPER ne tourne pas avec le moteur : sa télémétrie est vide ou périmée, et tout ce qui la lisait
    disait « pas de carte » alors que le moteur tenait la Volt (2026-11-24). `present` exige un statut FRAIS
    (presets/.engine-status.json, réécrit toutes les 2 s : même règle que ArdourEngine.talking), un moteur `running` et
    une vraie carte (pas le backend Dummy des bancs)."""
    import time
    try:
        from . import engines as _engines
        if _engines.current() != "ardour":
            return None
    except Exception:
        return None
    path = os.path.join(C.PRESETS_DIR, ".engine-status.json")
    try:
        fresh = ((now or time.time()) - os.stat(path).st_mtime) < 6.0
        with open(path, encoding="utf-8") as f:
            est = json.load(f) or {}
    except (OSError, ValueError):
        fresh, est = False, {}
    present = bool(fresh and est.get("running") and "Dummy" not in str(est.get("backend") or ""))

    def _int(k):
        try:
            return int(est[k])
        except (KeyError, TypeError, ValueError):
            return None
    sr, buf = _int("sample_rate"), _int("buffer")
    # aller-retour nominal : un buffer en entrée, un en sortie (sans la latence des convertisseurs)
    nominal = round(2000.0 * buf / sr, 1) if sr and buf else None
    # CE QUE LE PILOTE DÉCLARE (latency_in/out, échantillons, buffer compris — PortAudio, Pa_GetStreamInfo) : le panneau
    # d'une carte ASIO impose parfois son propre buffer. La Volt tournait à 512 quand golem demandait 256 et la page
    # affichait 10,7 ms au lieu de ~25 (2026-11-24). Absent (moteur d'avant g7, backend qui ne sait pas) : le nominal.
    lin, lout = _int("latency_in"), _int("latency_out")
    if sr and lin and lout and lin > 0 and lout > 0:
        latency, source = round(1000.0 * (lin + lout) / sr, 1), "driver"
    else:
        latency, source = nominal, "nominal"
    return {"present": present, "main_out": _int("main_out"), "inputs": _int("inputs"), "outputs": _int("outputs"), "sample_rate": sr, "buffer": buf,
            "latency_ms": latency, "latency_source": source, "nominal_ms": nominal}


def engine_driver_override(eng):
    """Le pilote garde-t-il la main sur le buffer, sous le Golem Engine ? Même règle que desktop_audio.driver_override
    (REAPER) : la latence DÉCLARÉE dépasse largement deux buffers demandés. {reported_ms, expected_ms, driver} ou None."""
    if not eng or not eng.get("present") or eng.get("latency_source") != "driver":
        return None
    lat, nominal = eng.get("latency_ms"), eng.get("nominal_ms")
    if not lat or not nominal or lat <= max(2 * nominal, nominal + 8):
        return None
    return {"reported_ms": lat, "expected_ms": nominal, "driver": None}


# ── Windows : quelles cartes ASIO sont BRANCHÉES (2026-11-29) ─────────────────
# La Volt débranchée, l'iTwo branchée : le moteur s'arrêtait sur « carte introuvable », et l'écran disait seulement
# « Plug it back in » — sous Windows, connected() ne connaissait que le pilote configuré, et la table des pilotes natifs
# (provision/desktop.KNOWN_USB_ASIO) deux cartes. La question est posée AU PILOTE : son init échoue quand son matériel
# est absent (bridge/asio_probe.py --present). Jamais un pilote GÉNÉRIQUE (ASIO4ALL répondrait pour n'importe quelle
# carte), jamais celui qu'un moteur tient (mono-client : l'ouvrir peut couper le son) — à l'appelant de l'exclure.

_ASIO_PRESENT = {}                 # nom du pilote -> (présent, instant de la mesure)
ASIO_PRESENT_TTL = 20.0


def asio_present(names, now=None):
    """{pilote: présent ?} pour ces pilotes ASIO, par une sonde groupée dans un processus à part (~100 ms par pilote),
    gardée ASIO_PRESENT_TTL secondes. Un pilote que la sonde n'a pas pu dire (processus mort) n'est pas présent."""
    import subprocess
    import time
    now = time.time() if now is None else now
    names = [n for n in dict.fromkeys(names) if n]
    todo = [n for n in names if now - _ASIO_PRESENT.get(n, (None, 0.0))[1] > ASIO_PRESENT_TTL]
    if todo and sys.platform == "win32":
        got = {}
        try:
            r = subprocess.run([sys.executable, "-m", "bridge.asio_probe", "--present", *todo], cwd=C.ROOT,
                               capture_output=True, text=True, timeout=5 + 2 * len(todo),
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in (r.stdout or "").splitlines():
                try:
                    d = json.loads(line)
                    got[d["driver"]] = bool(d.get("present"))
                except (ValueError, KeyError, TypeError):
                    continue
        except (OSError, subprocess.SubprocessError) as e:
            _swallowed(e)
        for n in todo:
            _ASIO_PRESENT[n] = (got.get(n, False), now)
    return {n: _ASIO_PRESENT.get(n, (False, now))[0] for n in names}


def asio_candidates(drivers, exclude=()):
    """Les pilotes ASIO NATIFS dont la carte est branchée, hors `exclude` (le pilote tenu par le moteur) :
    [{index, id, name}] — la forme de connected()."""
    from provision.desktop import is_generic_asio
    skip = {str(e).casefold() for e in exclude if e}
    names = [d for d in drivers if not is_generic_asio(d) and d.casefold() not in skip]
    here = asio_present(names)
    return [{"index": i + 1, "id": n, "name": n} for i, n in enumerate(n for n in names if here.get(n))]


# ── probe ALSA (lecture seule, sans dépendance) ──────────────────────────────

def connected():
    """Les cartes USB audio présentes : [{index, id, name}] — les chips internes
    (HDA Intel/NVidia) sont exclus, GoleM ne pilote que des interfaces USB."""
    out = []
    # UN BANC (tools/check-use.py, check-rig-materialize.py, 2026-10-27) : sa carte est VIRTUELLE (audio factice) et les
    # vraies cartes de la machine sont celles du rack d'à côté — le banc ne voit que la sienne, branchée, et ne propose
    # jamais de basculer REAPER sur le matériel du rack.
    bench = os.environ.get("GOLEM_BENCH_CARD")
    if bench:
        return [{"index": -1, "id": bench, "name": "golem bench (virtual card)"}]
    if sys.platform == "win32":
        from . import desktop_audio
        settings = desktop_audio.settings()
        actual = settings.get("actual") or {}
        name = settings.get("driver") or ""
        eng = engine_card()
        if eng is not None:                     # le Golem Engine ouvre le pilote ASIO de golem (Settings ▸ Audio)
            return [{"index": 0, "id": name, "name": name}] if name and eng["present"] else []
        opened = (actual.get("MODE", "").upper() == "ASIO" and
                  name.casefold() in (actual.get("IDENT_IN", "") + " " +
                                      actual.get("IDENT_OUT", "")).casefold())
        return [{"index": 0, "id": name, "name": name}] if name and opened else []
    if sys.platform == "darwin":
        # macOS (docs/platforms.md, M2) : la carte est le périphérique d'ENTRÉE Core Audio que
        # REAPER a OUVERT — comme le pilote ASIO sous Windows. Sans ça, /proc/asound/cards : aucune carte.
        # PLUS les interfaces branchées (2026-11-04) : comme les cartes USB-Audio sous Linux, elles sont
        # candidates (« Switch to ») — le micro et les haut-parleurs intégrés, Continuity, les périphériques
        # virtuels (Teams, agrégats) ne le sont pas.
        name = mac_opened_input()
        out = [{"index": 0, "id": name, "name": name}] if name else []
        out += [{"index": i + 1, "id": n, "name": n} for i, n in enumerate(mac_interfaces()) if n != name]
        return out
    try:
        txt = open("/proc/asound/cards").read()
    except OSError:
        return out
    for m in re.finditer(r"^\s*(\d+)\s+\[(\w+)\s*\]:\s*(.+?)\n\s+(.*)$", txt, re.M):
        idx, cid, drv, longname = int(m.group(1)), m.group(2), m.group(3), m.group(4)
        if "USB-Audio" not in drv:
            continue
        # cartes SON uniquement : un contrôleur MIDI USB (AKAI MPK…) est AUSSI en classe
        # USB-Audio mais SANS flux PCM — jamais une candidate. (Bug vécu 2026-07-26 : la
        # bannière proposait « Switch to » l'AKAI ; adopté = Reaper sur hw:II sans audio,
        # rig muet — récupéré par re-switch iTwo via la bannière inverse.)
        if not glob.glob(f"/proc/asound/card{idx}/pcm*"):
            continue
        out.append({"index": idx, "id": cid, "name": clean_name(longname.split(" at ")[0])})
    return out


def clean_name(name):
    """Le nom lisible d'une carte, tel qu'ALSA le compose : constructeur + produit. Certains firmwares
    mettent le constructeur dans les DEUX chaînes USB, et le longname devient « PreSonus PreSonus
    AudioBox iTwo » (vu sur l'iTwo, 2026-09-24). On ne garde qu'un mot de tête répété."""
    s = " ".join((name or "").split())
    return re.sub(r"^(\S+)( \1)+\b", r"\1", s)


def _stream_channels(idx):
    """(capture, playback) : le MAX de canaux annoncé par les altsets de stream0."""
    try:
        s = open(f"/proc/asound/card{idx}/stream0").read()
    except OSError:
        return 0, 0

    def chans(section):
        m = re.search(section + r":(.*?)(?:\n(?:Playback|Capture):|\Z)", s, re.S)
        if not m:
            return 0
        return max((int(x) for x in re.findall(r"Channels: (\d+)", m.group(1))), default=0)

    return chans("Capture"), chans("Playback")


MAC_INTERFACE_TRANSPORTS = ("usb", "thunderbolt", "firewire", "pci")


def mac_interfaces():
    """Les interfaces audio BRANCHÉES (Core Audio, avec au moins une entrée), par nom — inventaire caché 10 s."""
    from . import desktop_audio
    details = (desktop_audio.coreaudio_devices() or {}).get("details") or {}
    return [n for n, d in details.items()
            if d.get("transport") in MAC_INTERFACE_TRANSPORTS and d.get("inputs", 0) > 0]


def mac_opened_input():
    """Le périphérique d'entrée Core Audio configuré, s'il est OUVERT par REAPER (None sinon). Réglé
    sur « périphériques système par défaut » : le nom que REAPER rapporte (IDENT_IN) en tient lieu."""
    from . import desktop_audio
    actual = desktop_audio._public_actual() or {}
    if actual.get("MODE", "").replace(" ", "").casefold() != "coreaudio":
        return None
    # REAPER préfixe le nom (« CoreAudio Microphone MacBook Air », 2026-11-04) : la carte se clé sur le NOM du
    # périphérique, celui que l'utilisateur choisit — sinon la même carte avait deux clés (et deux patchs d'entrées)
    opened = (actual.get("IDENT_IN") or "").strip().removeprefix("CoreAudio ").strip()
    name = desktop_audio.configured_coreaudio_input()
    if name == desktop_audio.DEFAULT_DEVICE:
        return opened or None
    return name if opened and name.casefold() in opened.casefold() else None


def probe(cid):
    """Descriptor sondé d'une carte CONNECTÉE (par id ALSA). None si absente."""
    entry = next((c for c in connected() if c["id"] == cid), None)
    if entry is None:
        return None
    if sys.platform == "win32":
        from . import desktop_audio
        settings = desktop_audio.settings()
        active = cid == settings.get("driver")
        import time as _t
        return {"id": cid, "usb": "", "name": cid,
                "inputs": settings["input_last"] + 1 if active else 0,
                "outputs": settings["output_last"] + 1 if active else 0,
                "midi": {"in": False, "out": False},
                "seen": _t.strftime("%Y-%m-%d"), "probed": active}
    if sys.platform == "darwin":
        from . import desktop_audio
        actual = desktop_audio._public_actual() or {}
        import time as _t
        try:
            if cid != mac_opened_input():
                raise KeyError(cid)                # une candidate : ce que Core Audio en dit, pas le périphérique ouvert
            n_in, n_out = int(actual["INPUT_COUNT"]), int(actual["OUTPUT_COUNT"])
        except (KeyError, TypeError, ValueError):
            d = ((desktop_audio.coreaudio_devices() or {}).get("details") or {}).get(cid) or {}
            n_in, n_out = int(d.get("inputs") or 0), int(d.get("outputs") or 0)
        return {"id": cid, "usb": "", "name": cid, "inputs": n_in, "outputs": n_out,
                "midi": {"in": False, "out": False},
                "seen": _t.strftime("%Y-%m-%d"), "probed": bool(n_in or n_out)}
    idx = entry["index"]
    cin, cout = _stream_channels(idx)
    usbid = ""
    try:
        usbid = open(f"/proc/asound/card{idx}/usbid").read().strip()
    except OSError:
        pass
    midi = bool(glob.glob(f"/proc/asound/card{idx}/midi*"))
    import time as _t
    return {
        "id": cid, "usb": usbid, "name": entry["name"],
        "inputs": cin, "outputs": cout,
        "midi": {"in": midi, "out": midi},          # ALSA n'expose pas le sens : raffiné à l'usage
        "seen": _t.strftime("%Y-%m-%d"), "probed": True,
    }


# ── registre (config/cards/<ID>.json) ────────────────────────────────────────

def _path(cid):
    return os.path.join(CARDS_DIR, re.sub(r"[^\w-]", "_", cid) + ".json")


def known(cid):
    try:
        return json.load(open(_path(cid)))
    except Exception:
        return None


def usb_of(device):
    """La clé USB (« 2b5a:0023 ») d'une carte nommée dans la clé de N'IMPORTE quel système : `hw:<id>` -> le
    registre (config/cards/<id>.json), `asio:<pilote>` -> le pilote natif connu (provision/desktop.KNOWN_USB_ASIO).
    None si rien ne la relie à un appareil USB (un pilote générique, une carte inconnue)."""
    import re as _re
    d = str(device or "")
    if d.startswith("hw:"):
        cid = d[3:]
        for c in registry():
            if c.get("id") == cid and c.get("usb"):
                return str(c["usb"]).lower()
        # le registre est LOCAL (config/cards/, rempli par le probe Linux) : sous Windows il n'a pas la fiche de la carte
        # qu'un mode venu de Linux déclare. Repli : les identifiants ALSA mesurés (KNOWN_ALSA_USB)
        return KNOWN_ALSA_USB.get(cid.casefold())
    if d.startswith("asio:"):
        try:
            from provision.desktop import KNOWN_USB_ASIO
        except Exception:
            return None
        ident = KNOWN_USB_ASIO.get(d[5:].casefold())
        m = _re.search(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", ident or "")
        return f"{m.group(1).lower()}:{m.group(2).lower()}" if m else None
    if d.startswith("coreaudio:"):
        return _mac_usb_of(d[len("coreaudio:"):])
    return None


# ── macOS : le nom Core Audio ne porte pas la clé USB — system_profiler, si (2026-10-10) ──────────────
# ⚠ NON VÉRIFIÉ SUR UN MAC. Écrit sous Windows, testé sur des sorties FABRIQUÉES : la forme de system_profiler
# change selon la version de macOS (SPUSBDataType avant Sonoma, SPUSBHostDataType après, des noms de champs
# différents). D'où une lecture par la FORME (un champ « vendor…id » et un « product…id » dans le même objet)
# plutôt que par un nom figé. À lancer sur une vraie machine avant de s'y fier : `python -c "from bridge import
# cards; print(cards._mac_usb_devices())"` doit lister la Volt avec 2b5a:0023.
_MAC_USB_CACHE = {"at": 0.0, "val": None}


# L'IDENTIFIANT ALSA -> LA CLÉ USB des cartes mesurées (2026-11-24) — le pendant Linux de provision/desktop.KNOWN_USB_ASIO.
# Le mode « Home » du mainteneur déclare `hw:V276` (fait sous Linux) ; sous Windows, sans fiche locale, rien ne disait
# que c'était la Volt branchée en ASIO : le Designer préparait les lanes sur le câblage Linux (Guitar 1, Voice 2) alors
# que la carte branchée a Voice en 1 et Guitar en 2 — onglets « Voice IN 2 / Guitar IN 1 », patch guitare sur IN 1.
# Une entrée par carte MESURÉE (lsusb + /proc/asound/cards), jamais devinée depuis un nom.
KNOWN_ALSA_USB = {"v276": "2b5a:0023"}                 # Universal Audio Volt 276 (rack de dev, 2026-07)


def _hexid(v):
    """« 0x2b5a », « 0x2b5a  (Universal Audio) » ou l'entier 11098 -> « 2b5a ». Une chaîne sans 0x n'est pas devinée."""
    if isinstance(v, int) and not isinstance(v, bool):
        return f"{v:04x}" if 0 <= v <= 0xFFFF else None
    m = re.search(r"0x([0-9a-fA-F]{1,4})(?![0-9a-fA-F])", str(v or ""))
    return m.group(1).lower().zfill(4) if m else None


def _walk_usb(node, out):
    if isinstance(node, dict):
        vid = next((v for k, v in node.items() if re.search(r"vendor.?id", k, re.I)), None)
        pid = next((v for k, v in node.items() if re.search(r"product.?id", k, re.I)), None)
        name = node.get("_name") or next((v for k, v in node.items() if re.search(r"product.?name|device.?name", k, re.I)), None)
        if vid and pid and name and _hexid(vid) and _hexid(pid):
            out.append((str(name), f"{_hexid(vid)}:{_hexid(pid)}"))
        for v in node.values():
            _walk_usb(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_usb(v, out)
    return out


def _mac_usb_devices():
    """[(nom, « vvvv:pppp »)] des appareils USB d'un Mac. Caché 60 s (system_profiler coûte ~1 s)."""
    import subprocess
    import time as _t
    if sys.platform != "darwin":
        return []
    if _MAC_USB_CACHE["val"] is not None and _t.time() - _MAC_USB_CACHE["at"] < 60:
        return list(_MAC_USB_CACHE["val"])
    found = []
    for dtype in ("SPUSBDataType", "SPUSBHostDataType"):
        try:
            out = subprocess.run(["system_profiler", dtype, "-json"], capture_output=True, text=True, timeout=15).stdout
            found += _walk_usb(json.loads(out or "{}"), [])
        except Exception as e:
            _swallowed(e, f"system_profiler {dtype}")
    _MAC_USB_CACHE.update(at=_t.time(), val=found)
    return list(found)


def _mac_usb_of(name):
    """La clé USB d'un périphérique Core Audio par son NOM (« Volt 276 » <-> « Volt 276 » ou « Universal Audio Volt
    276 »). Réglé sur « périphériques système par défaut », le nom vient de ce que REAPER a ouvert. Une seule
    correspondance, sinon None : on ne devine pas entre deux appareils."""
    from . import desktop_audio
    if name == desktop_audio.DEFAULT_DEVICE:
        name = mac_opened_input() or ""
    n = str(name or "").strip().casefold()
    if not n:
        return None
    hits = {usb for dev, usb in _mac_usb_devices() if n in dev.casefold() or dev.casefold() in n}
    return hits.pop() if len(hits) == 1 else None


def same_card(a, b):
    """Deux noms pour le MÊME appareil ? `hw:V276` (Linux) et `asio:Universal Audio Volt` (Windows) le sont : la
    clé USB est la passerelle (docs/returns.md, « l'identité d'une carte reste par système »)."""
    if not a or not b:
        return False
    if a == b:
        return True
    ua, ub = usb_of(a), usb_of(b)
    return bool(ua) and ua == ub


def registry():
    out = []
    for p in sorted(glob.glob(os.path.join(CARDS_DIR, "*.json"))):
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if d.get("name"):
            d["name"] = clean_name(d["name"])        # les fiches écrites avant le nettoyage du nom
        out.append(d)
    return out


def declare(cid, name=None, inputs=2, outputs=2):
    """Une carte DÉCLARÉE À LA MAIN, jamais branchée (2026-09-09 : « créer un preset pour jouer en
    répète avec la carte du batteur »). Entre au registre avec `declared: True`, `probed: False` ;
    le jour où elle est branchée, `remember` pose par-dessus ce que le probe mesure."""
    import re as _re
    cid = _re.sub(r"[^A-Za-z0-9_-]+", "-", str(cid or "")).strip("-")[:32]
    if not cid:
        raise ValueError("card id required")
    n_in, n_out = max(1, min(64, int(inputs or 2))), max(0, min(64, int(outputs or 2)))
    old = known(cid) or {}
    if old.get("probed"):
        raise ValueError(f"{cid} is already known (probed) — nothing to declare")
    d = {**old, "id": cid, "name": (name or cid).strip()[:60], "inputs": n_in, "outputs": n_out,
         "midi": old.get("midi") or {"in": False, "out": False}, "declared": True, "probed": False,
         "seen": old.get("seen") or _today()}
    os.makedirs(CARDS_DIR, exist_ok=True)
    _wja(_path(cid), d, indent=1)
    return d


def _today():
    import time
    return time.strftime("%Y-%m-%d")


def _merge_declared(cid, d):
    """Une carte DÉCLARÉE à la main (« XR18 », 18 entrées) que l'on branche pour de vrai s'annonce sous
    son nom ALSA (« X18XR18 ») : sans ceci, deux cartes au registre et le patch préparé sur la mauvaise
    (2026-09-09). Si UNE SEULE carte déclarée a le même nombre d'entrées, elle est fusionnée :
    son patch d'entrées est renommé, les modes qui la déclaraient pointent la carte sondée, son
    descripteur disparaît. Rend l'id fusionné, ou None."""
    cands = [c for c in registry() if c.get("declared") and not c.get("probed")
             and c.get("id") != cid and int(c.get("inputs") or 0) == int(d.get("inputs") or 0)]
    if len(cands) != 1:
        return None
    decl = cands[0]
    from . import inputmap, modes
    src, dst = inputmap._path(f"hw:{decl['id']}"), inputmap._path(f"hw:{cid}")
    if os.path.exists(src) and not os.path.exists(dst):
        os.replace(src, dst)
        try:
            m = json.load(open(dst)); m["card"] = f"hw:{cid}"
            _wja(dst, m, indent=1)
        except Exception as _e:
            _swallowed(_e)
    for p in glob.glob(os.path.join(modes.LOCAL_DIR, "*.json")):
        try:
            m = json.load(open(p))
        except Exception:
            continue
        if m.get("card") == f"hw:{decl['id']}":
            m["card"] = f"hw:{cid}"
            _wja(p, m, indent=1)
    try:
        os.remove(_path(decl["id"]))
    except OSError:
        pass
    d["alias"] = decl.get("name") or decl["id"]
    d["merged_from"] = decl["id"]
    return decl["id"]


def remember(cid):
    """Sonde la carte et l'inscrit au registre. Les champs ENRICHIS d'un descriptor
    existant (labels, phones, buffer_safe…) sont CONSERVÉS — le probe ne rafraîchit
    que ce qu'il sait mesurer."""
    d = probe(cid)
    if d is None:
        return None
    old = known(cid) or {}
    if not old:
        _merge_declared(cid, d)                          # une carte déclarée à la main qui arrive pour de vrai
    merged = {**old, **d}
    for k in ("phones", "labels", "buffer_safe"):
        if k in old:
            merged[k] = old[k]
    os.makedirs(CARDS_DIR, exist_ok=True)
    _wja(_path(cid), merged, indent=1)
    return merged


# ── LA FACE DE LA CARTE ET LA PAIRE DE RETOUR (2026-12-31, docs/gear-registry.md §1) ─────────────────────────────────
# Un XR18 a 18 canaux USB dans chaque sens, mais ses prises de sortie (AUX, MAIN, PHONES) sont mixées par LUI : les 18
# « sorties » que golem dessinait n'existent pas. library/catalog/card-panels.json décrit les vraies prises, par clé USB.
# Un canal du XR18 écoute SA PRISE OU l'USB, jamais les deux : golem qui revient sur 1/2 est muet dès qu'une guitare est
# branchée en 1. Il revient donc sur une paire choisie (`main_out` du descripteur, 17-18 par défaut).
PANELS_PATH = os.path.join(C.ROOT, "library", "catalog", "card-panels.json")


def panel(cid):
    """Les vraies prises de la carte (card-panels.json), ou None : l'écran dessine alors ses canaux."""
    usb = (known(cid) or {}).get("usb") if cid else None
    if not usb:
        return None
    try:
        with open(PANELS_PATH, encoding="utf-8") as f:
            return (json.load(f).get("panels") or {}).get(usb)
    except (OSError, ValueError) as e:
        _swallowed(e)
        return None


def main_out(cid):
    """La paire où golem revient sur cette carte : « 17-18 ». « 1-2 » pour toute carte sans face décrite."""
    ret = (panel(cid) or {}).get("returns") or {}
    want = (known(cid) or {}).get("main_out") if cid else None
    return want if want in (ret.get("options") or []) else ret.get("default") or "1-2"


def set_main_out(cid, pair):
    """Écrit le choix dans le descripteur (gardé par remember). ValueError : paire que cette carte n'offre pas."""
    opts = ((panel(cid) or {}).get("returns") or {}).get("options") or []
    if pair not in opts:
        raise ValueError(f"this card has no return pair {pair!r}")
    _wja(_path(cid), {**known(cid), "main_out": pair}, indent=1)


def midi_out_port(cid):
    """Nom du port MIDI OUT ALSA de la carte (pour io.json.midi_out — la Whammy).
    Convention ALSA : « <nom carte> MIDI 1 » ; vérifié à l'adoption via /proc."""
    entry = next((c for c in connected() if c["id"] == cid), None)
    if entry is None:
        return None
    if not glob.glob(f"/proc/asound/card{entry['index']}/midi*"):
        return None
    return f"{entry['name']} MIDI 1"


# ── LES PÉRIPHÉRIQUES USB PRÉSENTS, hors Linux (2026-10-05) ────────────────────────────────────
# Sous Windows, REAPER ouvre un PILOTE ASIO, pas une carte : la Volt 276 jouait derrière ASIO4ALL et le
# battement la disait « non branchée » (golem.fm : « pas d'interface audio »). Une carte du registre porte
# son identifiant USB (`usb`: "2b5a:0023") : elle est BRANCHÉE si ce périphérique est présent, quel que
# soit le pilote qui l'ouvre. Interrogé au plus une fois par minute (PowerShell coûte ~1 s).
_usb_cache = {"t": 0.0, "ids": set()}


def present_usb_ids():
    """{'vvvv:pppp'} des périphériques USB présents (Windows : PnP ; macOS : system_profiler, `_mac_usb_devices`).
    Linux : ensemble vide (la carte s'y lit dans /proc/asound)."""
    import subprocess, time
    if sys.platform == "darwin":
        return {usb for _name, usb in _mac_usb_devices()}
    if sys.platform != "win32":
        return set()
    if time.time() - _usb_cache["t"] < 60:
        return set(_usb_cache["ids"])
    ids = set()
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                              "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB*VID_*' } "
                              "| ForEach-Object { $_.InstanceId }"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                             creationflags=0x08000000).stdout
        for m in re.finditer(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", out):
            ids.add(f"{m.group(1).lower()}:{m.group(2).lower()}")
    except Exception as e:
        _swallowed(e, "énumération USB")
        return set(_usb_cache["ids"])
    _usb_cache.update(t=time.time(), ids=ids)
    return set(ids)


def _wja(path, data, indent=1):
    """tmp + fsync + replace (audit 2026-10-15) — import tardif : store importe ce module."""
    from .store import _write_json_atomic
    _write_json_atomic(path, data, indent=indent)
