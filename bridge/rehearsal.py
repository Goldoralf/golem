# SPDX-License-Identifier: GPL-3.0-or-later
"""LA RÉPÈTE : UN PATCH PAR JOUEUR (docs/rehearsal.md).

Une SESSION (presets/.rehearsal.json) dit, pour chaque joueur, son patch, sa scène et ses stomps du moment. Une seule
fonction, `compose`, en fait un preset que tout golem sait déjà jouer :
  · EN DIRECT (`live_preset`, id réservé `rehearsal-live`, servi par store.load_preset) : ses scènes sont celles du joueur qui
    tient le PÉDALIER, entouré de l'état courant des autres. Le pied, les diodes et /live marchent donc sans cas spécial,
    et un appui au pied ne touche que lui ;
  · « MAKE IT A SONG » (`song_preset`) : une scène par combinaison de sections, 8 au plus, enregistrée pour de bon.

CLOISONNEMENT (§4) : les ids de blocs et de branches sont préfixés par le joueur (`bass-1.comp-1`), les clés de scène
« par type » sont résolues bloc par bloc, et seuls les blocs du joueur au pédalier gardent leur switch. Aucun geste ne
peut donc atteindre la chaîne d'un autre.
"""
import json
import os
import re
import time
from copy import deepcopy

from . import config as C
from . import store
from .golog import get as _get_log
from .state import state

log = _get_log("rehearsal")

SCENE_IDS = "ABCDEFGH"                       # patches.MAX_SCENES
MAX_SECTIONS = 32
# rôle d'une entrée -> rôles de patches qu'elle peut jouer
PATCH_ROLES = {"keys": ("keys", "keys-pads"), "pads": ("pads", "keys-pads"), "keys-pads": ("keys-pads", "keys", "pads"),
               "line": ("line", "guitar")}


class Refused(ValueError):
    """Un geste refusé, avec la phrase (anglais) qui s'affiche."""


def _file():
    return os.path.join(C.PRESETS_DIR, ".rehearsal.json")


# ── la session ────────────────────────────────────────────────────────────────────────────────
def read():
    d = store._read_json(_file(), {}) or {}
    return d if isinstance(d, dict) and isinstance(d.get("players"), dict) else None


def write(d):
    d["rev"] = int(d.get("rev") or 0) + 1
    store._write_json_atomic(_file(), d)
    state.rehearsal_rev += 1
    return d


def _need():
    d = read()
    if d is None:
        raise Refused("no rehearsal is open")
    return d


def new_session():
    return {"v": 1, "created": time.time(), "name": None, "foot": None, "players": {}, "sections": []}


# ── les joueurs : les entrées de la carte qui ont un rôle ─────────────────────────────────────
def players(imap=None):
    """[{key, role, nth, person, person_name, input, midi, ch}] dans l'ordre de la carte. La batterie est UN joueur,
    quel que soit son nombre de micros."""
    imap = imap if imap is not None else store._imap()
    out, seen = [], set()
    for e, midi in [(x, False) for x in imap.get("inputs") or []] + [(x, True) for x in imap.get("usb") or []]:
        role = e.get("role")
        if not role or role == "none" or (midi and not e.get("bound")):
            continue
        nth = 1 if role == "drums" else int(e.get("nth") or 1)
        key = f"{role}-{nth}"
        if key in seen:
            continue
        seen.add(key)
        out.append({"key": key, "role": role, "nth": nth, "midi": midi, "ch": str(e.get("ch")),
                    "person": e.get("person"), "person_name": e.get("person_name"),
                    "name": e.get("name") or key, "input": ("USB " + str(e["ch"])[3:]) if midi else f"IN {e.get('ch')}"})
    return out


def _player(key, imap=None):
    p = next((x for x in players(imap) if x["key"] == key), None)
    if p is None:
        raise Refused("this player has no input on the current sound card")
    return p


def patch_roles(role):
    return PATCH_ROLES.get(role, (role,))


# ── un patch, prêt à être assemblé ────────────────────────────────────────────────────────────
def _patch_preset(pid, imap):
    from . import patches as P
    doc = P.get_patch(pid)
    p = P.as_preset(doc, imap=imap) if doc else None
    if p is None:
        return None
    from . import option_renames
    option_renames.apply(p)
    return p


def _blocks(p):
    return [b for L in p["lanes"] for b in store._lane_chain_blocks(L.get("chain") or {}) if isinstance(b, dict) and b.get("id")]


