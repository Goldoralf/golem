# SPDX-License-Identifier: GPL-3.0-or-later
"""LES BIBLIOTHÈQUES DU STORE — un pack `sampleset` acheté sur golem.fm devient des objets du rack.

Contrat : docs/store-libraries.md (validé par le mainteneur le 2026-12-03). golem.fm envoie les fichiers d'origine du
créateur et ce qu'il en sait (`nature`, `kit`, `piece`, `use`…) ; le rack FABRIQUE lui-même kits, grooves et samples,
parce que c'est lui qui a le vocabulaire des pièces, la table General MIDI et le moteur qui joue.

Quatre décisions :

  - **Les couches de vélocité se MESURENT** (§2.3). Le numéro dans un nom ne dit pas le sens : `v1` est la plus douce
    dans un pack, la plus forte dans le suivant. On range les couches par leur crête mesurée (ffmpeg volumedetect) ;
    le nom ne sert qu'à regrouper, et à ordonner quand la mesure manque.
  - **Une pièce non reconnue n'est jamais devinée** : elle va sur une note libre hors de la plage GM et son nom est
    dit dans `notes_note`, comme à l'import d'un SFZ (`kit_import._gm_moves`, la même règle).
  - **Un registre, une source** : `library/.store.json` dit ce que chaque pack a construit. La synchro s'en sert pour
    ne rien renvoyer (§5), la prise pour nommer la licence (§6), la corbeille pour effacer ce qu'il faut et rien
    d'autre (§4).
  - **Réinstaller repart de zéro** : ce que le pack avait construit part d'abord, puis tout est refait.
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import time

from . import config as C
from .golog import get

log = get("store_lib")

REG = os.path.join(C.ROOT, "library", ".store.json")
SFZ_ROOT = os.path.join(C.ROOT, "library", "sfz")
SAMPLES_SUB = os.path.join("assets", "samples", "store")     # hors du pack agrégé `local:samples` (racine seule)
KIT_SFZ = "kit.sfz"
_SAFE = re.compile(r"[^\w\-]+")
_AUDIO = (".wav", ".flac", ".ogg", ".aif", ".aiff")


# Les noms qu'un dossier ou un fichier ne peut pas porter sous Windows, quelle que soit l'extension (audit 2026-12-03,
# R7 : un pack « CON/NUL.wav » faisait échouer l'install, ou écrivait dans un périphérique).
_WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)", re.I)
PART_MAX = 100                                   # un composant de chemin : ENAMETOOLONG au-delà de ~255 octets


def _not_reserved(part):
    return "_" + part if _WIN_RESERVED.match(part) else part


def _safe(s, n=48):
    return _not_reserved(_SAFE.sub("-", str(s or "").strip().lower()).strip("-")[:n] or "x")


def slug_of(uid):
    return _safe(str(uid).split("store-lib-", 1)[-1].split(":", 1)[-1])


# ── le registre ────────────────────────────────────────────────────────────────────────────────────────────
def _read():
    try:
        with open(REG, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d):
    os.makedirs(os.path.dirname(REG), exist_ok=True)
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, REG)


def installed():
    """{uid: {title, license, creator, at, kits[], grooves[], samples[], sample_set}} — ce que chaque pack a construit."""
    return _read()


def by_object():
    """{("kit"|"groove"|"sample", id) : {pack, license, creator}} — l'index inverse, pour la synchro et la prise."""
    out = {}
    for uid, e in _read().items():
        tag = {"pack": uid, "license": e.get("license"), "creator": e.get("creator")}
        for kind, key in (("kit", "kits"), ("groove", "grooves"), ("sample", "samples")):
            for oid in e.get(key) or []:
                out[(kind, oid)] = tag
    return out


