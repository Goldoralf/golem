# SPDX-License-Identifier: GPL-3.0-or-later
"""Import d'un kit de BATTERIE par le rack — « + Add » dans Library ▸ Drums ▸ Drums (2026-10-11 ;
maquette mockups/drums-add.html, contrat docs/drums-kit.md §8).

Ce que ça rouvre : la porte fermée le 2026-09-18 (« importer une batterie : non »), aux conditions posées ce
jour-là — un kit DrumGizmo (drumkit.xml + midimap.xml + échantillons) ou un kit SFZ ; des gigaoctets ne passent
pas par un navigateur, donc LE RACK LIT un dossier de ce poste, une clé USB ou une URL ; la table pièce → note
se LIT dans le midimap (ou dans les clés du .sfz), elle n'est pas déclarée ; et le moteur doit exister sur CE
rack, sinon la feuille le dit et le bouton reste gris. Le kit installé est « this golem only » : seule sa CARTE
(nom, moteur, pièces, taille) part vers golem.fm (tones_sync : un kit sans échantillon = le JSON seul).

Trois temps, trois fonctions : `scan` (qu'y a-t-il à cet endroit), `read` (ce que le rack LIT dans le kit,
avant d'écrire quoi que ce soit) et `install` (copie + fiche kit). Les parseurs sont purs et testés
(tests/test_kit_import.py)."""
import os, re, sys, json, time, shutil, threading, uuid, struct
import xml.etree.ElementTree as ET

from . import config as C
from .golog import get as _get

log = _get("kit_import")

def _dest_root(engine):
    """Où un kit importé s'installe : library/drumkits/ (DrumGizmo) ou library/sfz/ (SFZ) — tous deux hors dépôt."""
    return os.path.join(C.ROOT, "library", "drumkits" if engine == "drumgizmo" else "sfz")


def _dl_dir():
    return os.path.join(C.ROOT, "library", ".import")       # téléchargements d'URL, extraits ici avant lecture
SCAN_MAX_DEPTH = 3
SCAN_MAX_HITS = 60
_AUDIO = (".wav", ".flac", ".ogg", ".aif", ".aiff")
_SAFE = re.compile(r"[^\w\-]+")


def _safe_id(s):
    return _SAFE.sub("-", str(s or "").strip().lower()).strip("-")[:60] or "kit"


# ── 1. LES PARSEURS (purs) ─────────────────────────────────────────────────────────────────────────────────

def parse_drumkit_xml(text):
    """drumkit.xml de DrumGizmo → {name, description, channels:[nom…], instruments:[{name, file}]}."""
    root = ET.fromstring(text)
    if root.tag.lower() != "drumkit":
        raise ValueError("not a DrumGizmo drumkit (root <%s>)" % root.tag)
    md = root.find("metadata")
    name = root.get("name") or (md.findtext("title") if md is not None else None) or ""
    desc = root.get("description") or (md.findtext("description") if md is not None else None) or ""
    channels = [c.get("name") for c in root.iter("channel") if c.get("name") and c.get("name") not in ()]
    # <channels> globales d'abord ; les <channel> d'un <instrument> sont des routages, pas des sorties
    glob_ch = root.find("channels")
    if glob_ch is not None:
        channels = [c.get("name") for c in glob_ch.findall("channel") if c.get("name")]
    instruments = [{"name": i.get("name") or "", "file": i.get("file") or ""}
                   for i in root.iter("instrument") if i.get("name")]
    return {"name": name.strip(), "description": desc.strip(), "channels": channels, "instruments": instruments}


def parse_midimap_xml(text):
    """midimap.xml de DrumGizmo → {note:int → nom d'instrument} (la PREMIÈRE table rencontrée par note)."""
    root = ET.fromstring(text)
    out = {}
    for m in root.iter("map"):
        try:
            note = int(m.get("note"))
        except (TypeError, ValueError):
            continue
        if 0 <= note <= 127 and m.get("instr") and note not in out:
            out[note] = m.get("instr")
    return out


def parse_midimap_multi(text):
    """midimap.xml → {note → [instruments…]} : TOUTES les tables d'une note (un kit superpose parfois deux couches sur
    une frappe) — ce qu'on réécrit en General MIDI doit garder chacune."""
    root = ET.fromstring(text)
    out = {}
    for m in root.iter("map"):
        try:
            note = int(m.get("note"))
        except (TypeError, ValueError):
            continue
        if 0 <= note <= 127 and m.get("instr") and m.get("instr") not in out.setdefault(note, []):
            out[note].append(m.get("instr"))
    return out


# ── UN KIT IMPORTÉ JOUE EN GENERAL MIDI (2026-11-15) ────────────────────────────────────────────────────────────────
# Les phrases des démos, les grooves de la bibliothèque et une batterie électronique envoient du GM. Un kit importé
# garde sinon la numérotation de SA bibliothèque (un kit hybride importé : grosse caisse sur 24, caisse claire sur 32) et un
# groove y tape à côté — « un kit qui n'en est pas un ». L'import réécrit donc la table : chaque pièce reconnue sur
# sa note GM (les mêmes que la batterie d'usine drums-aasimonster), le reste du kit (variantes, pièces sans case GM,
# noms inconnus) sur des notes LIBRES hors de la plage batterie GM (35..81) — rien n'est perdu, rien ne sonne dans
# une phrase GM par accident. La table d'origine reste sur le disque (`midimap_src`).
GM_NOTES = {"kick": (36, 35), "snare": (38,), "snare-xstick": (37,), "snare-rim": (40,),
            "hh-closed": (42,), "hh-pedal": (44,), "hh-open": (46,),
            "tom1": (48, 50), "tom2": (47,), "tom3": (45,), "tom4": (43, 41),
            "crash1": (49,), "crash2": (57,), "ride": (51,), "ride-edge": (59,), "ride-bell": (53,),
            "china": (52,), "splash": (55,)}
# une case GM dont le kit n'a pas la pièce prend la plus proche (un groove qui frappe la crash 2 sur un kit à une
# crash l'entend quand même) — la pièce elle-même reste absente de `notes`
GM_FALLBACK = {"kick": None, "snare-rim": "snare", "snare-xstick": "snare-rim", "hh-pedal": "hh-closed",
               "hh-open": "hh-closed", "tom2": "tom1", "tom3": "tom2", "tom4": "tom3", "crash2": "crash1",
               "ride-edge": "ride", "ride-bell": "ride", "china": "crash2", "splash": "crash1"}
GM_RANGE = range(35, 82)
# QUELLE VARIANTE pour une pièce GM (2026-11-15, entendu sur la démo rock d'un kit hybride importé : « un charley remplacé par un
# claquement de doigts ») : un kit hybride porte plusieurs instruments par pièce (hh__electronic_closed, hh__bow_closed…).
# La plus basse note gagnait — souvent la variante électronique. Une phrase GM attend une batterie : l'acoustique et le
# jeu « bow » d'abord, les variantes de boîte à rythmes / de genre ensuite, le bord (edge) après le corps.
_PREFER = ("acoustic", "bow", "natural", "room")
_AVOID = ("electronic", "electro", "trap", "dnb", "sleep", "industrial", "glitch", "808", "909", "lofi", "lo-fi", "synth")


def _variant_score(name, el=""):
    s = str(name or "").lower()
    # le bord est le jeu « normal » d'une china ; ailleurs, le corps passe avant le bord. La cloche n'est le bon jeu que
    # pour la ride-bell (china1__bell n'est pas une china)
    edge = (1 if el == "china" else -1) if "edge" in s else 0
    bell = -1 if "bell" in s and el != "ride-bell" else 0
    return (2 if any(k in s for k in _PREFER) else 0) - (2 if any(k in s for k in _AVOID) else 0) + edge + bell


