# SPDX-License-Identifier: GPL-3.0-or-later
"""L'ÉTAGE DE SORTIE — un rack par destination : EQ de salle, comp, limiteur, réverbe et delay (docs/output-stage.md).

Le mixer (mixer.py) dose chaque source ; ce module porte ce qui se passe APRÈS la somme, avant la carte, et les deux
effets partagés nourris par des envois. Cinq unités, toujours là, allumées ou non — jamais montrées comme des pédales,
même si ce sont des golem-fx qui jouent derrière :

    trims -> somme (sources + retours AUX) -> mono (momentané) -> EQ de salle -> comp -> limiteur -> carte

── OÙ VIT QUOI ─────────────────────────────────────────────────────────────────────────────────────────────────────
- L'état du rack : config/mixer.json, clé « racks », PAR CARTE (`usb`) ET PAIRE DE SORTIE (« 2b5a:0023:1-2 ») — état du
  rig, jamais dans un preset, jamais par morceau (§8). La Volt à la maison et le XR18 en répète gardent chacun le leur.
- Les envois vers les AUX : config/mixer.json, à côté du trim de la source (`levels.<src>.sends`), POST-trim (§6).
- Les presets d'usine : library/output-presets.json (contenu du dépôt). Les tiens : config/output-presets.json (état
  local, .gitignore), jamais synchronisés avec golem.fm pour l'instant (§7).
- Dim, Mono, Mute all : MOMENTANÉS, jamais écrits (§11) — ils meurent avec le bridge.

── CE QUE LE MOTEUR REÇOIT ─────────────────────────────────────────────────────────────────────────────────────────
`payload()` traduit les commandes musicales (Low cut, Tilt, Boom…) en paramètres golem-fx DÉJÀ NORMALISÉS (le manifeste
library/catalog/golem-fx-plugins.json donne les plages) : le moteur n'a rien à calculer, il pose. La même charge part
dans `mixer_apply` (à chaud) et dans presets/.output-stage.json, que golem_rig relit à chaque matérialisation.
"""
import json
import os
import re
import time

from . import config as C
from .golog import get

log = get("outstage")

FACTORY_FILE = os.path.join(C.ROOT, "library", "output-presets.json")
MINE_FILE = os.path.join(C.CONFIG_DIR, "output-presets.json")
DERIVED_FILE = os.path.join(C.PRESETS_DIR, ".output-stage.json")
BUS_TELEMETRY = os.path.join(C.PRESETS_DIR, ".bus.json")
MANIFEST = os.path.join(C.ROOT, "library", "catalog", "golem-fx-plugins.json")

UNITS = ("eq", "comp", "lim", "reverb", "delay")
INSERTS = ("eq", "comp", "lim")
AUX = ("reverb", "delay")
LABELS = {"eq": "Room EQ", "comp": "Comp", "lim": "Limiter", "reverb": "Reverb", "delay": "Delay"}
CRATES = {"eq": "gfx-eq", "comp": "gfx-comp", "lim": "gfx-limiter", "reverb": "gfx-reverb", "delay": "gfx-delay"}
DEFAULT_PRESET = {"eq": "flat", "comp": "gentle-glue", "lim": "standard", "reverb": "room", "delay": "slap"}
DEFAULT_ON = {"eq": False, "comp": False, "lim": True, "reverb": False, "delay": False}

