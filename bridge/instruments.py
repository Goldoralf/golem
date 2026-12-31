# SPDX-License-Identifier: GPL-3.0-or-later
"""Instruments précis — la liste à deux niveaux de golem.fm (décidée avec le mainteneur le 2026-12-01).

~10 familles (guitares, cuivres, cordes frottées…) et leurs instruments (trompette, violon…). golem.fm en est
PROPRIÉTAIRE et la sert versionnée (GET /api/ext/instruments, `instruments_version` au battement) — même
mécanique que les genres (bridge/genres.py). Chaque famille et chaque instrument PORTE un rôle par défaut parmi
les 8 rôles d'entrée du rack (inputmap.INSTRUMENTS).

Ce que le rack en fait : AFFICHER. Une entrée de la carte son peut porter un `instrument` (« Trumpet 1 » au lieu
de « Line 1 »), gelé dans la prise (take.json `played`). Le rôle de l'ENTRÉE reste la vérité : c'est lui qui
monte les lanes, choisit les blocs et lie un preset à « Line 1 ». L'instrument ne change jamais le son.

Pas de copie embarquée : sans liste reçue, le rack n'affiche que les instruments que le roster lui donne
(`person.instruments`), avec un libellé tiré de leur id.
"""
import json
import os
import re

from . import config as C

# la liste servie par golem.fm — un ÉTAT LOCAL (gitignoré), relu quand le battement annonce plus récent
REMOTE_FILE = os.path.join(C.CONFIG_DIR, "instruments.remote.json")
ROLES = ("guitar", "bass", "voice", "keys", "drums", "pads", "keys-pads", "line")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

_cache = {"key": "", "data": None}               # « » et non None : None = « pas de fichier », et load() rendait None (rack neuf)


def _valid(d):
    """Une liste utilisable : des familles qui ont un id, un libellé et une liste d'instruments."""
    fams = d.get("families") if isinstance(d, dict) else None
    return bool(fams) and all(isinstance(f, dict) and f.get("id") and f.get("label")
                              and isinstance(f.get("instruments"), list) for f in fams)


def load():
    """{version, families:[{id, label, role, instruments:[{id, label, role, tier, aliases?}]}]} ; vide sans liste."""
    key = os.path.getmtime(REMOTE_FILE) if os.path.exists(REMOTE_FILE) else None
    if _cache["key"] != key:
        d = None
        if key is not None:
            try:
                with open(REMOTE_FILE, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = None
        _cache.update(key=key, data=d if _valid(d) else {"version": 0, "families": []})
    return _cache["data"]


def version():
    return int(load().get("version") or 0)


def sync(announced):
    """Le battement annonce `instruments_version` : si golem.fm a plus récent, on tire la liste et on la garde.
    Ne lève jamais ; rend True si la liste a changé. Une réponse invalide ne remplace rien."""
    try:
        if int(announced or 0) <= version() and os.path.exists(REMOTE_FILE):
            return False
        from . import golemfm
        _base, token = golemfm._cfg()
        if not token:
            return False
        st, d = golemfm._req("/api/ext/instruments", token=token)
        if st != 200 or not _valid(d):
            return False
        tmp = REMOTE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, REMOTE_FILE)
        return True
    except Exception:
        return False


def _role(r):
    return r if r in ROLES else "line"          # « en cas de doute, line » : le seul rôle qui n'impose aucune chaîne


def _pretty(iid):
    return str(iid).replace("-", " ").replace("_", " ").strip().capitalize()


def lookup(iid):
    """{id, label, family, role} d'un instrument OU d'une famille de la liste ; None si inconnu."""
    if not iid:
        return None
    for f in load().get("families") or []:
        if f.get("id") == iid:
            return {"id": iid, "label": f["label"], "family": iid, "role": _role(f.get("role"))}
        for i in f.get("instruments") or []:
            if isinstance(i, dict) and i.get("id") == iid:
                return {"id": iid, "label": i.get("label") or _pretty(iid), "family": f["id"],
                        "role": _role(i.get("role") or f.get("role"))}
    return None


def describe(iid, hint=None):
    """Comme lookup, mais un id absent de la liste (pas encore reçue, ou retirée depuis) reste affichable :
    libellé tiré de l'id, rôle de l'indice (l'entrée du roster) — jamais une erreur pour un champ d'affichage."""
    hit = lookup(iid)
    if hit:
        return hit
    h = hint if isinstance(hint, dict) else {}
    return {"id": iid, "label": _pretty(iid), "family": h.get("family"), "role": _role(h.get("role"))}


def valid_id(iid):
    """Un id posable sur une entrée : dans la liste quand on l'a, sinon un identifiant propre (le roster en donne)."""
    if not isinstance(iid, str) or not ID_RE.match(iid):
        return False
    return lookup(iid) is not None or not load().get("families")


def of_person(person):
    """Les instruments d'une fiche du roster, dans l'ordre du musicien : [{id, label, family, role}]."""
    out = []
    for e in (person or {}).get("instruments") or []:
        if isinstance(e, dict) and isinstance(e.get("id"), str) and ID_RE.match(e["id"]):
            out.append(describe(e["id"], e))
    return out


def for_role(role, person=None):
    """Ce qu'on propose sur une entrée de ce rôle : d'abord les instruments de la personne de l'entrée qui ont ce
    rôle, puis ceux de la liste qui l'ont (tier « core » d'abord, ordre de golem.fm sinon). Sans doublon."""
    seen, out = set(), []
    for d in of_person(person):
        if d["role"] == role and d["id"] not in seen:
            seen.add(d["id"])
            out.append({**d, "mine": True})
    rest = []
    for f in load().get("families") or []:
        for i in f.get("instruments") or []:
            if not isinstance(i, dict) or not i.get("id") or i["id"] in seen:
                continue
            if _role(i.get("role") or f.get("role")) == role:
                seen.add(i["id"])
                rest.append({"id": i["id"], "label": i.get("label") or _pretty(i["id"]), "family": f["id"],
                             "role": role, "core": i.get("tier") == "core"})
    rest.sort(key=lambda d: not d["core"])       # tri stable : l'ordre de golem.fm dans chaque tier
    return out + rest


def prefill(role, person):
    """L'instrument à poser d'office quand une personne est attribuée à une entrée : le PREMIER de ses instruments
    qui a le rôle de l'entrée. None si aucun (on ne devine pas)."""
    return next((d["id"] for d in of_person(person) if d["role"] == role), None)