def best_pieces(multi, pieces, extra):
    """{élément → note} : parmi toutes les notes reconnues pour un élément, la variante la plus « batterie » (score,
    puis la note la plus basse)."""
    out = {}
    for el, n0 in pieces.items():
        cands = [n0] + list((extra or {}).get(el) or [])
        out[el] = min(cands, key=lambda n: (-_variant_score((multi.get(n) or [""])[0], el), n))
    return out
_FREE = list(range(82, 128)) + list(range(34, -1, -1))


def _gm_src(el, pieces):
    """L'élément du kit qui joue la case GM de `el` : lui-même, sinon le plus proche (GM_FALLBACK), sinon None."""
    src, seen = el, set()
    while src and src not in pieces and src not in seen:
        seen.add(src)
        src = GM_FALLBACK.get(src)
    return src if src and src in pieces else None


def _gm_moves(in_kit, pieces):
    """Les notes du kit (un ensemble) + {élément → note} reconnus → ({note d'origine → [nouvelles notes]},
    {élément → nouvelle note}, [notes d'origine laissées faute de note libre]). Le cœur commun du midimap DrumGizmo
    et du .sfz : une pièce reconnue va sur sa (ses) case(s) GM, le reste sur des notes libres hors plage GM."""
    moves, notes, placed = {}, {}, {}                   # placed : note d'ORIGINE → sa nouvelle note (la 1re)
    for el, gm in GM_NOTES.items():
        src = _gm_src(el, pieces)
        if not src or pieces[src] not in in_kit:
            continue
        moves.setdefault(pieces[src], []).extend(gm)
        placed.setdefault(pieces[src], gm[0])
        if el in pieces:
            notes[el] = gm[0]
    free = list(_FREE)
    left = []
    rest = [pieces[el] for el in pieces if el not in notes] + sorted(in_kit)    # les pièces d'abord, puis le reste
    for n0 in rest:
        if n0 in placed or n0 not in in_kit:
            continue
        if not free:
            left.append(n0)
            continue
        placed[n0] = n = free.pop(0)
        moves[n0] = [n]
    for el, n0 in pieces.items():
        if el not in notes and n0 in placed:
            notes[el] = placed[n0]
    return moves, notes, left


def gm_remap(multi, pieces):
    """{note → [instr]} lu dans le kit + {élément → note} reconnus → ({note GM → [instr]}, {élément → note GM},
    [instruments laissés faute de note libre])."""
    moves, notes, left = _gm_moves({n for n, v in multi.items() if v}, pieces)
    out = {n: list(multi[n0]) for n0, ns in moves.items() for n in ns}
    return out, notes, [i for n0 in left for i in multi[n0]]


# ── LE FILET (2026-11-15) : une phrase GM jouée par un kit qui N'EST PAS en General MIDI ────────────────────────────
# Les démos, l'écoute d'un groove sur un kit et la boîte à rythmes envoient du GM. Un kit dont la table n'est pas GM
# (les batteries avldrums d'usine : tom 45, charleston ouverte 48, china 60 ; un .sfz qu'on n'a pas su réécrire) y
# tapait à côté — la note GM 48 (tom aigu) jouait le « swish » de charleston d'AVL. On traduit donc PAR LE NOM :
# note GM → élément (GM_NOTES inversé) → la note du kit pour cet élément, avec le même repli que GM_FALLBACK. Une
# note GM dont le kit n'a ni la pièce ni de voisine se tait (dans un kit non GM, elle frapperait n'importe quoi).
GM_ELEMENT = {n: el for el, ns in GM_NOTES.items() for n in ns}
# les autres notes GM des grooves (grooves.KIT_NOTES) : clap, tambourin, cowbell — pas d'élément propre ; un kit qui
# déclare un `aux1` (guess_element y range cloche, clap, tambourin) les joue là, sinon elles passent telles quelles
GM_EXTRA = {39: "aux1", 54: "aux1", 56: "aux1"}


def _gm_slots(el):
    """Les cases GM qu'un élément peut occuper : les siennes, puis celles de ses replis (une ride sans bord distinct
    tient aussi la case ride-edge 59 sur 51 : l'Aasimonster reste GM)."""
    out, src, seen = set(), el, set()
    while src and src not in seen:
        seen.add(src)
        out.update(GM_NOTES.get(src, ()))
        src = GM_FALLBACK.get(src)
    return out


def _clean_notes(notes):
    return {el: n for el, n in (notes or {}).items() if isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 127}


def is_gm(notes):
    """Un kit « est GM » quand chaque élément qui a une case GM est sur l'une des cases de sa famille (la sienne ou
    celle d'un repli). Les éléments sans case GM (charleston mi-ouverte, aux…) ne comptent pas. Sans table : GM."""
    return all(n in _gm_slots(el) for el, n in _clean_notes(notes).items() if el in GM_NOTES)


def gm_translation(notes):
    """{note GM → note du kit, ou None = se taire} pour un kit non GM ; {} pour un kit GM (rien ne bouge)."""
    notes = _clean_notes(notes)
    if is_gm(notes):
        return {}
    out = {}
    for n, el in sorted(GM_ELEMENT.items()):
        src = _gm_src(el, notes)
        t = notes[src] if src else None
        if t != n:
            out[n] = t
    for n, el in GM_EXTRA.items():
        if el in notes and notes[el] != n:
            out[n] = notes[el]
    return out


def translate_lines(lines, tr):
    """Lignes golem_preview (`n début fin canal note vél`, `c …`) passées par une traduction GM → kit : la note
    change, ou la ligne tombe (None). Sans traduction : les mêmes lignes, l'objet même."""
    if not tr:
        return lines
    out = []
    for ln in lines:
        p = ln.split()
        if len(p) == 6 and p[0] == "n" and p[4].isdigit() and int(p[4]) in tr:
            t = tr[int(p[4])]
            if t is None:
                continue
            p[4] = str(t)
            ln = " ".join(p)
        out.append(ln)
    return out


def midimap_xml(table):
    """{note → [instr]} → le texte d'un midimap.xml DrumGizmo."""
    from xml.sax.saxutils import quoteattr
    rows = [f'  <map note="{n}" instr={quoteattr(i)} />' for n in sorted(table) for i in table[n]]
    return "<?xml version='1.0' encoding='utf-8'?>\n<midimap>\n" + "\n".join(rows) + "\n</midimap>\n"


GM_MIDIMAP = "midimap-gm.xml"
# la version de la règle : un kit réécrit par une règle plus ancienne l'est de nouveau (2 = variantes acoustiques)
GM_REV = 3


