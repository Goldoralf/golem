#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Garde le volume de presets et de patches réglés à l'oreille AVANT le 2026-12-14.

Jusque-là la compile ajoutait (-18 - loudness) à la sortie des amplis et de l'outboard capturés, alors que le plugin NAM
le faisait déjà (bridge/compile_rig.py, « normalisation de loudness »). La correction change donc le niveau de tout ce qui
joue une capture. Cet outil écrit l'ancien trim DANS le potard `output` des documents nommés : ils sonnent comme avant.

    tools/keep-nam-levels.py preset:mon-morceau patch:mon-son        # dit ce qui changerait, n'écrit rien
    tools/keep-nam-levels.py --apply preset:mon-morceau patch:mon-son

Une seule fois par document (presets/.nam-levels-kept.json s'en souvient) ; l'original est copié dans
presets/.nam-levels-backup/. À lancer AVEC la correction : sur l'ancien code il doublerait l'écart. Un document d'usine est
refusé (il doit prendre le bon niveau). À n'utiliser que pour un rack au Golem Engine ou REAPER sous Linux."""
import argparse
import json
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    comps = _components()

    def loud_of(b):
        p = _resolve(b["ref"], comps, b.get("model"))
        return R._nam_loudness(p) if p else None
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
        if key in done:
            print(f"· {key}: already kept"); continue
        doc = json.load(open(path))
        if doc.get("factory") or rid.startswith("factory-"):
            print(f"✗ {key}: factory content, refused"); bad = 1; continue
        ch = keep(doc, loud_of)
        print(f"{'✓' if a.apply else '→'} {key}: " + (", ".join(f"{b} {w:g} → {n:g} dB" for b, w, n in ch) or "nothing to keep"))
        if a.apply:
            if ch:
                os.makedirs(BACKUP, exist_ok=True)
                shutil.copy2(path, os.path.join(BACKUP, f"{kind}-{_safe_id(rid)}.json"))
                _write_json_atomic(path, doc)
            done.append(key)
            _write_json_atomic(DONE, done)
    return bad


if __name__ == "__main__":
    sys.exit(main())