def scene_of(p, sid):
    """La scène `sid` d'un patch, sinon sa première."""
    return next((s for s in p["scenes"] if s.get("id") == sid), p["scenes"][0])


def _written(p, b, sc):
    return bool(store._block_on_in_scene({"id": b["id"], "type": b.get("type"), "bypass": bool(b.get("bypass"))},
                                         sc.get("blocks") or {}))


def board(p, sid, stomps=None):
    """Le pédalier d'un patch dans une scène : ses blocs commutables, allumés ou non — ce que montrent le téléphone,
    la tablette et l'éditeur d'une case."""
    from .lane_stomps import NOT_TOGGLED
    sc, out = scene_of(p, sid), []
    for b in _blocks(p):
        if b.get("type") in NOT_TOGGLED:
            continue
        base = _written(p, b, sc)
        on = (stomps or {}).get(b["id"])
        out.append({"id": b["id"], "type": b.get("type"), "label": b.get("label"), "variant": b.get("variant"),
                    "foot": b.get("foot"), "on": base if on is None else bool(on), "changed": on is not None and bool(on) != base})
    return out


# ── L'ASSEMBLAGE ──────────────────────────────────────────────────────────────────────────────
def _rename(v, ids):
    """Renomme les ids dans une donnée annexe (exp, couleurs, animations) : clés et valeurs."""
    if isinstance(v, dict):
        return {ids.get(k, k): _rename(x, ids) for k, x in v.items()}
    if isinstance(v, list):
        return [_rename(x, ids) for x in v]
    return ids.get(v, v) if isinstance(v, str) else v


def compose(rows, scenes, pid, name, foot, bpm=None, imap=None):
    """LE cœur. `rows` = {clé du joueur: id de patch} ; `scenes` = [{id, name, cells: {clé: {scene, stomps, mute}}}].
    Rend un preset v2 (non migré). Un joueur dont le patch a disparu est laissé de côté."""
    from . import patches as P
    from . import scene_bake
    imap = imap if imap is not None else store._imap()
    who = {x["key"]: x for x in players(imap)}
    out = {"id": pid, "name": name, "lanes_v": 2, "lanes": [], "scenes": [], "config": {}, "bpm": bpm or 120, "kits": {}}
    taken = {x["ch"] for k, x in who.items() if k in rows and not x["midi"]}
    parts = []
    for key, patch in rows.items():
        src = _patch_preset(patch, imap)
        if src is None or key not in who:
            continue
        w, pre = who[key], key + "."
        main = next((L for L in src["lanes"] if L.get("role") in patch_roles(w["role"])), src["lanes"][0])
        base_of = {b["id"]: b for b in _blocks(src)}
        ids = {bid: pre + bid for bid in base_of}
        lids, brs = {}, {}
        for i, L in enumerate(src["lanes"]):
            lids[L["id"]] = key if L is main else f"{key}-{i + 1}"
            for br in ((L.get("chain") or {}).get("split") or {}).get("branches") or []:
                if br.get("id"):
                    brs[br["id"]] = pre + br["id"]
        touched = scene_bake.touched_params(src)
        kits = {}
        for bid, b in base_of.items():
            if b.get("type") == "drumkit":
                kits[bid] = scene_bake.drumkit_kits(src, bid, (b.get("params") or {}).get("kit"))
        for L in src["lanes"]:
            n = deepcopy(L)
            n.update(id=lids[L["id"]], key=lids[L["id"]])
            n.pop("states", None)                       # les états se redérivent des scènes du preset assemblé
            if n.get("drumset"):
                n["drumset"] = key
            if L is main and not L.get("drumset"):
                n["name"] = src["name"]
                n.pop("bind_error", None)
                # l'entrée de CE joueur — jamais « la première de ce rôle » : deux guitaristes ont chacun la leur
                n.update(in_sel=w["ch"], in_role=w["role"], in_nth=w["nth"], in_name=w["name"])
                if w["midi"]:
                    n["midi"] = True
            elif not n.get("midi") and w["role"] != "drums" and str(n.get("in_sel")) in taken:
                n.update(in_sel="NONE", bind_error="this input belongs to another player")
            n["patch_from"] = {"id": patch, "name": src["name"]}
            for b in store._lane_chain_blocks(n.get("chain") or {}):
                if isinstance(b, dict) and b.get("id") in ids:
                    b["id"] = ids[b["id"]]
                    if key != foot:
                        b.pop("foot", None)             # son switch reste celui de SON patch, pas celui du pédalier
            for br in ((n.get("chain") or {}).get("split") or {}).get("branches") or []:
                if br.get("id") in brs:
                    br["id"] = brs[br["id"]]
            out["lanes"].append(n)
        out["kits"].update({ids[b]: k for b, k in kits.items()})
        parts.append((key, src, base_of, ids, lids, brs, touched))
        if key == foot:                                 # l'accompagnement et les pédales d'expression : ceux du pédalier
            out["config"] = deepcopy(src.get("config") or {})
            out["bpm"] = bpm or src.get("bpm") or 120
            for k in src:
                if k in ("colors", "anims", "backing") or re.match(r"^exp\d*$", k):
                    out[k] = _rename(deepcopy(src[k]), ids)
    for spec in scenes:
        sc = {"id": spec["id"], "name": spec.get("name") or spec["id"], "voice": True,
              "blocks": {}, "params": {}, "branches": {}, "lanes": {}}
        for key, src, base_of, ids, lids, brs, touched in parts:
            cell = (spec.get("cells") or {}).get(key) or {}
            s = scene_of(src, cell.get("scene"))
            stomps = cell.get("stomps") or {}
            for bid, b in base_of.items():
                on = stomps.get(bid)
                sc["blocks"][ids[bid]] = _written(src, b, s) if on is None else bool(on)
            for k, v in (s.get("blocks") or {}).items():
                root, sep, tail = str(k).partition("@")          # boutons d'une capture : « id@capture1 »
                if sep and root in ids:
                    sc["blocks"][f"{ids[root]}@{tail}"] = v
                elif key == foot and k in _config_ids(src):
                    sc["blocks"][k] = v
            ov = s.get("params") or {}
            # un potard réglé dans UNE scène du patch s'écrit dans TOUTES (docs/live-engine.md : une scène est un état) ;
            # les autres scènes du patch ne sont plus là pour que le bake le devine
            for bid in set(ov) | set(touched):
                if bid in base_of:
                    b = base_of[bid]
                    vals = {**scene_bake._param_defaults(b.get("type")), **(b.get("params") or {}), **(ov.get(bid) or {})}
                    keep = set(touched.get(bid) or ()) | set(ov.get(bid) or {})
                    vals = {k: vals[k] for k in keep if vals.get(k) is not None}
                    if vals:
                        sc["params"][ids[bid]] = vals
                elif key == foot and ov.get(bid):
                    sc["params"][bid] = deepcopy(ov[bid])
            for k, v in store.scene_branches(s).items():
                if k in brs:
                    sc["branches"][brs[k]] = deepcopy(v)
            for lid, new in lids.items():
                ent = {}
                lv = store.scene_lane_level(s, lid)
                if lv is not None:
                    ent["level"] = lv
                if cell.get("mute") or ((s.get("lanes") or {}).get(lid) or {}).get("mute") is True:
                    ent["mute"] = True
                sc["lanes"][new] = ent
        out["scenes"].append(sc)
    if not out["kits"]:
        out.pop("kits")
    return out