def write_gm(dest_dir, src_midimap):
    """Écrit <dest_dir>/midimap-gm.xml depuis la table d'origine. Rend ({élément → note GM}, [laissés])."""
    with open(src_midimap, "r", encoding="utf-8", errors="replace") as f:
        multi = parse_midimap_multi(f.read())
    first = {n: v[0] for n, v in multi.items()}
    pieces, _unknown, extra = pieces_from_names(first)
    table, notes, left = gm_remap(multi, best_pieces(multi, pieces, extra))
    tmp = os.path.join(dest_dir, GM_MIDIMAP + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(midimap_xml(table))
    os.replace(tmp, os.path.join(dest_dir, GM_MIDIMAP))
    return notes, left


def _sfz_gm_doc(k, orig):
    """Les champs d'un kit SFZ importé après la règle GM : la copie GM écrite (`sfz` = elle, `sfz_src` = l'original,
    `notes` relues) — ou, quand la copie ne serait pas fidèle, l'original gardé et le pourquoi dans `notes_note` (le
    filet gm_translation traduit alors démos et grooves). `orig` : chemin relatif à la racine du .sfz d'origine."""
    res = write_sfz_gm(os.path.join(C.ROOT, orig))
    if res["ok"]:
        return {"sfz": os.path.dirname(orig) + "/" + GM_SFZ, "sfz_src": orig, "notes": res["notes"], "gm_rev": GM_REV,
                "notes_note": _gm_note(k.get("notes_note"), res["left"])}
    log.info("kit sfz %s : pas de copie GM (%s) — le filet traduit", orig, res["why"])
    note = re.sub(r" — kept its own note map .*$", "", k.get("notes_note") or "read at import")
    return {"sfz": orig, "sfz_src": None, "gm_rev": GM_REV,
            "notes_note": note + f" — kept its own note map ({res['why']}): demos and grooves are translated through the piece names"}


def remap_imported_gm():
    """Les kits DrumGizmo et SFZ importés réécrits par une règle plus ancienne (ou pas du tout) : réécrits depuis leur
    table d'origine (`midimap_src`, `sfz_src`). Rend leurs ids. Appelé au démarrage ; idempotent (`gm_rev`)."""
    from . import kits
    done = []
    for k in kits.list_kits():
        if k.get("factory") or k.get("engine") not in ("drumgizmo", "sfz") or not k.get("imported") \
                or k.get("gm_rev") == GM_REV:
            continue
        if k["engine"] == "sfz":
            orig = k.get("sfz_src") or k.get("sfz") or ""
            if not os.path.isfile(os.path.join(C.ROOT, orig)):
                continue
            doc = dict(k, **_sfz_gm_doc(k, orig))
        else:
            orig = k.get("midimap_src") or k.get("midimap") or ""
            src = os.path.join(C.ROOT, orig)
            if not os.path.isfile(src):
                continue
            notes, left = write_gm(os.path.dirname(src), src)
            doc = dict(k, midimap_src=orig, notes=notes, gm_rev=GM_REV,
                       midimap=os.path.dirname(k["midimap"]) + "/" + GM_MIDIMAP,
                       notes_note=_gm_note(k.get("notes_note"), left))
        res = kits.save_kit(doc, allow_drums=True)
        if res.get("ok"):
            done.append(k["id"])
            log.info("kit %s : table réécrite en General MIDI", k["id"])
        else:
            log.warning("kit %s : réécriture GM refusée (%s)", k["id"], res.get("error"))
    if done:
        kits._sync_soon()
    return done


def _gm_note(note, left):
    if "rewritten in General MIDI" in (note or ""):       # déjà dit (une règle plus récente réécrit le même kit)
        return re.sub(r" — no free note left for: .*$", "", note) + (f" — no free note left for: {', '.join(left[:8])}" if left else "")
    base = re.sub(r"^read in (.+?) at import",r"read in \1 at import, rewritten in General MIDI", note or "") \
        or "rewritten in General MIDI at import"
    return base + (f" — no free note left for: {', '.join(left[:8])}" if left else "")


# le nom d'une pièce → un élément de drumkits.ELEMENTS. Lu dans le NOM (midimap, fichier d'échantillon) :
# « Snare », « HiHat_Open », « Tom2-Rim », « 36-Kick »… Ce qu'on ne reconnaît pas rend None, et c'est dit.
_TOM_WORDS = {"hi": 1, "high": 1, "mid": 2, "low": 3, "floor": 3, "lowfloor": 4}


def guess_element(name, crash_seen=0):
    s = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()
    if not s:
        return None
    w = s.split()
    has = lambda *ks: any(k in s for k in ks)
    if has("kick", "bass drum", "bassdrum") or "bd" in w or "kck" in w:
        return "kick"
    if has("xstick", "x stick", "cross stick", "crossstick", "sidestick", "side stick"):
        return "snare-xstick"
    if has("rimshot") and not has("tom"):
        return "snare-rim"
    if has("rim") and has("cross") and not has("tom"):       # « rim1__cross » : le cross-stick d'une caisse claire
        return "snare-xstick"
    if has("snare", "snr") or "sd" in w or "sn" in w:
        if has("rim"):
            return "snare-rim"
        if has("cross", "side"):
            return "snare-xstick"
        return "snare"
    if has("hihat", "hi hat", "hat") or "hh" in w:
        if has("pedal", "foot", "chick", "stomp"):
            return "hh-pedal"
        if has("half", "semi", "mid", "loose"):
            return "hh-half"
        if has("splash"):
            return "hh-splash"
        if has("open", "opn"):
            return "hh-open-edge" if has("edge") else "hh-open"
        return "hh-closed-edge" if has("edge") else "hh-closed"
    if has("tom"):
        n = None
        m = re.search(r"tom\s*(\d)", s)
        compact = s.replace(" ", "")
        if m:
            n = int(m.group(1))
        elif "lowfloor" in compact or "floor2" in compact:
            n = 4
        elif "floor" in compact or "low" in compact:
            n = 3
        elif "mid" in compact:
            n = 2
        elif "high" in compact or "hi" in w:
            n = 1
        n = min(4, max(1, n or 1))
        return f"tom{n}-rim" if has("rim") else f"tom{n}"
    if has("ride"):
        return "ride-bell" if has("bell") else "ride-edge" if has("edge") else "ride"
    if has("china"):
        return "china"
    if has("splash"):
        return "splash"
    if has("crash"):
        m = re.search(r"crash\s*(\d)", s)
        n = int(m.group(1)) if m else (crash_seen + 1)
        n = 1 if n < 2 else 2
        return f"crash{n}-edge" if has("edge") else f"crash{n}"
    if has("cowbell", "bell", "block", "tamb", "clap", "stick", "perc"):
        return "aux1"
    return None


def pieces_from_names(note_names):
    """{note → nom} → ({element → note}, [noms non reconnus]). Une pièce ne prend qu'UNE note (la plus basse
    rencontrée) : les variantes d'une même pièce (deux charlestons fermés) restent dans `extra`."""
    pieces, unknown, extra, crash_seen = {}, [], {}, 0
    for note in sorted(note_names):
        nm = note_names[note]
        el = guess_element(nm, crash_seen)
        if el is None:
            unknown.append(f"{nm} ({note})")
            continue
        if el.startswith("crash") and el not in pieces:
            crash_seen += 1
        if el in pieces:
            extra.setdefault(el, []).append(note)
        else:
            pieces[el] = note
    return pieces, unknown, extra


# ── SFZ : les régions, avec #include, default_path, et l'héritage <global>/<master>/<group>/<region> ──
_SFZ_HDR = re.compile(r"<(global|master|group|region|control|curve|effect)>", re.I)
_SFZ_OPC = re.compile(r"([A-Za-z0-9_]+)=")


def parse_sfz(text, base_dir=None, _depth=0, _reader=None):
    """Le texte d'un .sfz → (régions [{opcodes…}], default_path). `_reader(path)` lit un #include ; sans
    lecteur les #include sont ignorés. Les opcodes d'un <region> héritent de <group>, <master>, <global>."""
    regions, default_path = [], ""
    ctx = {"global": {}, "master": {}, "group": {}}
    cur = None
    # commentaires // et /* */ retirés, puis les #include dépliés
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    lines = []
    for raw in text.splitlines():
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue
        m = re.match(r'#include\s+"([^"]+)"', line)
        if m:
            inc = m.group(1)
            if _reader and _depth < 8:
                try:
                    sub, _dp = parse_sfz(_reader(inc), base_dir, _depth + 1, _reader)
                    regions.extend(sub)
                except Exception as e:                                   # un include absent n'annule pas le kit
                    log.warning("sfz #include %s : %s", inc, e)
            continue
        if line.startswith("#"):
            continue
        lines.append(line)
    body = "\n".join(lines)
    # découpe par en-têtes <…>
    pos, parts = 0, []
    for m in _SFZ_HDR.finditer(body):
        parts.append((None, body[pos:m.start()]))
        pos = m.end()
        parts.append((m.group(1).lower(), None))
    parts.append((None, body[pos:]))
    kind = None
    def close():
        if kind == "region" and cur is not None:
            regions.append({**ctx["global"], **ctx["master"], **ctx["group"], **cur})
    for hdr, chunk in parts:
        if hdr is not None:
            close()
            kind, cur = hdr, {}
            if hdr in ("global", "master", "group"):
                ctx[hdr] = {}
                if hdr == "global":
                    ctx["master"], ctx["group"] = {}, {}
                elif hdr == "master":
                    ctx["group"] = {}
            continue
        if chunk is None or kind is None:
            continue
        # opcodes : clé=valeur, la valeur court jusqu'à la clé suivante (un chemin peut porter des espaces)
        keys = list(_SFZ_OPC.finditer(chunk))
        for i, k in enumerate(keys):
            v = chunk[k.end():keys[i + 1].start() if i + 1 < len(keys) else len(chunk)].strip()
            key = k.group(1).lower()
            if kind == "control":
                if key == "default_path":
                    default_path = v
                continue
            if kind in ("global", "master", "group"):
                ctx[kind][key] = v
            elif kind == "region":
                cur[key] = v
    close()
    return regions, default_path


def _note_of(v):
    """Un opcode de note SFZ : nombre, ou nom (c4, f#2, bb1 — c4 = 60 chez sfizz)."""
    s = str(v or "").strip().lower()
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    m = re.fullmatch(r"([a-g])([#b]?)(-?\d+)", s)
    if not m:
        return None
    base = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[m.group(1)]
    base += 1 if m.group(2) == "#" else -1 if m.group(2) == "b" else 0
    return (int(m.group(3)) + 1) * 12 + base


def sfz_note_names(regions):
    """Régions SFZ → {note → nom lisible} : la note d'une région est `key`, sinon `lokey` (= `pitch_keycenter`
    quand lokey==hikey) ; le nom vient du NOM de fichier de l'échantillon, puis de `region_label`/`group_label`."""
    out = {}
    for r in regions:
        note = _note_of(r.get("key")) if r.get("key") is not None else _note_of(r.get("lokey"))
        if note is None and r.get("pitch_keycenter") is not None:
            note = _note_of(r.get("pitch_keycenter"))
        if note is None or not (0 <= note <= 127) or note in out:
            continue
        nm = r.get("region_label") or r.get("group_label") or r.get("global_label") or ""
        if not nm and r.get("sample"):
            nm = os.path.splitext(os.path.basename(str(r["sample"]).replace("\\", "/")))[0]
        out[note] = nm or f"note {note}"
    return out


# ── SFZ en General MIDI (2026-11-15) : une COPIE à plat du .sfz, à côté de l'original ───────────────────────────────
# Même règle que le midimap DrumGizmo (_gm_moves). La copie est À PLAT : #include dépliés à leur place, #define
# remplacés, chaque <region> porte tous ses opcodes hérités (<global>/<master>/<group>) — on ne réécrit pas des clés
# héritées à travers des fichiers. Elle vit dans le MÊME dossier : default_path et les chemins d'échantillons restent
# relatifs au même endroit. Ce qu'on ne sait pas réécrire juste (une région sur plusieurs touches, des keyswitches,
# un note_offset, <curve>/<effect>) : le kit garde sa table, et le filet (gm_translation) traduit démos et grooves.
GM_SFZ = "kit-gm.sfz"
_SFZ_UNSUPPORTED_CTL = ("note_offset", "octave_offset")


class _SfzNotGm(ValueError):
    pass


def _sfz_expand(text, reader, depth=0, defines=None):
    """Le texte d'un .sfz, #include dépliés à leur place et #define remplacés ; commentaires retirés."""
    defines = {} if defines is None else defines
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    out = []
    for raw in text.splitlines():
        line = raw.split("//", 1)[0].strip()
        for k in sorted(defines, key=len, reverse=True):
            line = line.replace(k, defines[k])
        if not line:
            continue
        m = re.match(r"#define\s+(\$\w+)\s+(.*)$", line)
        if m:
            defines[m.group(1)] = m.group(2).strip()
            continue
        m = re.match(r'#include\s+"([^"]+)"', line)
        if m:
            if depth >= 8:
                raise _SfzNotGm("#include nested too deep")
            try:
                sub = reader(m.group(1))
            except OSError as e:
                raise _SfzNotGm(f"#include {m.group(1)} unreadable ({e.__class__.__name__})")
            out.append(_sfz_expand(sub, reader, depth + 1, defines))
            continue
        if line.startswith("#"):
            continue
        out.append(line)
    return "\n".join(out)


# ── UN KIT NE LIT QUE SON DOSSIER (audit 2026-12-03, lot A, R2) ──────────────────────────────────────────────────
# Un .sfz venu d'ailleurs (le store de golem.fm, une URL) est écrit par un TIERS. Mesuré le 2026-12-03 : un
# `#include "/chemin/absolu"` ou `"../../x"` était lu et son contenu RECOPIÉ dans kit-gm.sfz ; un `sample=../../..`
# restait tel quel, et sfizz l'aurait joué — puis `groove-render` envoie le clip rendu à golem.fm. Désormais un
# #include ne se lit que DANS la racine du kit, et un kit dont un échantillon ou un default_path en sort est refusé.
def _inside(root, path):
    r, p = os.path.realpath(root), os.path.realpath(path)
    return p == r or p.startswith(r + os.sep)


def _kit_root(path):
    """La racine du kit qui contient `path` : le premier dossier sous library/sfz/ ou library/drumkits/ ; ailleurs
    (un dossier choisi, pas encore copié), le dossier du fichier."""
    p = os.path.abspath(path)
    for base in (_dest_root("sfz"), _dest_root("drumgizmo")):
        b = os.path.abspath(base)
        if p.startswith(b + os.sep):
            return os.path.join(b, os.path.relpath(p, b).split(os.sep)[0])
    return os.path.dirname(p)


def _confined_reader(folder, root):
    """Le lecteur d'#include d'un .sfz : relatif au dossier du fichier, jamais hors de `root` (OSError sinon)."""
    def reader(inc):
        p = os.path.join(folder, str(inc).replace("\\", "/"))
        if not _inside(root, p):
            raise OSError(f"#include outside the kit: {str(inc)[:80]}")
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    return reader


def sfz_outside(sfz_path, root=None):
    """Ce qu'un .sfz référence HORS de la racine du kit (`root`, défaut : son dossier) : [« #include x » |
    « sample=x » | « default_path=x »], vide si tout reste dedans. Un générateur (`sample=*sine`) n'est pas un fichier."""
    folder = os.path.dirname(os.path.abspath(sfz_path))
    root = root or folder
    bad = []

    def reader(inc):
        p = os.path.join(folder, str(inc).replace("\\", "/"))
        if not _inside(root, p):
            bad.append(f"#include {str(inc)[:80]}")
            return ""
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""                                    # un include absent ne lit rien hors du kit
    with open(sfz_path, "r", encoding="utf-8", errors="replace") as f:
        raw = f.read()
    try:
        text = _sfz_expand(raw, reader)
    except _SfzNotGm as e:                               # trop profond : on ne sait pas ce qu'il lirait
        return bad + [str(e)]
    text = _SFZ_HDR.sub("\n", text)
    keys = list(_SFZ_OPC.finditer(text))
    samples, dpaths = [], [""]
    for i, k in enumerate(keys):
        v = text[k.end():keys[i + 1].start() if i + 1 < len(keys) else len(text)].strip().replace("\\", "/")
        name = k.group(1).lower()
        if name == "default_path":
            if os.path.isabs(v) or re.match(r"^[A-Za-z]:", v) or not _inside(root, os.path.join(folder, v)):
                bad.append(f"default_path={v[:80]}")
            else:
                dpaths.append(v)
        elif name == "sample" and v and not v.startswith("*"):
            samples.append(v)
    for s in samples:
        if os.path.isabs(s) or re.match(r"^[A-Za-z]:", s) or any(
                not _inside(root, os.path.join(folder, dp, s)) for dp in dpaths):
            bad.append(f"sample={s[:80]}")
    return bad


def _sfz_key(lvl):
    """`key=N` d'un niveau = lokey=hikey=pitch_keycenter=N (un pitch_keycenter explicite du même niveau l'emporte) :
    déplié niveau par niveau, une région `key=24` sous un <group> `lokey=40 hikey=40` reste bien sur 24."""
    if "key" not in lvl:
        return lvl
    d = {k: v for k, v in lvl.items() if k != "key"}
    d["lokey"] = d["hikey"] = lvl["key"]
    d.setdefault("pitch_keycenter", lvl["key"])
    return d


def _sfz_flat(body):
    """Le texte déplié → [("control", {opcodes}) | ("region", {opcodes hérités compris})], dans l'ordre."""
    items, ctx, kind, cur = [], {"global": {}, "master": {}, "group": {}}, None, None
    pos, parts = 0, []
    for m in _SFZ_HDR.finditer(body):
        parts.append((None, body[pos:m.start()]))
        pos = m.end()
        parts.append((m.group(1).lower(), None))
    parts.append((None, body[pos:]))

    def close():
        if kind == "region" and cur is not None:
            r = {}
            for lvl in (ctx["global"], ctx["master"], ctx["group"], cur):
                r.update(_sfz_key(lvl))
            items.append(("region", r))
        elif kind == "control" and cur:
            items.append(("control", cur))
    for hdr, chunk in parts:
        if hdr is not None:
            close()
            if hdr in ("curve", "effect"):
                raise _SfzNotGm(f"<{hdr}> sections")
            kind, cur = hdr, {}
            if hdr in ("global", "master", "group"):
                ctx[hdr] = {}
                if hdr == "global":
                    ctx["master"], ctx["group"] = {}, {}
                elif hdr == "master":
                    ctx["group"] = {}
            continue
        if not chunk or kind is None:
            if chunk and chunk.strip() and kind is None:
                raise _SfzNotGm("opcodes outside any section")
            continue
        keys = list(_SFZ_OPC.finditer(chunk))
        for i, k in enumerate(keys):
            v = chunk[k.end():keys[i + 1].start() if i + 1 < len(keys) else len(chunk)].strip()
            key = k.group(1).lower()
            if kind in ("global", "master", "group"):
                ctx[kind][key] = v
            else:
                cur[key] = v
    close()
    return items


def _sfz_region_note(r):
    """La touche UNIQUE d'une région (key, ou lokey == hikey) ; sinon _SfzNotGm."""
    if any(k.startswith("sw_") for k in r):
        raise _SfzNotGm("keyswitches (sw_*)")
    lo, hi = _note_of(r.get("lokey")), _note_of(r.get("hikey"))       # key= déjà déplié (_sfz_key)
    n = lo if lo is not None and lo == hi else None
    if n is None or not 0 <= n <= 127:
        raise _SfzNotGm("a region spans several keys")
    return n


def sfz_gm(text, reader):
    """Le texte d'un .sfz → (texte de la copie GM, {élément → note}, [noms laissés faute de note libre]).
    _SfzNotGm (ValueError) quand la copie ne serait pas fidèle — le kit garde alors sa table."""
    items = _sfz_flat(_sfz_expand(text, reader))
    regions = []
    for kind, ops in items:
        if kind == "control" and any(k in ops for k in _SFZ_UNSUPPORTED_CTL):
            raise _SfzNotGm("note_offset / octave_offset")
        if kind == "region":
            regions.append((_sfz_region_note(ops), ops))
    if not regions:
        raise _SfzNotGm("no region")
    names = sfz_note_names([dict(ops, key=str(n), lokey=None) for n, ops in regions])
    multi = {n: [nm] for n, nm in names.items()}
    pieces, _unknown, extra = pieces_from_names(names)
    moves, notes, left = _gm_moves(set(names), best_pieces(multi, pieces, extra))
    out = ["// golem: General MIDI copy of this kit, written at import (bridge/kit_import.py, sfz_gm).",
           "// Do not edit: the original sits next to it (the kit's sfz_src) and this copy is rebuilt from it."]
    # les <control> restent à leur place parmi les régions (un default_path peut changer en cours de fichier)
    ri = 0
    for kind, ops in items:
        if kind == "control":
            out.append("<control>")
            out += [f"{k}={v}" for k, v in ops.items()]
            continue
        n0, r = regions[ri]
        ri += 1
        pk = r.get("pitch_keycenter")
        pkn = _note_of(pk) if pk is not None else 60     # le centre par défaut du format (key= l'a déjà posé)
        for n in moves.get(n0, []):                      # une note laissée (plus de note libre) : sa région tombe
            body = {k: v for k, v in r.items() if k not in ("key", "lokey", "hikey", "pitch_keycenter")}
            out.append("<region>")
            out.append(f"lokey={n}")
            out.append(f"hikey={n}")
            if pkn is None:                              # pitch_keycenter=sample : tel quel
                out.append(f"pitch_keycenter={pk}")
            else:
                c = n + pkn - n0                         # le même écart touche → centre : la même hauteur
                if not 0 <= c <= 127:
                    if str(r.get("pitch_keytrack", "100")).strip() not in ("0", "0.0"):
                        raise _SfzNotGm("a pitch centre would leave 0..127")
                    c = max(0, min(127, c))
                out.append(f"pitch_keycenter={c}")
            out += [f"{k}={v}" for k, v in body.items()]
    return "\n".join(out) + "\n", notes, [names[n] for n in left]


def write_sfz_gm(src_sfz):
    """Écrit <dossier>/kit-gm.sfz depuis le .sfz d'origine. Rend {ok, notes, left, path} ou {ok: False, why}."""
    folder = os.path.dirname(src_sfz)
    if os.path.basename(src_sfz) == GM_SFZ:
        return {"ok": False, "why": f"the kit's own file is named {GM_SFZ}"}

    reader = _confined_reader(folder, _kit_root(src_sfz))      # jamais hors du kit (R2)
    try:
        with open(src_sfz, "r", encoding="utf-8", errors="replace") as f:
            text, notes, left = sfz_gm(f.read(), reader)
    except _SfzNotGm as e:
        return {"ok": False, "why": str(e)}
    except OSError as e:
        return {"ok": False, "why": f"unreadable ({e.__class__.__name__})"}
    dst = os.path.join(folder, GM_SFZ)
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, dst)
    return {"ok": True, "notes": notes, "left": left, "path": dst}