# Les commandes d'une unité — trois ou quatre choses à comprendre, pas un égaliseur (§4). `options` = valeurs posées,
# `labels` = ce que l'écran affiche. Un flottant porte sa plage ; `auto` = la valeur « auto » est permise.
CONTROLS = {
    "eq": [
        {"id": "low_cut", "label": "Low cut", "kind": "enum", "options": ["off", "60", "80", "120"],
         "labels": ["Off", "60", "80", "120"]},
        {"id": "tilt", "label": "Tilt", "kind": "float", "min": -6, "max": 6, "step": 0.5, "unit": "dB",
         "hint": ["darker", "brighter"]},
        {"id": "boom", "label": "Boom", "kind": "float", "min": -9, "max": 0, "step": 0.5, "unit": "dB"},
    ],
    "comp": [
        {"id": "amount", "label": "Amount", "kind": "float", "min": 0, "max": 6, "step": 0.5, "unit": "dB"},
        {"id": "speed", "label": "Speed", "kind": "enum", "options": ["slow", "medium", "fast"],
         "labels": ["Slow", "Medium", "Fast"]},
        {"id": "makeup", "label": "Makeup", "kind": "float", "min": 0, "max": 6, "step": 0.5, "unit": "dB", "auto": True},
    ],
    "lim": [
        {"id": "ceiling", "label": "Ceiling", "kind": "enum", "options": [-1, -3, -6], "labels": ["−1", "−3", "−6 dB"]},
    ],
    "reverb": [
        {"id": "character", "label": "Character", "kind": "enum",
         "options": ["ambience", "room", "studio", "hall", "plate", "spring"],
         "labels": ["Ambience", "Room", "Studio", "Hall", "Plate", "Spring"]},
        {"id": "decay", "label": "Decay", "kind": "float", "min": 0.3, "max": 6, "step": 0.1, "unit": "s"},
        {"id": "predelay", "label": "Pre-delay", "kind": "float", "min": 0, "max": 100, "step": 5, "unit": "ms"},
        {"id": "tone", "label": "Tone", "kind": "float", "min": 0, "max": 100, "step": 5, "unit": "",
         "hint": ["dark", "bright"]},
        {"id": "return", "label": "Return", "kind": "float", "min": -60, "max": 6, "step": 0.5, "unit": "dB"},
    ],
    "delay": [
        {"id": "time", "label": "Time", "kind": "enum", "options": ["slap", "doubler", "1/4", "1/8.", "1/8"],
         "labels": ["Slap", "Doubler", "1/4", "1/8 ·", "1/8"]},
        {"id": "repeats", "label": "Repeats", "kind": "float", "min": 0, "max": 90, "step": 5, "unit": "%"},
        {"id": "tone", "label": "Tone", "kind": "float", "min": 0, "max": 100, "step": 5, "unit": "",
         "hint": ["dark", "bright"]},
        {"id": "pingpong", "label": "Ping-pong", "kind": "bool"},
        {"id": "duck", "label": "Ducking", "kind": "float", "min": 0, "max": 12, "step": 1, "unit": "dB"},
        {"id": "tape", "label": "Tape", "kind": "bool"},
        {"id": "return", "label": "Return", "kind": "float", "min": -60, "max": 6, "step": 0.5, "unit": "dB"},
    ],
}

# Envois par défaut (§6) : les lanes un peu de réverbe et de delay, la batterie un soupçon de réverbe, le reste sec —
# le BACKING porte son propre espace (sec par défaut, son envoi peut monter), le CLIC n'a JAMAIS d'envoi.
SEND_MIN = -60.0
SEND_MAX = 0.0
NEVER_SENT = ("click",)


def default_send(source, aux):
    if source in NEVER_SENT:
        return None
    if re.fullmatch(r"in\d+", str(source)):
        return -12.0 if aux == "reverb" else -18.0
    if source in ("drums", "std-drums") and aux == "reverb":
        return -20.0
    return SEND_MIN


# ── live (momentané, jamais écrit) ─────────────────────────────────────────────────────────────────────────────────
LIVE = {"dim": False, "mono": False, "mute_all": False}
DIM_DB = -20.0


def set_live(**kw):
    for k in ("dim", "mono", "mute_all"):
        if kw.get(k) is not None:
            LIVE[k] = bool(kw[k])
    return dict(LIVE)


# ── fichiers ───────────────────────────────────────────────────────────────────────────────────────────────────────
_json_cache = {}