# ── les noms : pièce, couche, round robin (§2.2-2.3) ────────────────────────────────────────────────────────
_RR = re.compile(r"(?:^|[\s_\-.])(?:rr|rob|robin|roundrobin)\s*[_\-]?(\d+)$")
_LAYER = re.compile(r"(?:^|[\s_\-.])(?:v|vel|velo|velocity|layer)\s*[_\-]?(\d+)$")
_DYN_RANK = {"ghost": 0, "ppp": 1, "pp": 2, "p": 3, "soft": 2, "mp": 4, "med": 5, "medium": 5, "mf": 5,
             "f": 6, "hard": 7, "ff": 7, "fff": 8}
_DYN = re.compile(r"(?:^|[\s_\-.])(" + "|".join(sorted(_DYN_RANK, key=len, reverse=True)) + r")$")
_BARE = re.compile(r"[\s_\-.](\d{1,2})$")
# un chiffre nu derrière ces mots NOMME la pièce (« tom 2 », « crash 1 ») : ce n'est pas un round robin
_NUMBERED = ("tom", "crash", "floor", "rack", "cym", "cymbal", "ride", "perc", "conga", "bongo")


def parse_name(filename):
    """« Snare_Rim_v3_rr2.wav » → ("snare rim", 3, 2). (base, couche, rr) ; couche/rr None quand le nom n'en dit rien.
    Une couche nommée par une nuance (`_pp`, `_hard`) rend son rang (0 = ghost … 8 = fff)."""
    s = os.path.splitext(os.path.basename(str(filename)))[0].lower().strip()
    layer = rr = None
    for _ in range(4):
        if rr is None and (m := _RR.search(s)):
            rr, s = int(m.group(1)), s[:m.start()]
            continue
        if layer is None and (m := _LAYER.search(s)):
            layer, s = int(m.group(1)), s[:m.start()]
            continue
        if layer is None and (m := _DYN.search(s)) and s[:m.start()].strip(" _-."):
            layer, s = _DYN_RANK[m.group(1)], s[:m.start()]
            continue
        if rr is None and (m := _BARE.search(s)):
            before = re.sub(r"[\s_\-.]+", " ", s[:m.start()]).strip().split(" ")
            if before and before[-1] not in _NUMBERED and before[-1]:
                rr, s = int(m.group(1)), s[:m.start()]
                continue
        break
    base = re.sub(r"[\s_\-.]+", " ", s).strip()
    return base, layer, rr


