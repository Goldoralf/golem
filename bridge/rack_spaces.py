# SPDX-License-Identifier: GPL-3.0-or-later
"""UN RACK PARTAGÉ — qui agit pour qui (docs/shared-rack.md, FIXÉ 2026-12-08).

Un golem de salle de répète sert plusieurs groupes : ceux du compte qui l'a appairé (le propriétaire) et les groupes
RATTACHÉS (`bands[].attached`, servis par golem.fm). golem.fm vérifie déjà qui a le droit de quoi à la mise en file ;
le rack REVÉRIFIE (§5.2, défense en profondeur) : un serveur compromis ou une erreur chez lui ne doit pas suffire pour
qu'un groupe touche aux prises, chansons, setlists ou presets d'un autre.

L'enveloppe d'un job porte `space` (l'espace pour lequel il agit ; null = le propriétaire) et `by_owner` (l'auteur est
le propriétaire du rack, ou inconnu). Règle unique : un job agit pour `space` ; tout objet nommé doit être à `space`
— et un objet sans groupe ou d'un groupe du propriétaire est au propriétaire. Un job du propriétaire ne touche jamais
l'objet d'un groupe rattaché ; un job d'un groupe rattaché ne touche jamais que les siens.

Les messages de refus sont en anglais : ils remontent dans l'ack et s'affichent chez golem.fm.
"""
import os

from . import config as C

# §5.2 — ce qui touche TOUT le rack : réservé au propriétaire (`by_owner`), jamais pour un groupe rattaché
RIG_WIDE = frozenset(("recorder-set", "factory-reset", "preset-delete", "patch-delete", "remove", "push-library",
                      "fetch-backup", "t3k-install", "rig-status", "diagnostic-report", "kit-pad-set"))
# les prises nommées : (action, clé) -> une liste d'uids ou un uid
_TAKE_KEYS = {"take-upload": "takes", "take-cut": "takes", "take-source-release": "takes",
              "take-recut": "parent", "upload-di": "uid", "take-di-clip": "uid", "reamp": "uid"}
_SONG_KEYS = {"song-install": "id", "song-load": "id", "golem-upload": "id"}


class Refused(RuntimeError):
    """Un job qu'un rack partagé refuse : le message part dans l'ack (anglais)."""


# ── les espaces que ce rack sert ────────────────────────────────────────────────────────────────────────────────
def _band_doc():
    """Le roster en cache (config/.band.json, roster.read) — la vérité des espaces servis, hors ligne compris."""
    from . import roster
    try:
        d = roster.read()
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def attached_ids(doc=None):
    """Les ids des groupes RATTACHÉS à ce rack (pas ceux du propriétaire)."""
    d = doc if doc is not None else _band_doc()
    return {b["id"] for b in (d.get("bands") or []) if isinstance(b, dict) and b.get("attached") and b.get("id")}


def known_ids(doc=None):
    d = doc if doc is not None else _band_doc()
    return {b["id"] for b in (d.get("bands") or []) if isinstance(b, dict) and b.get("id")}


def is_attached(bid, doc=None):
    return bool(bid) and bid in attached_ids(doc)


def members(bid, doc=None):
    d = doc if doc is not None else _band_doc()
    for b in d.get("bands") or []:
        if isinstance(b, dict) and b.get("id") == bid:
            return {p.get("id") for p in (b.get("people") or []) if isinstance(p, dict) and p.get("id")}
    return set()


def current_space(doc=None):
    d = doc if doc is not None else _band_doc()
    return ((d.get("band") or {}).get("id")) or None


def owner_of(bid, attached):
    """Le PROPRIÉTAIRE d'un objet, ramené à deux cas : l'id d'un groupe rattaché, ou None (le propriétaire du rack —
    sans groupe, ou un groupe à lui)."""
    return bid if bid in attached else None


def band_for_new(doc=None):
    """Le `band` à graver sur un objet NÉ sur ce rack (preset, setlist) : le groupe courant s'il est rattaché, sinon
    rien (sans `band` = au propriétaire, docs/shared-rack.md §4)."""
    cur = current_space(doc)
    return cur if is_attached(cur, doc) else None


# ── à qui sont les objets ───────────────────────────────────────────────────────────────────────────────────────
def take_bands():
    """{uid: id du groupe ou None} pour chaque prise sur disque."""
    from . import takes
    return {r["uid"]: r.get("band") for r in takes.index()}


