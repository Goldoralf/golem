#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Garde le volume de presets et de patches réglés à l'oreille AVANT le 2026-12-14.

Jusque-là la compile ajoutait (-18 - loudness) à la sortie des amplis et de l'outboard capturés, alors que le plugin NAM
le faisait déjà (bridge/compile_rig.py, « normalisation de loudness »). La correction change donc le niveau de tout ce qui
joue une capture. Cet outil écrit l'ancien trim DANS le potard `output` des documents nommés : ils sonnent comme avant.

Même chose pour les baffles (`--cabs`) : la compile les ramène à 0 dB (`_ir_levelled`), l'ancien niveau du fichier passe
dans l'`output` de la tête qui précède le baffle, et ce qui dépasse +20 dB dans le `level` du baffle.

    tools/keep-nam-levels.py preset:mon-morceau patch:mon-son        # dit ce qui changerait, n'écrit rien
    tools/keep-nam-levels.py --apply preset:mon-morceau patch:mon-son

Et le niveau JOUÉ des têtes (`--played`, 2026-12-20, docs/nam-play-level.md) : la compile ramène chaque tête d'une lane
guitare à -18 LUFS avec une vraie DI ; un document réglé à l'oreille avant reçoit le trim inverse dans `output` et sonne
comme avant. `--kept` vise tous les documents déjà gardés une fois (presets/.nam-levels-kept.json : ceux réglés à
l'oreille) ; le contenu d'usine et les patches du Store prennent le nouveau niveau.

    tools/keep-nam-levels.py --played --kept --apply

Une seule fois par document (presets/.nam-levels-kept.json s'en souvient) ; l'original est copié dans
presets/.nam-levels-backup/. À lancer AVEC la correction : sur l'ancien code il doublerait l'écart. Un document d'usine est
refusé (il doit prendre le bon niveau). À n'utiliser que pour un rack au Golem Engine ou REAPER sous Linux."""
import argparse
import json
import math
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bridge import compile_rig as R  # noqa: E402
from bridge import config as C  # noqa: E402
from bridge.patches import PATCHES_DIR  # noqa: E402
from bridge.resolver import _components, _resolve  # noqa: E402
from bridge.store import _safe_id, _write_json_atomic  # noqa: E402

DONE = os.path.join(C.PRESETS_DIR, ".nam-levels-kept.json")
BACKUP = os.path.join(C.PRESETS_DIR, ".nam-levels-backup")


def old_output(out, loud):
    """Ce que la compile écrivait dans `output` (même arrondi, même borne)."""
    return round(max(-20.0, min(20.0, (out or 0) + R.LOUD_TARGET - loud)), 1)


def keep(doc, loud_of):
    """Écrit l'ancien trim dans `doc` (en place) : la base de chaque bloc, et chaque scène ou état de lane qui règle
    `output` lui-même. `loud_of(bloc)` -> loudness | None. Rend [(bloc, avant, après)]."""
    louds, changes = {}, []

    def blocks(o):
        if isinstance(o, dict):
            if o.get("type") in R.NORMALIZED_TYPES and o.get("ref") and o.get("id"):
                loud = loud_of(o)
                if loud is not None:
                    louds[o["id"]] = loud
                    pm = o.setdefault("params", {})
                    was = pm.get("output") or 0
                    pm["output"] = old_output(was, loud)
                    changes.append((o["id"], was, pm["output"]))
            for v in o.values():
                blocks(v)
        elif isinstance(o, list):
            for v in o:
                blocks(v)

    def overrides(o):
        if isinstance(o, dict):
            pm = o.get("params")
            if isinstance(pm, dict) and "type" not in o:        # une scène / un état : params = {bloc: {potard: valeur}}
                for bid, ov in pm.items():
                    if bid in louds and isinstance(ov, dict) and isinstance(ov.get("output"), (int, float)):
                        was, ov["output"] = ov["output"], old_output(ov["output"], louds[bid])
                        changes.append((bid + " (scene)", was, ov["output"]))
            for v in o.values():
                overrides(v)
        elif isinstance(o, list):
            for v in o:
                overrides(v)
    blocks(doc)
    overrides(doc)
    return changes


CAB_LEVEL_MAX = 6.0               # la borne du convolveur x42, sous celle de la def


def keep_cabs(doc, gain_of):
    """Rend aux patches de `doc` (en place) le gain que leur baffle avait dans son fichier. `gain_of(bloc cab)` -> dB |
    None. Rend (changements, impossibles)."""
    add, changes, lost = {}, [], []                                # bloc -> (potard, dB ajoutés)

    def give(b, pid, db, hi):
        pm = b.setdefault("params", {})
        was = float(pm.get(pid) or 0)
        new = round(min(hi, was + db), 1)
        if new != was:
            pm[pid] = new
            changes.append((f"{b['id']}.{pid}", was, new))
        add[b["id"], pid] = (db, hi)
        return round(was + db - new, 1)

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            head = None
            for b in o:
                if not isinstance(b, dict):
                    continue
                if b.get("type") in R.AMP_TYPES and b.get("ref"):
                    head = b
                elif b.get("type") == "cab" and b.get("ref") and b.get("id"):
                    g = gain_of(b)
                    if g is None:
                        continue
                    rest = give(head, "output", g, 20.0) if head else g
                    if rest:
                        rest = give(b, "level", rest, CAB_LEVEL_MAX)
                    if rest > 0:
                        lost.append((b["id"], rest))
                    head = None
                walk(b)
    walk(doc)

    def overrides(o):
        if isinstance(o, dict):
            if isinstance(o.get("params"), dict) and "type" not in o:
                for bid, ov in o["params"].items():
                    for (b, pid), (db, hi) in add.items():
                        if b == bid and isinstance(ov, dict) and isinstance(ov.get(pid), (int, float)):
                            was, ov[pid] = ov[pid], round(min(hi, ov[pid] + db), 1)
                            changes.append((f"{bid}.{pid} (scene)", was, ov[pid]))
            for v in o.values():
                overrides(v)
        elif isinstance(o, list):
            for v in o:
                overrides(v)
    overrides(doc)
    return changes, lost


def keep_played(doc, trim_of):
    """Retire de `doc` (en place) le trim du niveau JOUÉ que la compile ajoute depuis le 2026-12-20 : la base de chaque tête
    d'une lane guitare, et chaque scène ou état qui règle son `output`. `trim_of(bloc, rôle)` -> dB | None. Le document
    sonne alors comme avant (la compile rajoute le trim). Rend [(bloc, avant, après)]."""
    trims, changes, seen = {}, [], set()

    def heads(o, role):
        if isinstance(o, dict):
            if id(o) in seen:
                return
            seen.add(id(o))
            role = o.get("role") if isinstance(o.get("role"), str) and ("chain" in o or "lanes" in o) else role
            if o.get("type") in R.PLAY_LEVEL_TYPES and o.get("ref") and o.get("id"):
                t = trim_of(o, role)
                if t:
                    trims[o["id"]] = t
                    pm = o.setdefault("params", {})
                    was = pm.get("output") or 0
                    pm["output"] = round(max(-20.0, min(20.0, was - t)), 1)
                    changes.append((o["id"], was, pm["output"]))
            for v in o.values():
                heads(v, role)
        elif isinstance(o, list):
            for v in o:
                heads(v, role)

    def overrides(o):
        if isinstance(o, dict):
            pm = o.get("params")
            if isinstance(pm, dict) and "type" not in o:
                for bid, ov in pm.items():
                    if bid in trims and isinstance(ov, dict) and isinstance(ov.get("output"), (int, float)):
                        was, ov["output"] = ov["output"], round(max(-20.0, min(20.0, ov["output"] - trims[bid])), 1)
                        changes.append((bid + " (scene)", was, ov["output"]))
            for v in o.values():
                overrides(v)
        elif isinstance(o, list):
            for v in o:
                overrides(v)
    heads(doc, doc.get("role") if isinstance(doc.get("role"), str) else None)
    overrides(doc)
    return changes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--cabs", action="store_true", help="the cab IR levels (2026-12-14) instead of the capture trim")
    ap.add_argument("--played", action="store_true",
                    help="the played level of the heads (2026-12-20) instead of the capture trim")
    ap.add_argument("--kept", action="store_true",
                    help="every document already kept once (presets/.nam-levels-kept.json): the ones tuned by ear")
    a = ap.parse_args()
    comps = _components()
    if a.kept:
        try:
            a.ids += [k for k in json.load(open(DONE)) if " " not in k]
        except (OSError, ValueError):
            pass
    if not a.ids:
        ap.error("name documents, or --kept")

    def trim_of(b, role):
        from bridge import nam_play_level
        if role not in nam_play_level.REFS:
            return None
        p = _resolve(b["ref"], comps, b.get("model"))
        played = nam_play_level.played_lufs(p, role) if p and p.endswith(".nam") else None
        return None if played is None else round(R.LOUD_TARGET - played, 1)

    def loud_of(b):
        p = _resolve(b["ref"], comps, b.get("model"))
        return R._nam_loudness(p) if p else None
    def gain_of(b):
        p = _resolve(b["ref"], comps, b.get("model"))
        if not p or not os.path.isfile(p):
            return None
        x, sr = R._read_wav_mono(p)
        g = R.ir_gain_db(x, sr)
        return None if g is None else g + 20 * math.log10(48000 / sr)
    try:
        done = json.load(open(DONE))
    except (OSError, ValueError):
        done = []
    bad = 0
    for key in a.ids:
        kind, _, rid = key.partition(":")
        base = {"preset": C.PRESETS_DIR, "patch": PATCHES_DIR}.get(kind)
        path = os.path.join(base, _safe_id(rid) + ".json") if base and rid else None
        if not path or not os.path.isfile(path):
            print(f"✗ {key}: not found"); bad = 1; continue
        mark = key + " cabs" if a.cabs else key + " played" if a.played else key
        if mark in done:
            print(f"· {key}: already kept"); continue
        doc = json.load(open(path))
        if doc.get("factory") or rid.startswith("factory-"):
            print(f"✗ {key}: factory content, refused"); bad = 1; continue
        ch, lost = (keep_cabs(doc, gain_of) if a.cabs else (keep_played(doc, trim_of), []) if a.played
                    else (keep(doc, loud_of), []))
        for b, db in lost:
            print(f"! {key}: {b} stays {db:g} dB quieter than before (knobs at their maximum)")
        print(f"{'✓' if a.apply else '→'} {key}: " + (", ".join(f"{b} {w:g} → {n:g} dB" for b, w, n in ch) or "nothing to keep"))
        if a.apply:
            if ch:
                os.makedirs(BACKUP, exist_ok=True)
                shutil.copy2(path, os.path.join(BACKUP, f"{kind}-{_safe_id(rid)}{'-cabs' if a.cabs else '-played' if a.played else ''}.json"))
                _write_json_atomic(path, doc)
            done.append(mark)
            _write_json_atomic(DONE, done)
    return bad


if __name__ == "__main__":
    sys.exit(main())