def _read_json(path):
    # LA DATE À LA NANOSECONDE ET LA TAILLE (2026-11-30) : sous Windows deux écritures rapprochées gardaient la même
    # date de modification, et le cache rendait l'ancien contenu (CI de nuit, windows-2025, test de la télémétrie)
    try:
        st = os.stat(path)
    except OSError:
        return None
    mt = (st.st_mtime_ns, st.st_size)
    c = _json_cache.get(path)
    if c and c[0] == mt:
        return c[1]
    try:
        with open(path, encoding="utf8") as fh:
            data = json.load(fh)
    except Exception as e:
        log.warning("%s illisible : %s" % (os.path.basename(path), e))
        return None
    _json_cache[path] = (mt, data)
    return data


def _write_json(path, data):
    from . import store
    store._write_json_atomic(path, data, indent=1, newline=True)
    _json_cache.pop(path, None)


def factory_presets(unit):
    return list((_read_json(FACTORY_FILE) or {}).get(unit) or [])


def my_presets(unit):
    if unit == "lim":                                   # une sécurité, pas un son (§7)
        return []
    return list((_read_json(MINE_FILE) or {}).get(unit) or [])


def find_preset(unit, pid):
    for p in factory_presets(unit) + my_presets(unit):
        if p.get("id") == pid:
            return p
    return None


# ── valeurs ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _ctl(unit, cid):
    return next((c for c in CONTROLS[unit] if c["id"] == cid), None)


def clean_value(unit, cid, val):
    """Une valeur de commande ramenée dans son domaine, ou KeyError/ValueError si elle n'a pas de sens."""
    c = _ctl(unit, cid)
    if not c:
        raise KeyError("%s has no control %r" % (unit, cid))
    k = c["kind"]
    if k == "enum":
        for o in c["options"]:
            if str(o) == str(val):
                return o
        raise ValueError("%s.%s: %r is not one of %s" % (unit, cid, val, c["options"]))
    if k == "bool":
        return bool(val)
    if c.get("auto") and val == "auto":
        return "auto"
    v = float(val)
    v = max(c["min"], min(c["max"], v))
    st = c.get("step") or 0
    if st:
        v = round(round(v / st) * st, 3)
    return v


def _defaults(unit):
    p = find_preset(unit, DEFAULT_PRESET[unit]) or {}
    return dict(p.get("v") or {})


def _merged_values(unit, v):
    out = _defaults(unit)
    for c in CONTROLS[unit]:
        if c["id"] not in out:
            out[c["id"]] = c["options"][0] if c["kind"] == "enum" else (False if c["kind"] == "bool" else c.get("min", 0))
    for k, val in (v or {}).items():
        try:
            out[k] = clean_value(unit, k, val)
        except (KeyError, ValueError, TypeError):
            pass
    return out


# ── destinations ───────────────────────────────────────────────────────────────────────────────────────────────────
CONSOLE_NAMES = re.compile(r"\b(XR1[268]|X32|X ?Air|M32|MR1[28]|Wing)\b", re.I)


def _card():
    from . import inputmap
    return (inputmap.current() or {}).get("card")


def is_console(card=None):
    """Classe 3 (docs/mixer.md §5) : une table numérique. Déclarée (`console: true` au registre), sinon reconnue par
    son nom — le XR18 et ses cousins. Une carte ordinaire n'en est jamais une."""
    from . import cards
    card = card if card is not None else _card()
    cid = str(card or "")
    cid = cid[3:] if cid.startswith("hw:") else cid
    rec = cards.known(cid) if cid else None
    if rec and "console" in rec:
        return bool(rec["console"])
    name = " ".join(str(x) for x in (cid, (rec or {}).get("name") or ""))
    return bool(CONSOLE_NAMES.search(name))


def card_key(card=None):
    from . import cards
    card = card if card is not None else _card()
    try:
        usb = cards.usb_of(card)
    except Exception:
        usb = None
    return str(usb or card or "default")