def song_band(sid):
    from . import songs
    s = songs.load(sid) if sid else None
    return (s or {}).get("band") if s else None


def song_exists(sid):
    from . import songs
    return bool(sid) and songs.load(sid) is not None


def setlist_band(sid):
    """(existe, band) d'une setlist du rack."""
    from . import setlists
    sl = setlists.load(setlists._safe_id(str(sid))) if sid else None
    return (sl is not None), ((sl or {}).get("band") or None)


def preset_band(pid):
    from .store import _read_json, _safe_id
    p = os.path.join(C.PRESETS_DIR, f"{_safe_id(pid)}.json")
    return (_read_json(p, {}) or {}).get("band") if os.path.exists(p) else None


def patch_band(pid):
    from . import patches as P
    cur = P.get_patch(P._safe_id(pid)) if pid else None
    return (cur or {}).get("band")


# ── le contrôle d'un job ────────────────────────────────────────────────────────────────────────────────────────
def _space_of(job):
    s = job.get("space")
    return s if isinstance(s, str) and s else None


def _uids(v):
    if v is None:
        return None
    if isinstance(v, str):
        return [v]
    return [u for u in v if isinstance(u, str)] if isinstance(v, list) else []


def gate(job, doc=None):
    """Lève Refused si ce job ne peut pas agir sur ce rack pour son espace ; rend le job, éventuellement RESTREINT
    (une montée « de tout » ne monte que les prises de l'espace). Sans aucun groupe rattaché, rien ne change :
    le rack d'un seul compte se comporte exactement comme avant."""
    d = doc if doc is not None else _band_doc()
    attached = attached_ids(d)
    action = str(job.get("action") or "")
    space = _space_of(job)
    acting = owner_of(space, attached)               # None = pour le propriétaire
    if space and space not in known_ids(d):
        raise Refused(f"refused: space {space} is not served by this golem")
    # §5.2 rig-wide : le propriétaire seul
    if action in RIG_WIDE and (acting is not None or job.get("by_owner") is False):
        raise Refused(f"refused: {action} changes the whole golem — only its owner can do it")
    if not attached:
        return job
    who = "this band" if acting else "the golem's owner"

    def mine(bid):
        return owner_of(bid, attached) == acting

    # prises
    if action == "take-tag":
        tb = take_bands()
        for it in job.get("takes") or []:
            if not isinstance(it, dict):
                continue
            target = it.get("band")
            target = target.get("id") if isinstance(target, dict) else target
            if not mine(tb.get(it.get("uid"))) and tb.get(it.get("uid")) is not None:
                raise Refused(f"refused: take {it.get('uid')} does not belong to {who}")
            if target and owner_of(target, attached) != acting:
                raise Refused(f"refused: {who} cannot move a take to space {target}")
            if not target and acting is not None:
                raise Refused("refused: a band cannot untag its takes on a shared golem")
        return job
    if action in _TAKE_KEYS:
        key = _TAKE_KEYS[action]
        uids = _uids(job.get(key))
        tb = take_bands()
        if uids is None and action in ("take-upload", "take-cut"):
            # « tout ce qui est tagué » devient la liste de CET espace : jamais les prises d'un autre groupe
            job = dict(job, takes=sorted(u for u, b in tb.items() if b and mine(b)))
            return job
        for u in uids or []:
            if u in tb and not mine(tb[u]):
                raise Refused(f"refused: take {u} does not belong to {who}")
        if action == "upload-di" and job.get("band") and not mine(job["band"]):
            raise Refused(f"refused: {who} cannot send a DI to space {job['band']}")
        return job
    if action == "di-record":
        cur = current_space(d)
        if owner_of(cur, attached) != acting:
            raise Refused("refused: another band is using this golem right now")
        if acting is not None:
            if not job.get("person"):
                raise Refused("refused: on a shared golem, a DI is recorded for a person of the band")
            if job["person"] not in members(acting, d):
                raise Refused(f"refused: {job['person']} is not in this band")
        return job
    # chansons
    if action == "song-push":
        b = job.get("band") or space
        if b and owner_of(b, attached) != acting:
            raise Refused(f"refused: {who} cannot push songs to space {b}")
        for s in job.get("songs") or []:
            sid = (s or {}).get("id") if isinstance(s, dict) else None
            if song_exists(sid) and not mine(song_band(sid)):
                raise Refused(f"refused: song {sid} does not belong to {who}")
        return job
    if action in _SONG_KEYS:
        sid = job.get(_SONG_KEYS[action])
        if isinstance(sid, str) and song_exists(sid) and not mine(song_band(sid)):
            raise Refused(f"refused: song {sid} does not belong to {who}")
        return job
    # setlists
    if action == "setlist-push":
        sid = (job.get("setlist") or {}).get("id") if isinstance(job.get("setlist"), dict) else None
        exists, b = setlist_band(sid)
        if exists and not mine(b):
            raise Refused(f"refused: setlist {sid} does not belong to {who}")
        return job
    # presets, patches : un groupe n'écrase que les siens (les installations, elles, AJOUTENT)
    if action in ("set-appearance",):
        pid = str(job.get("preset") or "")
        if pid.startswith("patch:"):
            if not mine(patch_band(pid[6:])):
                raise Refused(f"refused: patch {pid[6:]} does not belong to {who}")
        elif pid and not mine(preset_band(pid)):
            raise Refused(f"refused: preset {pid} does not belong to {who}")
        return job
    if action == "mode-set":
        b = job.get("band")
        if acting is not None and b not in (None, "", acting):
            raise Refused(f"refused: a band's mode records for that band only, not {b}")
        if acting is None and b and b in attached:
            raise Refused(f"refused: the owner cannot point a mode at band {b} from afar")
        return job
    if action == "inputmap-set":
        # la carte d'entrées écrite est celle du groupe qui JOUE (inputmap._path, §3) : seul ce groupe-là la règle
        here = owner_of(current_space(d), attached)
        if acting != here:
            raise Refused("refused: another band is playing on this golem — its input map is not yours")
    return job