def _peak_db(path):
    """Crête du fichier en dB (ffmpeg volumedetect), None si illisible. Remplacée dans les tests."""
    try:
        r = subprocess.run([C.ffmpeg(), "-hide_banner", "-nostats", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=60,
                           **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr or "")
    return float(m.group(1)) if m else None


def plan_kit(files):
    """files = [{path, name, piece?}] (les fichiers d'UN kit) → {groups: [{element|None, base, layers: [[path…]…]}],
    unknown: [base…], variants: [base…]}. Les couches de chaque groupe vont de la plus douce à la plus forte."""
    from .drumkits import ELEMENTS
    from .kit_import import _variant_score, guess_element
    groups = {}
    for f in files:
        base, layer, rr = parse_name(f["name"])
        el = f.get("piece") if f.get("piece") in ELEMENTS else guess_element(base)
        g = groups.setdefault((el, base), {"element": el, "base": base, "layers": {}})
        g["layers"].setdefault(layer, []).append((rr if rr is not None else 0, f["path"]))
    # une pièce = un élément : plusieurs bases pour le même élément (« snare a », « snare b ») -> la plus « batterie »
    # garde l'élément, les autres deviennent des variantes sur notes libres (dites, jamais jetées)
    by_el, variants = {}, []
    for g in groups.values():
        if g["element"]:
            by_el.setdefault(g["element"], []).append(g)
    for el, gs in by_el.items():
        gs.sort(key=lambda g: (-_variant_score(g["base"], el), g["base"]))
        for g in gs[1:]:
            g["element"] = None
            variants.append(g["base"])
    out = []
    for g in groups.values():
        layers = []
        for key, items in g["layers"].items():
            paths = [p for _rr, p in sorted(items)]
            peaks = [_peak_db(p) for p in paths]
            peak = max(peaks) if peaks and all(x is not None for x in peaks) else None
            layers.append((peak, key, paths))
        if all(p is not None for p, _k, _ps in layers):
            layers.sort(key=lambda t: (t[0], t[1] if t[1] is not None else 0))        # MESURÉ : du plus doux au plus fort
        else:
            layers.sort(key=lambda t: t[1] if t[1] is not None else 0)                 # sinon l'ordre du nom
        out.append({"element": g["element"], "base": g["base"], "layers": [ps for _p, _k, ps in layers]})
    out.sort(key=lambda g: (g["element"] is None, g["element"] or "", g["base"]))
    unknown = sorted(g["base"] for g in out if g["element"] is None and g["base"] not in variants)
    return {"groups": out, "unknown": unknown, "variants": sorted(variants)}


def _sfz_path(p):
    return p.replace("\\", "/")


def write_kit_sfz(plan, folder):
    """Écrit <folder>/kit.sfz en General MIDI depuis un plan (chemins relatifs au dossier). Rend (notes, left) : la
    table élément → note et les bases laissées faute de note libre. La règle des cases est celle de l'import SFZ."""
    from .kit_import import _gm_moves
    groups = plan["groups"]
    pieces = {g["element"]: i for i, g in enumerate(groups) if g["element"]}
    moves, notes, left_idx = _gm_moves(set(range(len(groups))), pieces)
    lines = ["// written by golem from a golem.fm store pack: General MIDI, layers ordered by measured level", ""]
    for i, g in enumerate(groups):
        keys = moves.get(i) or []
        n = len(g["layers"])
        for key in keys:
            lines.append(f"// {g['element'] or 'unrecognised'}: {g['base']}")
            for li, paths in enumerate(g["layers"]):
                lo, hi = 1 + li * 127 // n, (li + 1) * 127 // n
                vel = f" lovel={lo} hivel={hi}" if n > 1 else ""
                lines.append(f"<group> key={key}{vel}" + (f" seq_length={len(paths)}" if len(paths) > 1 else ""))
                for si, p in enumerate(paths):
                    seq = f" seq_position={si + 1}" if len(paths) > 1 else ""
                    lines.append(f"<region> sample={_sfz_path(os.path.relpath(p, folder))}{seq}")
            lines.append("")
    tmp = os.path.join(folder, KIT_SFZ + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.replace(tmp, os.path.join(folder, KIT_SFZ))
    return notes, [groups[i]["base"] for i in left_idx]


# ── l'installation (§3-4) ─────────────────────────────────────────────────────────────────────────────────
def _rel_path(asset):
    """Le chemin d'un asset DANS le pack, nettoyé composant par composant — jamais de « .. », jamais absolu."""
    raw = str(asset.get("path") or asset.get("filename") or asset.get("sha256") or "file").replace("\\", "/")
    parts = [p for p in raw.split("/") if p not in ("", ".", "..")]
    clean = [_not_reserved(re.sub(r"[^\w\-. ]+", "-", p).strip(" .")[:PART_MAX].strip(" .") or "x") for p in parts[-4:]]
    return os.path.join(*clean) if clean else "file"


def _kit_name(asset, pack):
    if asset.get("kit"):
        return str(asset["kit"])[:60]
    parts = [p for p in str(asset.get("path") or "").replace("\\", "/").split("/") if p]
    return parts[0][:60] if len(parts) > 1 else (pack.get("title") or "Kit")[:60]


def _folder_bytes(d):
    n = files = 0
    for root, _ds, fns in os.walk(d):
        for fn in fns:
            with contextlib.suppress(OSError):
                n += os.path.getsize(os.path.join(root, fn))
                files += 1
    return n, files


def _build_kit(uid, pack, kname, items, stage, tag):
    """Un kit du pack : depuis le .sfz du créateur s'il y en a un, sinon depuis les fichiers. Rend la fiche écrite."""
    from . import kits
    from .kit_import import GM_REV, _sfz_gm_doc, _wav_info, read
    kid = "drums-store-" + _safe(slug_of(uid), 30) + "-" + _safe(kname, 24)
    dest = os.path.join(SFZ_ROOT, kid[len("drums-"):])
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest, exist_ok=True)
    src_root = os.path.join(stage, "kits", _safe(kname))
    shutil.copytree(src_root, dest, dirs_exist_ok=True)
    rel = C.rel(dest).replace(os.sep, "/")
    nbytes, nfiles = _folder_bytes(dest)
    sr = bits = None
    for it in items:
        s, b = _wav_info(os.path.join(dest, it["rel"]))
        if s:
            sr, bits = s, b
            break
    doc = {"id": kid, "name": kname, "role": "drum", "engine": "sfz",
           "hint": ((pack.get("title") or "") + " · golem.fm store")[:80],
           "imported": {"at": int(time.time()), "from": f"store:{uid}", "bytes": nbytes, "files": nfiles,
                        "dir": rel, "sample_rate": sr, "bits": bits},
           "store": tag}
    sfzs = sorted(it["rel"] for it in items if it["rel"].lower().endswith(".sfz"))
    if sfzs:
        from .kit_import import sfz_outside
        r = read(dest)
        sfz_file = r.get("sfz_file") or sfzs[0]
        # le .sfz du CRÉATEUR ne lit et ne joue que les fichiers du pack (audit 2026-12-03, R2) : sinon le kit
        # n'existe pas — y compris un .sfz rangé plus bas que la racine, que read() ne regarde pas
        out = sfz_outside(os.path.join(dest, sfz_file), dest)
        if out:
            shutil.rmtree(dest, ignore_errors=True)
            raise RuntimeError("the creator's SFZ points outside the pack: " + ", ".join(out[:3]))
        doc.update({"notes": r.get("pieces") or {},
                    "notes_note": f"read in {r.get('pieces_src') or sfz_file} (the creator's SFZ)"
                                  + (" — unrecognised: " + ", ".join((r.get("unknown") or [])[:8]) if r.get("unknown") else "")})
        doc.update(_sfz_gm_doc(doc, rel + "/" + sfz_file))
        layers = None
        unrec = list(r.get("unknown") or [])
    else:
        audio = [{"path": os.path.join(dest, it["rel"]), "name": os.path.basename(it["rel"]), "piece": it.get("piece")}
                 for it in items if it["rel"].lower().endswith(_AUDIO)]
        if not audio:
            shutil.rmtree(dest, ignore_errors=True)
            raise ValueError("no audio file")
        plan = plan_kit(audio)
        notes, left = write_kit_sfz(plan, dest)
        unrec = plan["unknown"]
        note = "built from the store pack's files, General MIDI, layers ordered by measured level"
        if unrec:
            note += " — unrecognised (on free notes): " + ", ".join(unrec[:8])
        if plan["variants"]:
            note += " — variants on free notes: " + ", ".join(plan["variants"][:8])
        if left:
            note += " — no free note left for: " + ", ".join(left[:8])
        doc.update({"sfz": rel + "/" + KIT_SFZ, "notes": notes, "notes_note": note, "gm_rev": GM_REV})
        layers = max((len(g["layers"]) for g in plan["groups"]), default=0)
    res = kits.save_kit(doc, allow_drums=True)
    if not res.get("ok"):
        shutil.rmtree(dest, ignore_errors=True)
        raise ValueError(res.get("error"))
    k = res["kit"]
    return {"id": k["id"], "name": k["name"], "pieces": sorted((k.get("notes") or {}).keys()),
            "layers": layers, "unrecognised": unrec}


def _remove_objects(e):
    """Efface ce qu'une entrée du registre a construit. Rend le nombre d'objets retirés."""
    from . import grooves, kits
    n = 0
    for kid in e.get("kits") or []:
        if kits.delete_kit(kid).get("ok"):
            n += 1
    for gid in e.get("grooves") or []:
        with contextlib.suppress(Exception):
            if grooves.delete_groove(gid).get("ok"):
                n += 1
    for rel in e.get("samples") or []:
        p = os.path.join(C.ROOT, rel)
        if os.path.normpath(rel).startswith(SAMPLES_SUB) and os.path.isfile(p):
            os.remove(p)
            n += 1
    if e.get("sample_set"):
        from .routes_content import _SS_DIR
        with contextlib.suppress(OSError):
            os.remove(os.path.join(_SS_DIR, e["sample_set"] + ".json"))
    if e.get("slug"):
        d = os.path.join(C.ROOT, SAMPLES_SUB, e["slug"])
        if os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
    return n


def install(uid, pack, download):
    """Construit les objets d'un pack `sampleset`. `download(sha256, dest)` pose un blob. Tolère le partiel : un
    fichier refusé est sauté avec sa raison. Rend l'ack {kits, grooves, samples, sample_set?, skipped}."""
    from . import grooves, kits
    from .kit_import import _dl_dir
    slug = slug_of(uid)
    extra = pack.get("extra") or {}
    store = extra.get("store") if isinstance(extra.get("store"), dict) else {}
    tag = {"pack": uid, "license": store.get("license"), "creator": pack.get("creator") or store.get("creator")}
    assets = [a for a in pack.get("assets") or [] if isinstance(a, dict) and a.get("sha256")]
    if not assets:
        raise RuntimeError(f"pack {uid} has no assets")

    reg = _read()
    if uid in reg:                                         # réinstaller repart de zéro
        _remove_objects(reg.pop(uid))
        _write(reg)

    stage = os.path.join(_dl_dir(), "store-" + slug)
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage, exist_ok=True)
    skipped, kits_in, groove_in, samples_in, pads_in = [], {}, [], [], []
    try:
        for a in assets:
            nat = a.get("nature")
            name = a.get("filename") or os.path.basename(str(a.get("path") or "")) or a["sha256"][:12]
            if nat == "demo":
                skipped.append({"file": name, "reason": "demo: played on the store page, not installed"})
                continue
            if nat == "midi":
                skipped.append({"file": name, "reason": "melodic MIDI: nothing on the rack plays it yet"})
                continue
            if nat not in ("kit", "groove", "oneshot", "loop", "padkit"):
                skipped.append({"file": name, "reason": f"unknown nature {nat!r}"})
                continue
            if nat == "kit":
                kname = _kit_name(a, pack)
                parts = _rel_path(a).split(os.sep)
                inner = os.path.join(*parts[1:]) if len(parts) > 1 and not a.get("kit") else os.path.join(*parts)
                dest = os.path.join(stage, "kits", _safe(kname), inner)
            else:
                dest = os.path.join(stage, nat, _rel_path(a))
            try:                                           # un fichier refusé (nom, disque) saute SEUL (R7)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                download(a["sha256"], dest)
            except Exception as e:                         # un blob qui ne vient pas saute SEUL
                skipped.append({"file": name, "reason": f"download: {e}"})
                continue
            if nat == "kit":
                kits_in.setdefault(kname, []).append({"rel": os.path.relpath(dest, os.path.join(stage, "kits", _safe(kname))),
                                                      "piece": a.get("piece")})
            elif nat == "groove":
                groove_in.append((a, name, dest))
            elif nat == "padkit":
                pads_in.append((name, dest))
            else:
                samples_in.append((a, name, dest))

        built_kits, built_grooves, built_samples = [], [], []
        for kname, items in kits_in.items():
            try:
                built_kits.append(_build_kit(uid, pack, kname, items, stage, tag))
            except Exception as e:
                skipped.append({"file": kname, "reason": f"kit: {e}"})
        for name, dest in pads_in:
            with open(dest, "rb") as f:
                r = kits.import_kit(f.read())
            if r.get("ok"):
                built_kits.append({"id": r["kit"]["id"], "name": r["kit"].get("name"), "pads": True})
            else:
                skipped.append({"file": name, "reason": r.get("error")})
        hint = extra.get("kit_hint") or store.get("kit_hint")
        hint_id = next((k["id"] for k in built_kits if hint and k.get("name") == hint), None)
        for a, name, dest in groove_in:
            with open(dest, "rb") as f:
                data = f.read()
            use = a.get("use") if a.get("use") in grooves.USES else None
            # nommé par le pack : l'id d'un groove vient de son nom, et un « rock.mid » du store écraserait le groove
            # « rock » de l'utilisateur. Un id déjà pris n'est JAMAIS écrasé (ceux de ce pack sont déjà partis)
            gname = f"{pack.get('title') or slug} {os.path.splitext(name)[0]}"
            gid = grooves._safe_id(gname)
            if os.path.isfile(os.path.join(grooves.GROOVES_DIR, gid + ".mid")):
                skipped.append({"file": name, "reason": f"a groove named {gid!r} already exists on this golem"})
                continue
            r = grooves.install(gname + ".mid", data, use=use, pack=pack.get("title") or slug,
                                mapping=a.get("remap") if isinstance(a.get("remap"), dict) else None,
                                meta={"tempo": a.get("bpm"), "bars": a.get("bars"), "kit": hint_id,
                                      "genre": pack.get("style") or None})
            if r.get("ok"):
                built_grooves.append({"id": r["groove"]["id"], "name": r["groove"].get("name")})
            else:
                skipped.append({"file": name, "reason": r.get("error")})
        sdir = os.path.join(C.ROOT, SAMPLES_SUB, slug)
        for a, name, dest in samples_in:
            if not name.lower().endswith(kits._EXTS):
                skipped.append({"file": name, "reason": f"expected one of {', '.join(kits._EXTS)}"})
                continue
            os.makedirs(sdir, exist_ok=True)
            fn = _not_reserved(re.sub(r"[^\w\-. ]+", "-", os.path.basename(name)).strip(" .")[-PART_MAX:].strip(" .")
                               or a["sha256"][:12])
            out = os.path.join(sdir, fn)
            shutil.copyfile(dest, out)
            built_samples.append({"file": C.rel(out).replace(os.sep, "/"), "name": os.path.splitext(fn)[0]})
        sample_set = None
        if built_samples:
            from .routes_content import _SS_DIR, _write_json_atomic
            sample_set = "store-" + slug
            os.makedirs(_SS_DIR, exist_ok=True)
            _write_json_atomic(os.path.join(_SS_DIR, sample_set + ".json"),
                               {"name": pack.get("title") or slug, "samples": built_samples, "origin": "store",
                                "pack": uid, "store": tag})
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    reg = _read()
    reg[uid] = {"title": pack.get("title") or slug, "slug": slug, "license": tag["license"], "creator": tag["creator"],
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "kits": [k["id"] for k in built_kits], "grooves": [g["id"] for g in built_grooves],
                "samples": [s["file"] for s in built_samples], "sample_set": sample_set}
    _write(reg)
    with contextlib.suppress(Exception):
        from . import arrivals
        arrivals.note("kit-install")
    with contextlib.suppress(Exception):
        kits._sync_soon()
    log.info(f"{uid} : {len(built_kits)} kit(s), {len(built_grooves)} groove(s), {len(built_samples)} sample(s)"
             + (f", {len(skipped)} sauté(s)" if skipped else ""))
    ack = {"kits": built_kits, "grooves": built_grooves, "samples": len(built_samples), "skipped": skipped,
           "_log": f"store library « {pack.get('title') or slug} »: {len(built_kits)} kit(s), {len(built_grooves)} "
                   f"groove(s), {len(built_samples)} sample(s)" + (f", {len(skipped)} skipped" if skipped else "")}
    if sample_set:
        ack["sample_set"] = sample_set
    return ack