def destinations():
    """Les paires stéréo du patch de sortie : une destination = un rack. Une sortie mono (« 1 ») n'en a pas en v1."""
    from . import inputmap
    imap = inputmap.current() or {}
    ck = card_key(imap.get("card"))
    console = is_console(imap.get("card"))
    out = []
    for o in imap.get("outputs") or []:
        ch = str(o.get("ch") or "")
        if not re.fullmatch(r"\d+-\d+", ch):
            continue
        out.append({"pair": ch, "key": "%s:%s" % (ck, ch), "label": "OUT %s" % ch,
                    "role": o.get("label") or o.get("role") or "", "console": console})
    return out


# ── état ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _mixer_file():
    from . import mixer
    return mixer


def _racks():
    return dict(_mixer_file()._load().get("racks") or {})


def unit_state(key, unit, console=False):
    """L'état complet d'une unité : on, preset, valeurs (défauts complétés), modifié, disponible."""
    raw = (_racks().get(key) or {}).get(unit) or {}
    pid = raw.get("preset") if raw else DEFAULT_PRESET[unit]
    v = _merged_values(unit, raw.get("v") if raw else _defaults(unit))
    p = find_preset(unit, pid) if pid else None
    modified = bool(p) and _merged_values(unit, p.get("v")) != v
    available = not (console and unit != "lim")        # classe 3 : la table fait mieux, seul le garde-fou reste (§10)
    on = True if unit == "lim" else bool(raw.get("on", DEFAULT_ON[unit]))
    return {"unit": unit, "on": on and available, "preset": pid if p else None,
            "preset_name": (p or {}).get("name"), "v": v, "modified": modified,
            "available": available, "locked": unit == "lim"}


def rack(key, console=False):
    return {u: unit_state(key, u, console) for u in UNITS}


def _save_rack_unit(key, unit, st):
    mixer = _mixer_file()
    data = dict(mixer._load())
    racks = dict(data.get("racks") or {})
    r = dict(racks.get(key) or {})
    r[unit] = {"on": bool(st["on"]), "preset": st.get("preset"), "v": st["v"]}
    racks[key] = r
    data["racks"] = racks
    mixer._save_all(data)


def dest_by_key(key):
    for d in destinations():
        if d["key"] == key:
            return d
    return None


def set_unit(key, unit, on=None, preset=None, values=None):
    """Allume/éteint une unité, lui donne un preset, ou bouge une commande. Rend l'état de l'unité."""
    if unit not in UNITS:
        raise KeyError("unknown unit %r" % unit)
    d = dest_by_key(key)
    console = bool(d and d["console"])
    if console and unit != "lim":
        raise ValueError("a console mixes better: only the limiter guards its outputs")
    cur = unit_state(key, unit, console)
    st = {"on": cur["on"], "preset": cur["preset"], "v": dict(cur["v"])}
    if on is not None:
        if unit == "lim" and not on:
            raise ValueError("the limiter is always on")
        st["on"] = bool(on)
    if preset is not None:
        p = find_preset(unit, preset)
        if not p:
            raise KeyError("unknown preset %r for %s" % (preset, unit))
        st["preset"] = p["id"]
        st["v"] = _merged_values(unit, p.get("v"))
    for k, val in (values or {}).items():
        st["v"][k] = clean_value(unit, k, val)
    _save_rack_unit(key, unit, st)
    push()
    return unit_state(key, unit, console)


# ── presets à soi ──────────────────────────────────────────────────────────────────────────────────────────────────
def _slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")
    return s or "preset"


def save_preset(unit, name, values):
    """« ＋ Save as… » : nomme les valeurs courantes. Un nom déjà pris parmi les tiens est remplacé."""
    if unit == "lim":
        raise ValueError("the limiter is a safety, not a sound: no presets of your own")
    name = str(name or "").strip()[:40]
    if not name:
        raise ValueError("a preset needs a name")
    mine = dict(_read_json(MINE_FILE) or {})
    lst = [p for p in (mine.get(unit) or []) if p.get("name", "").casefold() != name.casefold()]
    pid = "mine:" + _slug(name)
    ids = {p.get("id") for p in lst}
    n = 2
    while pid in ids:
        pid = "mine:%s-%d" % (_slug(name), n)
        n += 1
    p = {"id": pid, "name": name, "v": _merged_values(unit, values)}
    lst.append(p)
    mine[unit] = lst
    mine["v"] = 1
    _write_json(MINE_FILE, mine)
    return p