def _config_ids(src):
    return {b.get("id") for g in (src.get("config") or {}).values() if isinstance(g, dict)
            for b in g.get("blocks") or [] if isinstance(b, dict) and b.get("id")}


# ── EN DIRECT ─────────────────────────────────────────────────────────────────────────────────
_cache = {"key": None, "preset": None}


def _rows(d):
    return {k: p["patch"] for k, p in d["players"].items() if p.get("patch")}


def _stamp(d, overlay):
    from . import patches as P
    def mt(pid):
        try:
            return os.stat(P._path(pid)).st_mtime_ns
        except OSError:
            return 0
    return json.dumps([d["players"], d.get("foot"), d.get("bpm"), overlay, [mt(p) for p in _rows(d).values()],
                       [(x["key"], x["ch"], x["name"]) for x in players()]], sort_keys=True)


def _foot_stomps(d):
    """Les stomps du joueur au pédalier, tels que le pied les a laissés : ils vivent dans state.stomps (par switch)."""
    p = d["players"].get(d.get("foot")) or {}
    out = dict(p.get("stomps") or {})
    if state.preset_id != store.REHEARSAL_ID or not p.get("patch"):
        return out
    src = _patch_preset(p["patch"], store._imap())
    for b in board(src, p.get("scene")) if src else []:
        on = (state.stomps or {}).get(b["foot"]) if b.get("foot") else None
        if on is not None:
            out[b["id"]] = bool(on)
    return out