def acting_band(job, doc=None):
    """L'espace RATTACHÉ pour lequel ce job agit, ou None (le propriétaire) — pour graver `band` sur ce qu'il installe."""
    d = doc if doc is not None else _band_doc()
    s = _space_of(job)
    return s if is_attached(s, d) else None


def may_replace(existing_band, job, doc=None):
    """Un objet installé par ce job peut-il REMPLACER l'objet local de même id ? Seulement s'il est au même groupe."""
    d = doc if doc is not None else _band_doc()
    attached = attached_ids(d)
    return owner_of(existing_band, attached) == acting_band(job, d)


def foreign_take_names(doc=None):
    """Les noms (dossier `perf-…` ou `.wav`) des prises d'un groupe RATTACHÉ, au premier niveau de recordings/ : la
    sauvegarde du propriétaire les laisse dehors (§5.6). Vide sur un rack sans groupe rattaché."""
    d = doc if doc is not None else _band_doc()
    attached = attached_ids(d)
    if not attached:
        return frozenset()
    from . import takes
    out = set()
    for e in takes._entries():
        man = e.get("man") or {}
        b = man.get("band")
        if ((b.get("id") if isinstance(b, dict) else b) or None) in attached:
            out.add(e["name"])
    return frozenset(out)


def person_side_ok(person, doc=None):
    """Un TÉLÉPHONE de cette personne peut-il agir (§5.5) ? Oui sur un rack sans groupe rattaché, pour un invité ou une
    personne qu'aucun groupe ne connaît, et pour un membre du côté qui joue (le groupe rattaché courant, ou le
    propriétaire et ses groupes). Un membre de l'AUTRE côté seulement : lecture seule."""
    d = doc if doc is not None else _band_doc()
    attached = attached_ids(d)
    if not attached or not person or str(person).startswith("guest:"):
        return True
    sides = {owner_of(b.get("id"), attached) for b in (d.get("bands") or []) if isinstance(b, dict)
             and any(isinstance(p, dict) and p.get("id") == person for p in (b.get("people") or []))}
    return not sides or owner_of(current_space(d), attached) in sides


def attached_only(person, doc=None):
    """Cette personne n'est-elle connue QUE d'un groupe rattaché ? Elle joue sur ce rack, mais la machine n'est pas à elle :
    ses appareils n'ont pas les réglages (auth.full)."""
    d = doc if doc is not None else _band_doc()
    attached = attached_ids(d)
    if not attached or not person or str(person).startswith("guest:"):
        return False
    hers = [b.get("id") for b in (d.get("bands") or []) if isinstance(b, dict)
            and any(isinstance(p, dict) and p.get("id") == person for p in (b.get("people") or []))]
    return bool(hers) and all(b in attached for b in hers)