# ── 2. LIRE UN DOSSIER ─────────────────────────────────────────────────────────────────────────────────────

def _wav_info(path):
    """(sample_rate, bits) d'un .wav ou .flac, lu dans l'en-tête ; (None, None) sinon."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
        if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
            i = head.find(b"fmt ")
            if i >= 0 and len(head) >= i + 24:
                _fmt, ch, sr, _br, _ba, bits = struct.unpack_from("<HHIIHH", head, i + 8)
                return sr, bits
        if head[:4] == b"fLaC" and len(head) >= 26:
            b = head[18:26]                                               # STREAMINFO : sr 20 bits, ch 3, bps 5
            v = int.from_bytes(b[0:4], "big")
            sr = v >> 12
            bits = ((v >> 4) & 0x1F) + 1
            return sr, bits
    except OSError:
        pass
    return None, None


def folder_stats(path, limit_probe=8):
    """Taille, nombre de fichiers, fréquence/bits (lus dans les premiers échantillons) d'un dossier."""
    total, files, probed, sr, bits = 0, 0, 0, None, None
    # parcours TRIÉ : os.walk rend l'ordre du système de fichiers (ext4 : l'ordre de hachage), et « les premiers
    # échantillons » changeaient d'un dossier à l'autre — kick1.wav (48 kHz) ou kick2.wav (44,1 kHz) en premier
    # selon le tmp du runner (tests/test_kit_import.py, rouge une fois sur deux sur ubuntu-24.04, 2026-10-19)
    for root, dirs, fns in os.walk(path):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fn in sorted(fns):
            p = os.path.join(root, fn)
            try:
                total += os.path.getsize(p)
            except OSError:
                continue
            files += 1
            if probed < limit_probe and fn.lower().endswith(_AUDIO):
                s, b = _wav_info(p)
                if s:
                    probed += 1
                    sr, bits = sr or s, bits or b
    return {"bytes": total, "files": files, "sample_rate": sr, "bits": bits}