def live_preset(overlay=False, d=None):
    """Le preset qui joue, None sans session ou sans patch. `overlay` = avec les stomps du pied sur la scène courante :
    pour ré-émettre le rig quand un AUTRE joueur change, sans défaire ce que le pied vient de faire."""
    d = d or read()
    if d is None or not _rows(d):
        return None
    foot = d.get("foot") if (d["players"].get(d.get("foot")) or {}).get("patch") else next(iter(_rows(d)))
    ov = _foot_stomps({**d, "foot": foot}) if overlay else None
    key = _stamp(d, ov)
    if _cache["key"] != key:
        src = _patch_preset(d["players"][foot]["patch"], store._imap())
        if src is None:
            return None
        cur = d["players"][foot].get("scene")
        others = {k: {"scene": p.get("scene"), "stomps": p.get("stomps"), "mute": p.get("mute")}
                  for k, p in d["players"].items() if k != foot}
        specs = [{"id": s["id"], "name": s.get("name"),
                  "cells": {**others, foot: {"scene": s["id"], "mute": s["id"] == cur and d["players"][foot].get("mute"), "stomps": ov if s["id"] == cur else None}}} for s in src["scenes"]]
        _cache.update(preset=compose(_rows(d), specs, store.REHEARSAL_ID, d.get("name") or "Rehearsal", foot, d.get("bpm")), key=key)
    return deepcopy(_cache["preset"])


def on_scene(scene):
    """Le pied (ou /live) vient de changer de scène : c'est celle du joueur au pédalier, et ses stomps repartent de ce
    que la scène écrit. Appelé par recall.do_recall, sous son verrou."""
    d = read()
    p = (d or {}).get("players", {}).get((d or {}).get("foot"))
    if p and (p.get("scene") != scene or p.get("stomps") or p.get("mute")):
        p.update(scene=scene, stomps={}, mute=False)
        write(d)


def _play(d, foot_changed=False):
    """Fait sonner la session. Le joueur au pédalier passe par un vrai rappel (pied, diodes, accompagnement) ; les
    autres ne demandent qu'une ré-émission du rig : bascule d'état, ou reconstruction si leur patch a changé."""
    from . import recall as R
    if not _rows(d):
        return
    if foot_changed or state.preset_id != store.REHEARSAL_ID:
        if not R.do_recall(store.REHEARSAL_ID, d["players"][d["foot"]].get("scene")):
            raise Refused(state.rig_error or "the sound could not be loaded")
        return
    err = R.emit_sandbox_preset(store.migrate_config(live_preset(overlay=True, d=d)), state.scene_id)
    state.rig_error = err or None
    state.touch()
    if err:
        raise Refused(err)


def _lock():
    from . import recall as R
    return R._RECALL_LOCK


# ── LES GESTES ────────────────────────────────────────────────────────────────────────────────
def start():
    """Ouvre une session (ou reprend celle qui existe). Le patch qui joue déjà devient celui de son joueur."""
    from . import modes
    if not modes.players_lead(state.mode):
        raise Refused("this mode plays a preset: switch to Rehearsal to explore")
    with _lock():
        d = read()
        if d is None:
            d = write(new_session())
            if str(state.preset_id or "").startswith("patch:"):
                pid = state.preset_id[len("patch:"):]
                from . import patches as P
                role = str((P.get_patch(pid) or {}).get("role") or "")
                k = next((x["key"] for x in players() if role in patch_roles(x["role"])), None)
                if k:
                    return set_patch(k, pid, scene=state.scene_id)
        if _rows(d) and state.preset_id != store.REHEARSAL_ID:
            _play(d, foot_changed=True)
        return d


def discard():
    """Ferme la session. Le son ne bouge pas : le moteur garde ce qui joue jusqu'au prochain choix."""
    with _lock():
        try:
            os.remove(_file())
        except FileNotFoundError:
            pass
        _cache.update(key=None, preset=None)
        state.rehearsal_rev += 1