# ── la corbeille (§4) ─────────────────────────────────────────────────────────────────────────────────────
def remove(uid):
    """Efface ce qu'un pack a construit (pack mis à la corbeille sur golem.fm). Refusé pendant une prise."""
    from .state import state
    if (getattr(state, "perf", None) or {}).get("recording"):
        return {"ok": False, "reason": "rec"}
    reg = _read()
    e = reg.pop(uid, None)
    if e is None:
        return {"ok": False, "reason": "unknown"}
    n = _remove_objects(e)
    _write(reg)
    log.info(f"{uid} mis à la corbeille sur golem.fm : {n} objet(s) retiré(s) du rack")
    with contextlib.suppress(Exception):
        from . import kits
        kits._sync_soon()
    return {"ok": True, "removed": n}


def reconcile(manifest):
    """Après lecture du manifeste (avec ses packs à la corbeille) : un pack que golem.fm marque `trashed` efface ce
    qu'il a construit. Seulement sur une corbeille EXPLICITE — un pack absent du manifeste (autre compte appairé,
    réponse tronquée) ne touche à rien. Rend les uids retirés."""
    reg = _read()
    if not reg or not isinstance(manifest, dict):
        return []
    gone = []
    for p in manifest.get("packs") or []:
        uid = str((p or {}).get("uid") or "")
        if uid in reg and p.get("trashed"):
            if remove(uid).get("ok"):
                gone.append(uid)
    return gone