def _find_drumkit_xml(folder):
    """Le drumkit.xml d'un dossier DrumGizmo (n'importe quel .xml dont la racine est <drumkit>) et son midimap."""
    kit, midimap = None, None
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None, None
    for fn in names:
        if not fn.lower().endswith(".xml"):
            continue
        p = os.path.join(folder, fn)
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                head = f.read(4000)
        except OSError:
            continue
        if re.search(r"<drumkit[\s>]", head) and kit is None:
            kit = p
        elif re.search(r"<midimap[\s>]", head) and midimap is None:
            midimap = p
    return kit, midimap


def scan(root, max_depth=SCAN_MAX_DEPTH):
    """Ce qui ressemble à un kit sous `root` : [{path, engine, name}] — un dossier DrumGizmo (drumkit + midimap)
    ou un fichier .sfz. Profondeur bornée, dossiers cachés ignorés, `SCAN_MAX_HITS` au plus."""
    root = os.path.abspath(root)
    hits = []
    if not os.path.isdir(root):
        return hits
    base_depth = root.rstrip(os.sep).count(os.sep)
    for cur, dirs, fns in os.walk(root):
        depth = cur.rstrip(os.sep).count(os.sep) - base_depth
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in ("$recycle.bin", "system volume information"))
        if depth >= max_depth:
            dirs[:] = []
        kit, mm = _find_drumkit_xml(cur)
        if kit and mm:
            hits.append({"path": cur, "engine": "drumgizmo", "name": _dg_name(kit) or os.path.basename(cur)})
            dirs[:] = []                                                  # un kit n'en contient pas un autre
        else:
            for fn in sorted(fns):
                if fn.lower().endswith(".sfz"):
                    hits.append({"path": os.path.join(cur, fn), "engine": "sfz", "name": os.path.splitext(fn)[0]})
        if len(hits) >= SCAN_MAX_HITS:
            break
    return hits[:SCAN_MAX_HITS]