def rename_preset(unit, pid, name):
    name = str(name or "").strip()[:40]
    if not name:
        raise ValueError("a preset needs a name")
    mine = dict(_read_json(MINE_FILE) or {})
    for p in mine.get(unit) or []:
        if p.get("id") == pid:
            p["name"] = name
            _write_json(MINE_FILE, mine)
            return p
    raise KeyError("no preset %r of your own" % pid)


def delete_preset(unit, pid):
    mine = dict(_read_json(MINE_FILE) or {})
    lst = mine.get(unit) or []
    keep = [p for p in lst if p.get("id") != pid]
    if len(keep) == len(lst):
        raise KeyError("no preset %r of your own" % pid)
    mine[unit] = keep
    _write_json(MINE_FILE, mine)
    # une unité qui le portait garde ses valeurs : elle n'a simplement plus de nom de preset
    return True


# ── envois ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def sends_of(source, levels=None):
    from . import mixer
    lv = (levels if levels is not None else mixer.levels()).get(source) or {}
    s = lv.get("sends") or {}
    out = {}
    for a in AUX:
        dflt = default_send(source, a)
        if dflt is None:
            continue
        out[a] = float(s[a]) if s.get(a) is not None else dflt
    return out


def set_send(source, aux, db):
    if aux not in AUX:
        raise KeyError("unknown aux %r" % aux)
    if source in NEVER_SENT:
        raise ValueError("the click stays dry, always")
    mixer = _mixer_file()
    data = dict(mixer._load())
    lv = dict(data.get("levels") or {})
    cur = dict(lv.get(source) or {})
    s = dict(cur.get("sends") or {})
    s[aux] = round(max(SEND_MIN, min(SEND_MAX, float(db))), 1)
    cur["sends"] = s
    lv[source] = cur
    data["levels"] = lv
    mixer._save_all(data)
    push()
    return sends_of(source)


# ── vers le moteur ─────────────────────────────────────────────────────────────────────────────────────────────────
def _manifest():
    m = _read_json(MANIFEST) or {}
    out = {}
    for cid, p in (m.get("plugins") or {}).items():
        if p.get("crate") in CRATES.values():
            out[p["crate"]] = {**p, "class_id": cid}           # la clé = l'identifiant VST3 (le Golem Engine charge par lui)
    return out


def _norm(crate, values):
    """{nom de paramètre: valeur en unités du plugin} -> {nom: normalisé 0..1}, par les plages du manifeste
    (flottants linéaires, énumérés par rang, booléens 0/1 — docs/golem-fx-reaper.md §2)."""
    spec = ((_manifest().get(crate) or {}).get("params")) or {}
    out = {}
    for name, v in values.items():
        sp = spec.get(name)
        if not sp:
            log.warning("%s : paramètre %r absent du manifeste — ignoré" % (crate, name))
            continue
        lo, hi = float(sp.get("min", 0)), float(sp.get("max", 1))
        if sp.get("kind") == "bool":
            n = 1.0 if v else 0.0
        elif sp.get("kind") == "enum":
            cnt = int(sp.get("n") or (hi - lo + 1))
            n = (float(v) - lo) / max(1, cnt - 1)
        else:
            n = (max(lo, min(hi, float(v))) - lo) / ((hi - lo) or 1)
        out[name] = round(max(0.0, min(1.0, n)), 6)
    return out


def _tone_hz(tone, lo, hi):
    return round(lo * (hi / lo) ** (max(0.0, min(100.0, float(tone))) / 100.0))