def set_patch(key, pid, scene=None):
    with _lock():
        d = _need()
        w = _player(key)
        src = _patch_preset(pid, store._imap()) if pid else None
        if pid and src is None:
            raise Refused("unknown patch")
        if src and src["__patch"]["role"] not in patch_roles(w["role"]):
            raise Refused(f"this is a {src['__patch']['role']} patch")
        before = deepcopy(d)
        if pid:
            d["players"][key] = {"patch": pid, "scene": scene_of(src, scene)["id"], "stomps": {}}
        else:
            d["players"].pop(key, None)
        old_foot = d.get("foot")
        if not (d["players"].get(old_foot) or {}).get("patch"):
            d["foot"] = key if pid else next(iter(_rows(d)), None)
        write(d)
        seq0 = _swap_seq()
        try:
            _play(d, foot_changed=key in (d["foot"], old_foot) or d["foot"] != old_foot)
        except Refused:
            write(before)                              # le patch refusé ne reste pas dans la session : les autres jouent
            if _rows(before):
                try:
                    _play(before, foot_changed=True)
                except Refused as e:
                    log.warning(f"retour à l'état d'avant refusé : {e}")
            raise
        if _swap_seq() != seq0:                        # le moteur a un échange à faire : de quoi le défaire s'il échoue
            _undo.append({"seq": _swap_seq(), "key": key, "player": deepcopy(before["players"].get(key)), "foot": old_foot,
                          "foot_set": d["foot"], "patch": pid})
            del _undo[:-16]
        return d


def _swap_seq():
    from . import recall as R
    return R._LAST_EMIT.get("swap_seq") or 0


# les changements de patch que le moteur n'a pas encore confirmés, du plus ancien au plus récent : {seq, joueur, ce qu'il
# jouait avant}. Le plan d'un changement contient les précédents : sa réussite les confirme tous, son échec les rend tous.
_undo = []


def swap_done(seq):
    with _lock():
        _undo[:] = [u for u in _undo if u["seq"] > seq]


def swap_failed(seq, why, silent=False):
    """Le moteur n'a pas pu monter le patch d'un joueur (presets/.swap.json, lu par monitors) : l'ancien son joue encore.
    La session redit ce qu'on entend, et l'écran dit pourquoi. Rend la phrase affichée, None si la répète est fermée.
    `silent` : le rig entier est tombé (échec passé le point de non-retour) — plus personne ne sonne, on ne le cache pas."""
    from . import recall as R
    with _lock():
        late, _undo[:] = [u for u in _undo if u["seq"] <= seq], [u for u in _undo if u["seq"] > seq]
        d = read()
        if d is None or state.preset_id != store.REHEARSAL_ID:
            return None
        names, foot = [], None
        for u in reversed(late):
            if (d["players"].get(u["key"]) or {}).get("patch") != u["patch"]:
                # il a encore changé depuis : son dernier choix n'est pas celui-ci, et s'il échoue aussi, c'est au son
                # d'AVANT les deux qu'il faut revenir, pas à ce patch déjà connu pour ne pas se monter
                nxt = next((x for x in _undo if x["key"] == u["key"]), None)
                if nxt:
                    nxt.update(player=u["player"], foot=u["foot"])
                continue
            if u["player"]:
                d["players"][u["key"]] = u["player"]
            else:
                d["players"].pop(u["key"], None)
            if d.get("foot") == u["foot_set"]:         # le pédalier, sauf si quelqu'un l'a déplacé depuis
                foot = u["foot"]
            names.append(next((x["name"] for x in players() if x["key"] == u["key"]), u["key"]))
        log.warning(f"patch non monté par le moteur ({why}) — retour au précédent : {', '.join(names) or 'personne'}")
        # le dernier plan émis n'est pas celui qui joue : la prochaine émission ne peut pas être une simple bascule
        R._LAST_EMIT.update(shape=None)
        if names:
            if foot in d["players"] or not (d["players"].get(d.get("foot")) or {}).get("patch"):
                d["foot"] = foot if (d["players"].get(foot) or {}).get("patch") else next(iter(_rows(d)), None)
            write(d)
            if _rows(d):
                try:
                    _play(d, foot_changed=True)
                    for u in _undo:                    # les suivants repartent dans CETTE émission, sans le patch fautif
                        u["seq"] = _swap_seq()
                except Refused as e:
                    log.warning(f"retour au patch précédent refusé : {e}")
        said = f"{' and '.join(reversed(names))}: this patch could not be loaded." if names else "The last change could not be loaded."
        if silent:
            said += " Going back to the previous sound." if names else " Load a patch again to get the sound back."
        elif not names and "could not be loaded" in (state.rig_error or ""):
            return state.rig_error                     # l'écran nomme déjà le joueur : ne pas le remplacer par plus vague
        else:
            said += " The previous sound is kept."
        state.rig_error = said
        state.touch()
        return state.rig_error


def _alone():
    """Le moteur sait-il changer le patch d'un joueur sans couper les autres ? (docs/rehearsal.md §9) — il le publie."""
    from . import engine
    return engine.active().id == "ardour" and bool((store._read_json(os.path.join(C.PRESETS_DIR, ".engine-status.json"), {}) or {}).get("swap"))