def _dg_name(kit_xml):
    try:
        with open(kit_xml, "r", encoding="utf-8", errors="replace") as f:
            return parse_drumkit_xml(f.read()).get("name") or ""
    except Exception:
        return ""


_MIC_GROUPS = (("kick", ("kick", "bd", "bass")), ("snare", ("snare", "sn", "sd")), ("toms", ("tom", "floor")),
               ("oh", ("oh", "overhead", "over")), ("room", ("room", "amb", "ambience", "ambient")),
               ("cym", ("hh", "hihat", "hat", "ride", "crash", "cym", "china", "splash")), ("trig", ("trig", "trigger")))


def _mix_from_channels(channels):
    """Les canaux d'un drumkit.xml → le `mix` d'usine d'un kit (docs/drums-kit.md, kits.MIC_GROUPS) : groupe
    lu dans le nom, panoramique L/R lu dans le nom, 0 dB partout, les triggers coupés."""
    mix = []
    for i, nm in enumerate(channels[:16]):
        s = re.sub(r"[^a-z0-9]+", " ", nm.lower()).strip()
        w = s.split()
        group = "other"
        for g, keys in _MIC_GROUPS:
            if any(k in w or k in s.replace(" ", "") for k in keys):
                group = g
                break
        pan = 0.0
        if s in ("left", "l", "stereo l", "mix l"):        # une paire stéréo déjà mixée : tout à gauche / à droite
            pan = -1.0
        elif s in ("right", "r", "stereo r", "mix r"):
            pan = 1.0
        elif s.endswith(" l") or " left" in s or s.endswith("l") and len(w) == 1 and len(s) > 2 and s[-2:] in ("hl", "ml"):
            pan = -0.9
        elif s.endswith(" r") or " right" in s or s.endswith("r") and len(w) == 1 and len(s) > 2 and s[-2:] in ("hr", "mr"):
            pan = 0.9
        short = "".join(x[0] for x in w[:3]).upper()[:5] or str(i + 1)
        mix.append({"ch": i + 1, "name": nm[:24], "short": short, "group": group,
                    "gain": -60.0 if group == "trig" else 0.0, "pan": pan})
    return mix


def _os_note(engine):
    if engine == "drumgizmo":
        return "DrumGizmo runs on Linux only — this kit would be silent on Windows / macOS"
    if engine == "sfz":
        return "sfizz runs on Linux, Windows and macOS"
    return ""


def availability(engine):
    """(available: bool|None, why) du MOTEUR sur cette machine, par l'inventaire REAPER (kits.availability)."""
    from . import kits, blockstatus
    inv = blockstatus.inventory()
    if engine == "sfz":
        if not inv or inv.get("error"):
            return None, "REAPER inventory not read yet"
        names = inv.get("names") or set()
        return (True, None) if any(str(n).startswith("sfizz") for n in names) else (False, "sfizz is not in REAPER's plugin list — not installed, or REAPER not restarted since")
    if engine == "drumgizmo":
        return kits.availability({"engine": "drumgizmo"}, inv)
    return None, None