# ── ce que montrent les écrans (§3) ────────────────────────────────────────────────────────────────────────────
def visible(obj_band, doc=None):
    """Un objet (chanson, setlist) se montre-t-il sur l'écran du groupe qui joue ? Un groupe rattaché voit les siens ;
    le propriétaire (et « aucun groupe ») voit les siens — tout ce qui n'est pas à un groupe rattaché. Sans groupe
    rattaché, tout se montre, comme avant."""
    d = doc if doc is not None else _band_doc()
    attached = attached_ids(d)
    if not attached:
        return True
    return owner_of(obj_band, attached) == owner_of(current_space(d), attached)


# ── un groupe détaché (§6) ──────────────────────────────────────────────────────────────────────────────────────
def on_detached(gone, before, after):
    """Ce que le rack fait quand des groupes RATTACHÉS ne sont plus servis (détachés par leur admin ou le propriétaire).
    `before` / `after` = le roster avant et après la synchro ; `after` reçoit l'avis `detached[]` (montré dans
    Settings ▸ Connect). Rend le rapport par groupe. Rien n'est envoyé ailleurs : ce qui reste n'est jamais remonté
    dans un autre espace.

    - ses CHANSONS et SETLISTS en cache quittent le rack (elles sont au groupe, golem.fm les garde) ;
    - ses PRESETS et patches restent (le matériel de la salle) — leur `band` ne désigne plus rien de servi : plus
      publiés nulle part ;
    - ses PRISES pas encore montées restent, et le propriétaire décide (garder ou supprimer) ;
    - les téléphones dont la personne n'était QUE dans ce groupe sont révoqués ; ses photos en cache, effacées ;
    - un mode qui le désignait garde son champ : un espace inconnu laisse le courant, qui est « aucun » (reconcile)."""
    import logging
    log = logging.getLogger("golem.rack_spaces")
    names = {b.get("id"): b.get("name") or b.get("id") for b in (before.get("bands") or []) if isinstance(b, dict)}
    still = set()
    for b in after.get("bands") or []:
        still |= {p.get("id") for p in (b.get("people") or []) if isinstance(p, dict)}
    report = {}
    for bid in sorted(gone):
        r = {"id": bid, "name": names.get(bid), "songs": 0, "setlists": 0, "phones": 0, "avatars": 0,
             "pending_takes": 0}
        only = members(bid, before) - still
        try:
            from . import setlists
            for sl in setlists.list_all():
                if sl.get("band") == bid and setlists.remove(sl["id"]).get("ok"):
                    r["setlists"] += 1
        except Exception as e:
            log.warning(f"détachement {bid} : setlists — {e}")
        try:
            from . import songs
            for s in songs.list_all():
                if (s or {}).get("band") == bid and songs.delete(s["id"]):
                    r["songs"] += 1
        except Exception as e:
            log.warning(f"détachement {bid} : chansons — {e}")
        try:
            from . import auth
            for dev in auth.list_devices()["devices"]:
                if dev.get("person") in only and auth.remove(dev["id"]):
                    r["phones"] += 1
        except Exception as e:
            log.warning(f"détachement {bid} : appareils — {e}")
        try:
            from . import roster
            for pid in only:
                f = roster.avatar_file(pid)
                if f:
                    os.remove(f)
                    r["avatars"] += 1
        except Exception as e:
            log.warning(f"détachement {bid} : photos — {e}")
        try:
            from . import takes
            r["pending_takes"] = sum(1 for t in takes.index()
                                     if t.get("band") == bid and (t.get("upload") or {}).get("state") != "done")
        except Exception as e:
            log.warning(f"détachement {bid} : prises — {e}")
        log.warning(f"groupe détaché {r['name']} ({bid}) : {r['setlists']} setlist(s), {r['songs']} chanson(s) retirées, "
                    f"{r['phones']} téléphone(s) révoqué(s), {r['pending_takes']} prise(s) jamais montée(s) gardée(s)")
        report[bid] = r
    from datetime import datetime, timezone
    at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    notes = [n for n in (before.get("detached") or []) if isinstance(n, dict) and n.get("id") not in report]
    after["detached"] = (notes + [{**r, "at": at} for r in report.values()])[-10:]
    return report