REVERB_CHAR = {   # character -> (Algorithm, Era, Early Reflections %, Size m)
    "ambience": (5, 0, 80, 8), "room": (2, 0, 60, 12), "studio": (3, 0, 40, 15),
    "hall": (0, 0, 30, 35), "plate": (1, 0, 10, 20), "spring": (6, 2, 20, 10)}
DELAY_TIME = {"1/4": 1, "1/8.": 2, "1/8": 3}            # rang dans « Time » de gfx-delay ; le plugin suit le tempo hôte
DELAY_FREE_MS = {"slap": 95, "doubler": 28}
COMP_SPEED = {"slow": (30, 400, True), "medium": (15, 200, True), "fast": (5, 80, False)}


def plugin_values(unit, v):
    """Les commandes musicales -> les paramètres golem-fx (unités du plugin). Tout ce qui n'est pas une commande est
    posé NEUTRE : rien de dynamique sur l'EQ, pas d'anticipation sur le limiteur, AUX 100 % mouillés (Kill Dry)."""
    if unit == "eq":
        lc = v.get("low_cut", "off")
        return {"Low Cut": 10 if lc == "off" else float(lc), "Low Cut Slope": 0, "Tilt": v.get("tilt", 0),
                "Lows": v.get("boom", 0), "Low Freq": 150, "Mid Gain": 0, "Mid 2 Gain": 0, "Highs": 0, "Air": 0,
                "High Cut": 22000, "Output": 0, "Auto Gain": False, "De-harsh Range": 0, "De-harsh Threshold": 0}
    if unit == "comp":
        a = float(v.get("amount", 2))
        att, rel, auto = COMP_SPEED.get(v.get("speed"), COMP_SPEED["slow"])
        mk = v.get("makeup", "auto")
        makeup = round(a * 0.6 * 2) / 2 if mk == "auto" else float(mk)
        return {"Threshold": -8 - 3 * a, "Ratio": 2, "Knee": 6, "Attack": att, "Release": rel, "Auto Release": auto,
                "Makeup": makeup, "Character": 1, "Mix": 100, "Stereo Link": 100, "Range": 60, "Drive": 0,
                "Sidechain Low Cut": 100, "Sidechain Listen": False}
    if unit == "lim":
        return {"Threshold": float(v.get("ceiling", -1)), "Release": 80, "Auto Release": True, "Lookahead": 0,
                "True Peak": False, "Stereo Link": 100, "Style": 0, "Clip Softness": 0, "Input Gain": 0}
    if unit == "reverb":
        algo, era, early, size = REVERB_CHAR.get(v.get("character"), REVERB_CHAR["room"])
        return {"Algorithm": algo, "Era": era, "Early Reflections": early, "Size": size,
                "Decay": v.get("decay", 1.2), "Predelay": v.get("predelay", 0),
                "High Cut": _tone_hz(v.get("tone", 50), 2000, 12000), "Low Cut": 200,
                "Mix": 100, "Kill Dry": True, "Dry": -60, "Trails": True, "Bypass": False, "Freeze": 0,
                "Shimmer": 0, "Ducking": 0, "Swell": 0, "Drive": 0, "Sync": 0}
    if unit == "delay":
        t = v.get("time", "slap")
        tape = bool(v.get("tape"))
        out = {"Time": DELAY_TIME.get(t, 9), "Time (free)": DELAY_FREE_MS.get(t, 375),
               "Feedback": v.get("repeats", 20), "High Cut": _tone_hz(v.get("tone", 50), 1500, 12000), "Low Cut": 150,
               "Mix": 100, "Kill Dry": True, "Stereo": 2 if v.get("pingpong") else 1, "Ducking": v.get("duck", 0),
               "Duck Threshold": -30, "Model": 1 if tape else 0, "Age": 20 if tape else 0,
               "Modulation": 40 if tape else 10, "Trails": True, "Bypass": False, "Hold": False, "Taps": 0,
               "Direction": 0, "Diffusion": 0, "Swell": 0, "Drive": 0, "Time Change": 0}
        return out
    raise KeyError(unit)