def set_scene(key, scene):
    with _lock():
        d = _need()
        p = d["players"].get(key)
        if not p:
            raise Refused("this player has no patch yet")
        src = _patch_preset(p["patch"], store._imap())
        if src is None or scene not in [s.get("id") for s in src["scenes"]]:
            raise Refused("this patch has no such scene")
        if key == d.get("foot") and state.preset_id == store.REHEARSAL_ID:
            from . import recall as R
            if not R.do_recall(None, scene):           # le même chemin que le pied ; on_scene écrit la session
                raise Refused(state.rig_error or "the scene could not be applied")
            return read()
        p.update(scene=scene, stomps={}, mute=False)
        write(d)
        _play(d)
        return d


def set_stomp(key, block, on=None):
    with _lock():
        d = _need()
        p = d["players"].get(key)
        src = _patch_preset(p["patch"], store._imap()) if p else None
        cur = _foot_stomps(d) if key == d.get("foot") else (p or {}).get("stomps")
        b = next((x for x in board(src, p.get("scene"), cur) if x["id"] == block), None) if src else None
        if b is None:
            raise Refused("this block is not a pedal you switch")
        new = (not b["on"]) if on is None else bool(on)
        if state.preset_id != store.REHEARSAL_ID:
            p.setdefault("stomps", {})[block] = new
            write(d)
            _play(d, foot_changed=True)
            return d
        alone = [x["id"] for x in board(src, p.get("scene")) if b.get("foot") and x["foot"] == b["foot"]] == [block]
        if key == d.get("foot") and alone:
            from . import app
            app._do_stomp(b["foot"], new, source="ui")  # même chemin que le pied : la diode suit
            return d
        from .commands import write_command
        p.setdefault("stomps", {})[block] = new
        write(d)
        write_command({"action": "stomp", "preset": store.REHEARSAL_ID, "ids": [f"{key}.{block}"], "on": new, "_route": "rig_recall"})
        state.touch()
        return d


def set_foot(key):
    """À qui est le pédalier."""
    with _lock():
        d = _need()
        if not (d["players"].get(key) or {}).get("patch"):
            raise Refused("this player has no patch yet")
        if key != d.get("foot"):
            old = d["players"].get(d.get("foot"))
            if old:
                old["stomps"] = _foot_stomps(d)          # ce que le pied avait allumé reste allumé
            d["foot"] = key
            write(d)
            _play(d, foot_changed=True)
        return d


# ── LA STRUCTURE ──────────────────────────────────────────────────────────────────────────────
def snapshot(d):
    """Ce que chacun joue maintenant : une case par joueur."""
    out = {}
    for k, p in d["players"].items():
        if p.get("patch"):
            st = _foot_stomps(d) if k == d.get("foot") else (p.get("stomps") or {})
            src = _patch_preset(p["patch"], store._imap())
            diff = {b["id"]: b["on"] for b in board(src, p.get("scene"), st) if b["changed"]} if src else {}
            out[k] = {"patch": p["patch"], "scene": p.get("scene"), "stomps": diff, "mute": False}
    return out


def _section(d, sid):
    s = next((x for x in d["sections"] if x["id"] == sid), None)
    if s is None:
        raise Refused("this section is gone")
    return s


def _name(v, what="Section"):
    return (str(v or "").strip() or what)[:40]


def _bars(v):
    try:
        return max(1, min(128, int(v)))
    except (TypeError, ValueError):
        raise Refused("bars must be a number") from None