# ── la synchro (§5) ───────────────────────────────────────────────────────────────────────────────────────
def filter_packs(packs, blob_map=None):
    """Retire des packs à pousser ce que le store a construit : golem.fm détient déjà le pack. Le kit par son
    uid `local:kit-<id>`, le groove par `local:groove-<id>` ; les samples vivent sous assets/samples/store/, que le pack
    agrégé `local:samples` ne lit pas. Rend (packs, retirés)."""
    idx = by_object()
    if not idx:
        return packs, 0
    drop = {f"local:kit-{oid}" for (k, oid) in idx if k == "kit"} | {f"local:groove-{oid}" for (k, oid) in idx if k == "groove"}
    out = []
    for p in packs:
        if str(p.get("uid")) in drop:
            if blob_map is not None:
                for a in p.get("assets") or []:
                    blob_map.pop(a.get("sha256"), None)
            continue
        out.append(p)
    return out, len(packs) - len(out)


def rig_entries():
    """Ce que le rig-manifest dit des packs du store installés ici : [{pack, kits, grooves, samples}]."""
    return [{"pack": uid, "kits": e.get("kits") or [], "grooves": e.get("grooves") or [],
             "samples": len(e.get("samples") or [])} for uid, e in sorted(_read().items())]


# ── la prise (§6) ─────────────────────────────────────────────────────────────────────────────────────────
def _strings(x, out):
    if isinstance(x, str):
        out.add(x)
    elif isinstance(x, dict):
        for v in x.values():
            _strings(v, out)
    elif isinstance(x, list):
        for v in x:
            _strings(v, out)
    return out


def take_content(preset_ids):
    """Les objets du store qu'utilisent les presets joués pendant la prise : [{kind, id, store:{pack, license}}].
    Lu dans le preset ENTIER (blocs, scènes, Drum Machine) : un id de kit, de groove ou un chemin de sample du store
    qui y figure compte. [] = vérifié, aucun ; jamais None (l'absence du champ veut dire « prise d'avant »)."""
    idx = by_object()
    if not idx:
        return []
    from .store import load_preset
    seen = set()
    for pid in dict.fromkeys(p for p in preset_ids if p):
        with contextlib.suppress(Exception):
            _strings(load_preset(pid) or {}, seen)
    keys = set()
    for s in seen:
        for kind, oid in (("kit", s), ("groove", s), ("sample", s.replace("\\", "/"))):
            if (kind, oid) in idx:
                keys.add((kind, oid))
        g = os.path.splitext(os.path.basename(s))[0]
        if ("groove", g) in idx:
            keys.add(("groove", g))
    return [{"kind": k, "id": oid, "store": {"pack": idx[(k, oid)]["pack"], "license": idx[(k, oid)]["license"]}}
            for k, oid in sorted(keys)]