def _plugin(unit):
    return ((_manifest().get(CRATES[unit]) or {}).get("reaper")) or ""


def _vst3(unit):
    return ((_manifest().get(CRATES[unit]) or {}).get("class_id")) or ""


def payload(levels=None):
    """La charge que le moteur pose (mixer_apply et presets/.output-stage.json). Moteur-neutre : des noms de
    paramètres golem-fx et des valeurs normalisées, les envois en dB, le dim et le mono momentanés."""
    from . import mixer
    lv = levels if levels is not None else mixer.levels()
    dests = []
    for d in destinations():
        r = rack(d["key"], d["console"])
        ins = []
        for u in INSERTS:
            st = r[u]
            if not st["available"]:
                continue
            ins.append({"unit": u, "on": st["on"], "plugin": _plugin(u), "vst3": _vst3(u),
                        "params": _norm(CRATES[u], plugin_values(u, st["v"]))})
        aux = []
        for u in AUX:
            st = r[u]
            if not st["available"]:
                continue
            aux.append({"unit": u, "on": st["on"], "plugin": _plugin(u), "vst3": _vst3(u),
                        "return_db": float(st["v"].get("return", -10)),
                        "params": _norm(CRATES[u], plugin_values(u, st["v"]))})
        dests.append({"pair": d["pair"], "key": d["key"], "console": d["console"],
                      "dim": LIVE["dim"], "dim_db": DIM_DB, "mono": LIVE["mono"], "inserts": ins, "aux": aux})
    sends = {}
    for src in dict.fromkeys(tuple(mixer.ALL_SOURCES) + tuple(lv)):
        if str(src).startswith("loop:") or src in NEVER_SENT:
            continue
        sends[src] = sends_of(src, lv)
    lim = _norm(CRATES["lim"], plugin_values("lim", {"ceiling": -1}))
    return {"v": 1, "dests": dests, "sends": sends,
            "rec_limiter": {"plugin": _plugin("lim"), "vst3": _vst3("lim"), "params": lim}}


def write_derived(pl):
    try:
        _write_json(DERIVED_FILE, pl)
    except Exception as e:
        log.warning(".output-stage.json non écrit : %s" % (e,))


def push():
    from . import mixer
    mixer.push()


# ── télémétrie du limiteur (§3) ────────────────────────────────────────────────────────────────────────────────────
WARN_BUSY = 0.05          # plus de 1 dB de réduction plus de 5 % du temps sur 10 s…
WARN_PEAK = 3.0           # … ou une crête au-delà de 3 dB
STALE_S = 3.0


def telemetry(now=None):
    """Ce que golem_bus.jsfx mesure, par paire : {gr, gr_max, busy, warn}. Vide si le moteur ne l'écrit pas."""
    d = _read_json(BUS_TELEMETRY) or {}
    t = float(d.get("t") or 0)
    if not t or (now or time.time()) - t > STALE_S:
        return {}
    out = {}
    for pair, m in (d.get("dests") or {}).items():
        busy, peak = float(m.get("busy") or 0), float(m.get("gr_max") or 0)
        out[pair] = {"gr": round(float(m.get("gr") or 0), 1), "gr_max": round(peak, 1), "busy": round(busy, 3),
                     "warn": busy > WARN_BUSY or peak > WARN_PEAK}
    return out


def summary():
    """Ce que l'écran affiche du rack : les destinations, l'état de chaque unité, les presets, le live."""
    out = []
    for d in destinations():
        out.append({**d, "units": rack(d["key"], d["console"])})
    presets = {u: {"factory": factory_presets(u), "mine": my_presets(u)} for u in UNITS}
    # les deux moteurs posent l'étage (REAPER : reaper/Scripts/golem_outstage.lua ; Golem Engine :
    # golem/engine/golem_outstage.lua dans golem-engine)
    return {"dests": out, "controls": CONTROLS, "labels": LABELS, "presets": presets, "live": dict(LIVE),
            "never_sent": list(NEVER_SENT), "telemetry": telemetry()}