def read(path):
    """Ce que le rack LIT dans un kit, avant d'écrire quoi que ce soit : {ok, name, engine, path, pieces,
    pieces_src, unknown, extra, mics, bytes, files, sample_rate, bits, free_bytes, available, why, os_note,
    id, dest, exists}. Un chemin de .sfz lit SON dossier (les échantillons sont relatifs au fichier)."""
    path = os.path.abspath(str(path or ""))
    if not os.path.exists(path):
        return {"ok": False, "error": "no such file or folder"}
    t0 = time.time()
    doc = {"ok": True, "path": path}
    if os.path.isfile(path) and path.lower().endswith(".sfz"):
        folder, sfz = os.path.dirname(path), path
        engine = "sfz"
    elif os.path.isdir(path):
        kit, mm = _find_drumkit_xml(path)
        if kit:
            folder, engine = path, "drumgizmo"
            if not mm:
                return {"ok": False, "error": "DrumGizmo kit without a midimap.xml — the rack cannot learn which note plays which piece"}
        else:
            sfzs = [fn for fn in sorted(os.listdir(path)) if fn.lower().endswith(".sfz")]
            if not sfzs:
                return {"ok": False, "error": "no drumkit.xml and no .sfz here — pick the kit's folder (DrumGizmo) or its .sfz file"}
            folder, sfz, engine = path, os.path.join(path, sfzs[0]), "sfz"
            if len(sfzs) > 1:
                doc["sfz_choices"] = sfzs
    else:
        return {"ok": False, "error": "pick a folder (DrumGizmo) or a .sfz file"}
    doc["engine"], doc["folder"] = engine, folder
    try:
        if engine == "drumgizmo":
            with open(kit, "r", encoding="utf-8", errors="replace") as f:
                dk = parse_drumkit_xml(f.read())
            with open(mm, "r", encoding="utf-8", errors="replace") as f:
                table = parse_midimap_xml(f.read())
            pieces, unknown, extra = pieces_from_names(table)
            doc.update({"name": dk["name"] or os.path.basename(folder), "description": dk["description"],
                        "mics": len(dk["channels"]), "channels": dk["channels"], "instruments": len(dk["instruments"]),
                        "drumkit_xml": os.path.basename(kit), "midimap_xml": os.path.basename(mm),
                        "pieces_src": "midimap.xml"})
        else:
            # un kit qui pointe hors de son dossier n'est pas lu plus loin (audit 2026-12-03, R2)
            out = sfz_outside(sfz, folder)
            if out:
                return {"ok": False, "error": "this kit points to files outside its folder ("
                                              + ", ".join(out[:3]) + ") — golem does not install it"}
            reader = _confined_reader(folder, folder)
            with open(sfz, "r", encoding="utf-8", errors="replace") as f:
                regions, default_path = parse_sfz(f.read(), folder, 0, reader)
            table = sfz_note_names(regions)
            pieces, unknown, extra = pieces_from_names(table)
            doc.update({"name": os.path.splitext(os.path.basename(sfz))[0], "sfz_file": os.path.basename(sfz),
                        "regions": len(regions), "mics": 2, "pieces_src": "the .sfz keys"})
    except ET.ParseError as e:
        return {"ok": False, "error": f"unreadable XML: {e}"}
    except Exception as e:
        return {"ok": False, "error": f"cannot read this kit: {e}"}
    doc.update({"pieces": pieces, "unknown": unknown, "extra": extra, "notes_table": {str(k): v for k, v in sorted(table.items())}})
    doc.update(folder_stats(folder))
    try:
        doc["free_bytes"] = shutil.disk_usage(C.ROOT).free
    except OSError:
        doc["free_bytes"] = None
    av, why = availability(engine)
    doc.update({"available": av, "why": why, "os_note": _os_note(engine), "os": sys.platform})
    kid = "drums-" + _safe_id(doc["name"])
    dest = os.path.join(_dest_root(engine), _safe_id(doc["name"]))
    doc.update({"id": kid, "dest": C.rel(dest).replace(os.sep, "/"),
                "exists": os.path.exists(dest) or _kit_exists(kid), "read_ms": int((time.time() - t0) * 1000)})
    return doc


def _kit_exists(kid):
    from . import kits
    return kits.get_kit(kid) is not None


# ── 3. INSTALLER ───────────────────────────────────────────────────────────────────────────────────────────

_jobs, _lock = {}, threading.Lock()


def job(jid):
    with _lock:
        j = _jobs.get(jid)
        return dict(j) if j else None


def _start(kind, fn):
    jid = uuid.uuid4().hex[:12]
    j = {"id": jid, "kind": kind, "state": "running", "done_bytes": 0, "total_bytes": 0, "at": time.time(), "error": None, "result": None}
    with _lock:
        _jobs[jid] = j
    def run():
        try:
            res = fn(j)
            with _lock:
                j.update({"state": "done", "result": res})
        except Exception as e:                                           # dit au client, et journalisé
            log.warning("kit import %s : %s", kind, e)
            with _lock:
                j.update({"state": "error", "error": str(e)})
    threading.Thread(target=run, name="kit-import-" + kind, daemon=True).start()
    return jid


def _copy_tree(src, dst, j):
    """shutil.copytree qui compte les octets dans le job (une barre honnête sur 2,4 Go)."""
    total = 0
    for root, dirs, fns in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    with _lock:
        j["total_bytes"] = total
    for root, dirs, fns in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        rel = os.path.relpath(root, src)
        out = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out, exist_ok=True)
        for fn in fns:
            s, d = os.path.join(root, fn), os.path.join(out, fn)
            with open(s, "rb") as fi, open(d, "wb") as fo:
                while True:
                    b = fi.read(4 << 20)
                    if not b:
                        break
                    fo.write(b)
                    with _lock:
                        j["done_bytes"] += len(b)
            shutil.copystat(s, d)


def install(path, name=None, sfz_file=None):
    """Lance l'installation (copie dans library/drumkits/<id>/ ou library/sfz/<id>/, puis la fiche kit) ;
    rend l'id du job. `read()` d'abord : on n'écrit que ce qu'on a su lire."""
    r = read(path)
    if not r.get("ok"):
        raise ValueError(r.get("error"))
    if r.get("available") is False:
        raise ValueError(r.get("why") or "engine not available on this machine")
    if name:
        r["name"] = str(name).strip()[:60] or r["name"]
    if sfz_file and r.get("sfz_choices") and sfz_file in r["sfz_choices"]:
        r["sfz_file"] = sfz_file
        # read() n'a vérifié que le PREMIER .sfz : celui qu'on choisit passe la même règle (R2)
        out = sfz_outside(os.path.join(r["folder"], sfz_file), r["folder"])
        if out:
            raise ValueError("this kit points to files outside its folder (" + ", ".join(out[:3]) + ")")
    kid = "drums-" + _safe_id(r["name"])
    dest = os.path.join(_dest_root(r["engine"]), _safe_id(r["name"]))
    if os.path.exists(dest) or _kit_exists(kid):
        raise ValueError(f"« {r['name']} » is already installed — delete it first, or give this one another name")
    if r.get("free_bytes") is not None and r["bytes"] > r["free_bytes"] - (512 << 20):
        raise ValueError("not enough free space on the rack for this kit")

    def run(j):
        from . import kits
        _copy_tree(r["folder"], dest, j)
        rel = C.rel(dest).replace(os.sep, "/")
        doc = {"id": kid, "name": r["name"], "role": "drum", "engine": r["engine"],
               "notes": r["pieces"], "hint": (r.get("description") or "")[:80] or ("imported " + r["engine"] + " kit"),
               "notes_note": f"read in {r['pieces_src']} at import" + (" — unrecognised: " + ", ".join(r["unknown"][:8]) if r["unknown"] else ""),
               "imported": {"at": int(time.time()), "from": r["path"], "bytes": r["bytes"], "files": r["files"],
                            "dir": rel, "sample_rate": r.get("sample_rate"), "bits": r.get("bits")}}
        if r["engine"] == "drumgizmo":
            doc["drumkit"] = rel + "/" + r["drumkit_xml"]
            # la table jouée est réécrite en General MIDI (GM_NOTES) ; celle du kit reste à côté
            src = os.path.join(dest, r["midimap_xml"])
            notes, left = write_gm(os.path.dirname(src), src)
            doc["midimap_src"], doc["gm_rev"] = rel + "/" + r["midimap_xml"], GM_REV
            doc["midimap"] = C.rel(os.path.join(os.path.dirname(src), GM_MIDIMAP)).replace(os.sep, "/")
            doc["notes"], doc["notes_note"] = notes, _gm_note(doc["notes_note"], left)
            doc["mix"] = _mix_from_channels(r.get("channels") or [])
        else:
            doc.update(_sfz_gm_doc(doc, rel + "/" + r["sfz_file"]))
        res = kits.save_kit(doc, allow_drums=True)
        if not res.get("ok"):
            shutil.rmtree(dest, ignore_errors=True)
            raise RuntimeError(res.get("error"))
        log.info("kit importé : %s (%s, %d Mo) ← %s", kid, r["engine"], r["bytes"] >> 20, r["path"])
        try:
            from . import arrivals
            arrivals.note("kit-install")                                # l'écran Drums se recharge (library_rev)
        except Exception:
            pass
        kits._sync_soon()                                                # la carte part (packs + rig-manifest)
        return {"kit": res["kit"]}
    return _start("install", run)


# ── 4. D'OÙ : volumes, URL ─────────────────────────────────────────────────────────────────────────────────