def edit_section(body):
    """op = add {name, bars, after} | copy {id} | set {id, name?, bars?} | move {id, by} | remove {id} | capture {id}
    | cell {id, player, scene?, stomp?, on?, mute?, all?, previous?} | undo."""
    from . import modes
    if not modes.rules(state.mode)["edit_structure"]:
        raise Refused(f"the song structure is fixed in {(state.mode or {}).get('name') or 'this mode'}: change it in Settings ▸ Mode")
    with _lock():
        d = _need()
        op, secs = body.get("op"), d["sections"]
        if op == "undo":
            if not d.get("undo"):
                raise Refused("nothing to undo")
            d["sections"] = d["undo"].pop()
            return write(d)
        before = deepcopy(secs)
        if op in ("add", "copy"):
            if len(secs) >= MAX_SECTIONS:
                raise Refused(f"{MAX_SECTIONS} sections at most")
            n = int(d.get("seq") or 0) + 1
            d["seq"] = n
            if op == "copy":
                s = deepcopy(_section(d, body.get("id")))
                at = secs.index(_section(d, body.get("id"))) + 1
                s["id"] = f"s{n}"
            else:
                cells = snapshot(d)
                if not cells:
                    raise Refused("choose at least one patch first")
                s = {"id": f"s{n}", "name": _name(body.get("name")), "bars": _bars(body.get("bars", 8)), "cells": cells}
                at = next((i + 1 for i, x in enumerate(secs) if x["id"] == body.get("after")), len(secs))
            secs.insert(at, s)
        elif op == "set":
            s = _section(d, body.get("id"))
            if "name" in body:
                s["name"] = _name(body["name"])
            if "bars" in body:
                s["bars"] = _bars(body["bars"])
        elif op == "move":
            s = _section(d, body.get("id"))
            i = secs.index(s)
            secs.insert(max(0, min(len(secs) - 1, i + (1 if int(body.get("by") or 0) > 0 else -1))), secs.pop(i))
        elif op == "remove":
            secs.remove(_section(d, body.get("id")))
        elif op == "capture":
            _section(d, body.get("id"))["cells"] = snapshot(d)
        elif op == "cell":
            _edit_cell(d, body)
        else:
            raise Refused("unknown edit")
        d["undo"] = ((d.get("undo") or []) + [before])[-20:]
        return write(d)


def cell_of(d, s, key):
    """La case d'un joueur dans une section, ramenée à son patch D'AUJOURD'HUI : si le patch a changé depuis, la scène
    de même lettre (sinon la première), sans les stomps d'avant — et la case est marquée « à vérifier »."""
    p = d["players"].get(key) or {}
    c = s["cells"].get(key)
    src = _patch_preset(p.get("patch"), store._imap()) if p.get("patch") else None
    if src is None:
        return None, None
    if c is None:                                      # joueur arrivé après la section : silencieux, et c'est dit
        return {"patch": p["patch"], "scene": src["scenes"][0]["id"], "stomps": {}, "mute": True, "check": True}, src
    stale = c.get("patch") != p["patch"] or c.get("scene") not in [x["id"] for x in src["scenes"]]
    return {"patch": p["patch"], "scene": scene_of(src, c.get("scene"))["id"], "stomps": {} if stale else dict(c.get("stomps") or {}),
            "mute": bool(c.get("mute")), "check": stale}, src


def _edit_cell(d, body):
    s, key = _section(d, body.get("id")), body.get("player")
    c, src = cell_of(d, s, key)
    if c is None:
        raise Refused("this player has no patch yet")
    if body.get("previous"):
        i = d["sections"].index(s)
        if i == 0:
            raise Refused("this is the first section")
        c, _ = cell_of(d, d["sections"][i - 1], key)
    if "scene" in body:
        if body["scene"] not in [x["id"] for x in src["scenes"]]:
            raise Refused("this patch has no such scene")
        c.update(scene=body["scene"], stomps={}, mute=False)
    if "stomp" in body:
        b = next((x for x in board(src, c["scene"], c["stomps"]) if x["id"] == body["stomp"]), None)
        if b is None:
            raise Refused("this block is not a pedal you switch")
        want = (not b["on"]) if body.get("on") is None else bool(body["on"])
        written = b["on"] != b["changed"]                # ce que la scène écrit
        if want == written:
            c["stomps"].pop(b["id"], None)
        else:
            c["stomps"][b["id"]] = want
    if "mute" in body:
        c["mute"] = bool(body["mute"])
    c.pop("check", None)
    for t in (d["sections"] if body.get("all") else [s]):
        t["cells"][key] = deepcopy(c)


def listen(sid):
    """Écouter une section : tout le monde prend le son de sa case. Un geste de la tablette, explicite."""
    with _lock():
        d = _need()
        s = _section(d, sid)
        for k, p in d["players"].items():
            c, _ = cell_of(d, s, k)
            if c:
                p.update(scene=c["scene"], stomps=dict(c["stomps"]), mute=c["mute"])
        write(d)
        f = d["players"][d["foot"]]
        want = dict(f.get("stomps") or {})
        _play(d, foot_changed=True)                     # remet les stomps du pied à ceux de la scène…
        for b, on in want.items():                     # …puis pose ceux de la case
            set_stomp(d["foot"], b, on)
        return read()