def volumes():
    """Les volumes où chercher un kit : clés USB d'abord, puis les disques. [{path, label, removable}]."""
    out = []
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        for i in range(26):
            if not mask & (1 << i):
                continue
            root = f"{chr(65 + i)}:\\"
            t = k32.GetDriveTypeW(root)                                  # 2 = amovible, 3 = fixe, 4 = réseau
            if t not in (2, 3, 4):
                continue
            buf = ctypes.create_unicode_buffer(261)
            k32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0)
            out.append({"path": root, "label": (buf.value or ("Removable" if t == 2 else "Disk")) + f" ({root[:2]})", "removable": t == 2})
    elif sys.platform == "darwin":
        for fn in sorted(os.listdir("/Volumes") if os.path.isdir("/Volumes") else []):
            p = os.path.join("/Volumes", fn)
            if os.path.isdir(p) and not os.path.samefile(p, "/") if os.path.exists(p) else False:
                out.append({"path": p, "label": fn, "removable": True})
        out.append({"path": os.path.expanduser("~"), "label": "Home", "removable": False})
    else:
        for base in ("/media", "/run/media", "/mnt"):
            if not os.path.isdir(base):
                continue
            for a in sorted(os.listdir(base)):
                pa = os.path.join(base, a)
                if base != "/mnt" and os.path.isdir(pa) and not os.path.ismount(pa):
                    for b in sorted(os.listdir(pa)):                     # /media/<user>/<volume>
                        pb = os.path.join(pa, b)
                        if os.path.isdir(pb):
                            out.append({"path": pb, "label": b, "removable": True})
                elif os.path.isdir(pa):
                    out.append({"path": pa, "label": a, "removable": os.path.ismount(pa)})
        out.append({"path": os.path.expanduser("~"), "label": "Home", "removable": False})
    out.sort(key=lambda v: (not v["removable"], v["label"].lower()))
    return out


def _looks_like_kit(folder):
    """Un coup d'œil, pas une lecture : un dossier DrumGizmo porte drumkit.xml + midimap.xml, un kit SFZ un .sfz."""
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    low = {n.lower() for n in names}
    if "drumkit.xml" in low or ("midimap.xml" in low and any(n.endswith(".xml") for n in low)):
        return "drumgizmo"
    if any(n.endswith(".sfz") for n in low):
        return "sfz"
    return None


def browse(path=None):
    """« Browse… » de la feuille d'import (2026-10-14 : « je n'ai qu'un champ ») : les dossiers et les .sfz d'un
    dossier de CE poste, lus par le rack. Chaque sous-dossier dit s'il ressemble à un kit (🥁). Sans chemin : le
    dossier personnel. Dossiers cachés ignorés."""
    p = os.path.abspath(os.path.expanduser(path or "~"))
    if not os.path.isdir(p):
        raise ValueError("no such folder")
    dirs, sfz = [], []
    try:
        with os.scandir(p) as it:
            for e in it:
                if e.name.startswith("."):
                    continue
                try:
                    if e.is_dir():
                        dirs.append({"name": e.name, "kit": _looks_like_kit(e.path)})
                    elif e.is_file() and e.name.lower().endswith(".sfz"):
                        sfz.append(e.name)
                except OSError:
                    continue
    except OSError:
        raise ValueError("folder not readable")
    parent = os.path.dirname(p)
    return {"path": p, "parent": parent if parent != p else None, "kit": _looks_like_kit(p),
            "dirs": sorted(dirs, key=lambda d: (d["kit"] is None, d["name"].lower()))[:400],
            "sfz": sorted(sfz, key=str.lower)[:400]}


def _safe_extract(archive, dest):
    """Extrait un .zip / .tar(.gz|.xz|.bz2) sans laisser un membre sortir de `dest`."""
    import zipfile, tarfile
    dest = os.path.abspath(dest)
    def inside(p):
        return os.path.abspath(os.path.join(dest, p)).startswith(dest + os.sep)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as zf:
            for m in zf.infolist():
                if not inside(m.filename):
                    raise ValueError("archive member escapes the folder: " + m.filename)
            zf.extractall(dest)
        return True
    if tarfile.is_tarfile(archive):
        with tarfile.open(archive) as tf:
            for m in tf.getmembers():
                if not inside(m.name) or m.issym() or m.islnk():
                    raise ValueError("archive member refused: " + m.name)
            tf.extractall(dest)
        return True
    return False


MAX_DOWNLOAD = 4 << 30          # 4 Go : le plus gros kit DrumGizmo connu en fait ~2


def _public_host(host):
    """Audit 2026-10-15 (S3) : l'import par URL faisait fetcher au bridge N'IMPORTE QUELLE adresse — lui-même en
    127.0.0.1, où il se croit l'écran local donc admin (clé Wi-Fi, sauvegardes, diag). Toutes les adresses que
    le nom résout doivent être PUBLIQUES."""
    import ipaddress, socket
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        raise ValueError("unknown host")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise ValueError("only public internet addresses can be imported")


def _open_public(u):
    """urlopen qui revérifie l'hôte à CHAQUE redirection (une URL publique pouvait rediriger vers 127.0.0.1)."""
    import urllib.request, urllib.parse

    class _Guard(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            nu = urllib.parse.urlparse(newurl)
            if nu.scheme not in ("http", "https") or not nu.hostname:
                raise ValueError("redirect refused")
            _public_host(nu.hostname)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    _public_host(urllib.parse.urlparse(u).hostname or "")
    req = urllib.request.Request(u, headers={"User-Agent": "golem-rack"})
    return urllib.request.build_opener(_Guard).open(req, timeout=60)


def fetch_url(url):
    """Télécharge une archive (zip / tar) ou un fichier .sfz dans library/.import/<nom>/, l'extrait, et rend
    l'id du job ; `result.path` est le dossier à LIRE ensuite (un seul dossier de tête : on y descend)."""
    import urllib.request, urllib.parse
    u = str(url or "").strip()
    if not re.match(r"^https?://", u):
        raise ValueError("a http(s) URL is expected")
    _public_host(urllib.parse.urlparse(u).hostname or "")                # refusé tout de suite, pas dans le job
    fn = os.path.basename(urllib.parse.urlparse(u).path) or "kit.zip"
    stem = _safe_id(os.path.splitext(fn)[0]) or "kit"
    work = os.path.join(_dl_dir(), stem + "-" + uuid.uuid4().hex[:6])

    def run(j):
        os.makedirs(work, exist_ok=True)
        arch = os.path.join(work, fn)
        with _open_public(u) as resp, open(arch, "wb") as fo:
            total = int(resp.headers.get("Content-Length") or 0)
            if total > MAX_DOWNLOAD:
                raise ValueError("file too large")
            with _lock:
                j["total_bytes"] = total
            got = 0
            while True:
                b = resp.read(1 << 20)
                if not b:
                    break
                got += len(b)
                if got > MAX_DOWNLOAD:
                    raise ValueError("file too large")
                fo.write(b)
                with _lock:
                    j["done_bytes"] += len(b)
        out = os.path.join(work, "kit")
        os.makedirs(out, exist_ok=True)
        if _safe_extract(arch, out):
            os.remove(arch)
            entries = [e for e in os.listdir(out) if not e.startswith(".")]
            if len(entries) == 1 and os.path.isdir(os.path.join(out, entries[0])):
                out = os.path.join(out, entries[0])
        else:
            shutil.move(arch, os.path.join(out, fn))                     # un .sfz nu, ou un fichier inconnu : read() dira
        return {"path": out}
    return _start("download", run)


def cleanup_downloads(max_age_s=7 * 86400):
    """Les téléchargements d'URL plus vieux qu'une semaine (un kit installé en est une COPIE)."""
    if not os.path.isdir(_dl_dir()):
        return
    for fn in os.listdir(_dl_dir()):
        p = os.path.join(_dl_dir(), fn)
        try:
            if time.time() - os.path.getmtime(p) > max_age_s:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