# ── MAKE IT A SONG ────────────────────────────────────────────────────────────────────────────
def combos(d):
    """Les scènes du futur preset : une par combinaison différente. Rend (scènes, {section: id de scène})."""
    out, by_sig, of = [], {}, {}
    for s in d["sections"]:
        cells = {}
        for k in _rows(d):
            c, _ = cell_of(d, s, k)
            if c:
                cells[k] = {"scene": c["scene"], "stomps": c["stomps"], "mute": c["mute"]}
        sig = json.dumps(cells if not all(c["mute"] for c in cells.values()) else "silence", sort_keys=True)
        if sig not in by_sig:
            i = len(out)
            by_sig[sig] = SCENE_IDS[i] if i < len(SCENE_IDS) else f"+{i + 1}"
            out.append({"id": by_sig[sig], "name": s["name"], "cells": cells})
        of[s["id"]] = by_sig[sig]
    return out, of


def song_preset(d, name, pid):
    """Le preset de la chanson et ses sections d'arrangement. Les patches y sont COPIÉS (§7.6)."""
    if not d["sections"]:
        raise Refused("add at least one section first")
    specs, of = combos(d)
    if len(specs) > len(SCENE_IDS):
        raise Refused(f"{len(specs)} different sounds, a preset holds {len(SCENE_IDS)}: make two sections alike")
    p = compose(_rows(d), specs, pid, name, d.get("foot"), d.get("bpm"))
    p.pop("kits", None)
    return p, [{"name": s["name"], "bars": s["bars"], "scene": of[s["id"]]} for s in d["sections"]]


# ── CE QUE LES ÉCRANS LISENT ──────────────────────────────────────────────────────────────────
def view(only=None):
    """Toute la session pour un écran. `only` = les clés que CET appareil peut toucher (None = toutes)."""
    from . import modes
    d = read()
    imap = store._imap()
    rows = []
    for w in players(imap):
        p = ((d or {}).get("players") or {}).get(w["key"]) or {}
        src = _patch_preset(p["patch"], imap) if p.get("patch") else None
        row = {**w, "patch_roles": list(patch_roles(w["role"])), "mine": only is None or w["key"] in only, "patch": None}
        if src:
            st = _foot_stomps(d) if w["key"] == d.get("foot") else p.get("stomps")
            sc = scene_of(src, p.get("scene"))
            row.update(patch=p["patch"], patch_name=src["name"], scene=sc["id"], scene_name=sc.get("name"), mute=bool(p.get("mute")),
                       colors=src.get("colors"), scenes=[{"id": s["id"], "name": s.get("name")} for s in src["scenes"]],
                       blocks=board(src, sc["id"], st))
        rows.append(row)
    out = {"open": d is not None, "allowed": modes.players_lead(state.mode),
           "can_edit": modes.rules(state.mode)["edit_structure"], "players": rows, "playing": state.preset_id == store.REHEARSAL_ID,
           "max_scenes": len(SCENE_IDS), "alone": _alone(), "rev": (d or {}).get("rev"), "error": state.rig_error}
    if d is None:
        return out
    specs, of = combos(d)
    secs = []
    for s in d["sections"]:
        cells = {}
        for k in _rows(d):
            c, src = cell_of(d, s, k)
            if c:
                cells[k] = {**c, "scene_name": scene_of(src, c["scene"]).get("name"), "blocks": board(src, c["scene"], c["stomps"])}
        secs.append({"id": s["id"], "name": s["name"], "bars": s["bars"], "cells": cells, "preset_scene": of[s["id"]]})
    return {**out, "name": d.get("name"), "foot": d.get("foot"), "bpm": d.get("bpm"), "sections": secs,
            "scenes": [{"id": x["id"], "name": x["name"]} for x in specs], "can_undo": bool(d.get("undo"))}


def keys_of_device(dev, imap=None):
    """Les joueurs qu'un appareil peut toucher : None = tous (l'écran du golem, une tablette, un conductor). Un
    téléphone ne touche que le sien — par sa personne, sinon par son instrument."""
    if dev is None or dev.get("kind") != "Phone" or dev.get("admin") or dev.get("conductor"):
        return None
    from .lane_stomps import lane_roles
    ps = players(imap)
    if dev.get("person"):
        mine = {x["key"] for x in ps if x["person"] == dev["person"]}
        if mine:
            return mine
    roles = lane_roles(dev.get("role")) or ()
    # sans personne sur l'entrée : le seul joueur de cet instrument. À deux guitaristes, on ne devine pas.
    same = [x for x in ps if x["role"] in roles and not x["person"]]
    return {same[0]["key"]} if len(same) == 1 else set()
