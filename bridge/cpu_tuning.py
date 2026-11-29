# SPDX-License-Identifier: GPL-3.0-or-later
"""Deux réglages du PROCESSEUR pour une latence plus basse sous Linux (2026-11-28, demandé par le mainteneur : « la
latence la plus faible possible »). Ils ne baissent pas la latence d'eux-mêmes : ils enlèvent les PICS qui obligent à
garder un buffer plus grand. Ils suivent le mode performance de golem (routes_system.wants_boost : golem tourne, pas
sur batterie, automatisme actif) et se relâchent avec lui.

── 1. LES CŒURS RESTENT ÉVEILLÉS ─────────────────────────────────────────────────────────────────────────────────────
Le gouverneur « performance » fixe la fréquence, pas le SOMMEIL : un cœur inactif descend dans un état C profond. Mesuré
sur le portable de dev (i9-13900H) : C3 met 1048 µs à se réveiller — plus du tiers d'une période de 128 échantillons
(2,7 ms), presque toute une période de 64. Le noyau offre une demande de qualité de service : tant qu'un programme garde
/dev/cpu_dma_latency OUVERT avec une valeur écrite, aucun cœur ne s'endort plus profond que cette latence de réveil
(c'est ce que fait JACK). Le bridge la tient ; la fermer (ou que le bridge meure) la relâche. Le fichier est à root :
provision/setup-perf-sudo.sh pose une règle udev qui l'ouvre au groupe `audio`.

── 2. LES FILS AUDIO DU MOTEUR SUR LES BONS CŒURS ───────────────────────────────────────────────────────────────────
Un processeur hybride (Intel 12e génération et après) a des cœurs rapides (P) et efficaces (E), nettement plus lents ;
l'hyperthreading met deux fils logiques sur un cœur physique. Rien n'empêchait le noyau de poser un fil audio sur un
E-core, ou deux fils audio sur le même cœur physique. Les fils TEMPS RÉEL du moteur (SCHED_FIFO / SCHED_RR : ceux de
REAPER, ceux d'Ardour) sont épinglés sur UN fil logique par cœur physique, P-cores seulement s'il y en a. Le reste du
moteur (disque, interface) n'est pas touché. Même utilisateur : aucun privilège nécessaire.
"""
import json
import os
import struct
import sys

from . import config as C
from .golog import get

log = get("cpu")

DEV = "/dev/cpu_dma_latency"
SYS_CPU = "/sys/devices/system/cpu"
SYS_PCORES = "/sys/devices/cpu_core/cpus"            # présent sur un processeur hybride Intel : la liste des P-cores
PROC = "/proc"
WAKE_US = 20                                         # C1 (≈ 1 µs) permis ; C2 et plus profond, interdits
PERF_CFG = os.path.join(C.CONFIG_DIR, "perf.json")

_wake = {"fd": None, "us": None, "error": None}
_pin = {"cpus": None, "pinned": 0, "error": None, "pid": None}


def _cfg():
    try:
        with open(PERF_CFG, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def wake_target_us():
    """La latence de réveil tolérée (µs) : config/perf.json « wake_latency_us », sinon WAKE_US."""
    try:
        return max(0, int(_cfg().get("wake_latency_us", WAKE_US)))
    except (TypeError, ValueError):
        return WAKE_US


# ── 1. cpu_dma_latency ────────────────────────────────────────────────────────────────────────────────────────────
def wake_hold(us):
    """Tient la demande (le descripteur reste ouvert). Rend True si elle est tenue."""
    if _wake["fd"] is not None and _wake["us"] == us:
        return True
    wake_release()
    try:
        fd = os.open(DEV, os.O_WRONLY)
    except OSError as e:
        if _wake["error"] != e.errno:
            log.warning(f"cœurs éveillés : {DEV} inaccessible ({e.strerror}) — provision/setup-perf-sudo.sh l'ouvre "
                        "au groupe audio")
        _wake["error"] = e.errno
        return False
    try:
        os.write(fd, struct.pack("i", int(us)))     # le noyau attend un entier 32 bits, en binaire
    except OSError as e:
        os.close(fd)
        _wake["error"] = e.errno
        log.warning(f"cœurs éveillés : écriture refusée ({e.strerror})")
        return False
    _wake.update(fd=fd, us=us, error=None)
    log.info(f"cœurs éveillés : sommeil limité à {us} µs de réveil (tant que golem joue)")
    return True


def wake_release():
    if _wake["fd"] is not None:
        try:
            os.close(_wake["fd"])
        except OSError:
            pass
        log.info("cœurs éveillés : demande relâchée")
    _wake.update(fd=None, us=None)


def idle_states(cpu=0):
    """[(nom, latence de réveil µs, désactivé)] du cœur `cpu` — ce que la demande interdit se lit ici."""
    out = []
    base = os.path.join(SYS_CPU, f"cpu{cpu}", "cpuidle")
    try:
        names = sorted(n for n in os.listdir(base) if n.startswith("state"))
    except OSError:
        return out
    for n in names:
        try:
            nm = open(os.path.join(base, n, "name")).read().strip()
            lat = int(open(os.path.join(base, n, "latency")).read().strip())
            off = open(os.path.join(base, n, "disable")).read().strip() == "1"
            out.append((nm, lat, off))
        except (OSError, ValueError):
            continue
    return out


# ── 2. affinité des fils temps réel ───────────────────────────────────────────────────────────────────────────────
def _cpulist(text):
    """« 0-3,8,10-11 » -> [0, 1, 2, 3, 8, 10, 11]."""
    out = []
    for part in (text or "").strip().split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def audio_cpus():
    """UN fil logique par cœur physique, P-cores seulement sur un processeur hybride. None si la topologie est
    illisible (une VM, un autre système)."""
    try:
        online = _cpulist(open(os.path.join(SYS_CPU, "online")).read())
    except OSError:
        return None
    allowed = set(online)
    try:
        allowed &= set(_cpulist(open(SYS_PCORES).read()))
    except OSError:
        pass                                                          # pas hybride : tous les cœurs
    seen, out = set(), []
    for cpu in sorted(allowed):
        try:
            sib = open(os.path.join(SYS_CPU, f"cpu{cpu}", "topology", "thread_siblings_list")).read().strip()
        except OSError:
            sib = str(cpu)
        if sib in seen:
            continue                                                  # l'autre fil logique de ce cœur : laissé libre
        seen.add(sib)
        out.append(cpu)
    return out or None


def hybrid():
    return os.path.exists(SYS_PCORES)


def _rt_threads(pid):
    """Les fils temps réel (FIFO, RR) d'un process."""
    out = []
    try:
        tids = os.listdir(os.path.join(PROC, str(pid), "task"))
    except OSError:
        return out
    for t in tids:
        try:
            tid = int(t)
            if os.sched_getscheduler(tid) in (os.SCHED_FIFO, os.SCHED_RR):
                out.append(tid)
        except (OSError, ValueError):
            continue
    return out


def pin_engine(pid):
    """Épingle les fils temps réel du moteur `pid`. Rend le nombre de fils DÉPLACÉS ce tour-ci (un fil déjà en place
    n'est pas retouché : un tick toutes les 20 s ne coûte qu'une lecture)."""
    cpus = audio_cpus()
    if not pid or not cpus:
        return 0
    want = set(cpus)
    moved = 0
    threads = _rt_threads(pid)
    for tid in threads:
        try:
            if os.sched_getaffinity(tid) != want:
                os.sched_setaffinity(tid, want)
                moved += 1
        except OSError as e:
            if _pin["error"] != e.errno:
                log.warning(f"fils audio : affinité refusée pour le fil {tid} ({e.strerror})")
            _pin["error"] = e.errno
    if moved or _pin["pid"] != pid:
        log.info(f"fils audio : {len(threads)} fil(s) temps réel du moteur sur les cœurs {cpus}"
                 + (" (P-cores, un fil logique par cœur)" if hybrid() else " (un fil logique par cœur)")
                 + (f", {moved} déplacé(s)" if moved else ""))
    _pin.update(cpus=cpus, pinned=len(threads), pid=pid)
    return moved


def unpin_engine(pid):
    """Rend aux fils temps réel tous les cœurs en ligne (golem ne veut plus le mode performance)."""
    if not pid or _pin["pid"] is None:
        return 0
    try:
        allc = set(_cpulist(open(os.path.join(SYS_CPU, "online")).read()))
    except OSError:
        return 0
    n = 0
    for tid in _rt_threads(pid):
        try:
            os.sched_setaffinity(tid, allc)
            n += 1
        except OSError:
            pass
    _pin.update(cpus=None, pinned=0, pid=None)
    log.info(f"fils audio : {n} fil(s) rendu(s) à tous les cœurs")
    return n


# ── le tour, appelé avec le mode performance ──────────────────────────────────────────────────────────────────────
def tick(want, engine_pid):
    """`want` : golem veut le mode performance (routes_system.wants_boost). Linux ; Windows : le moteur sur les cœurs que
    les pilotes laissent tranquilles (bridge/win_cores.py) — quel que soit `want` : les DPC d'un pilote ne s'arrêtent
    pas sur batterie."""
    if sys.platform == "win32":
        from . import win_cores
        win_cores.tick(engine_pid)
        return status()
    if not sys.platform.startswith("linux"):
        return status()
    cfg = _cfg()
    if want and cfg.get("keep_cores_awake", True) is not False:
        wake_hold(wake_target_us())
    else:
        wake_release()
    if want and cfg.get("pin_audio_threads", True) is not False:
        pin_engine(engine_pid)
    elif _pin["pid"]:
        unpin_engine(_pin["pid"])
    return status()


def status():
    deny = [n for n, lat, off in idle_states() if _wake["us"] is not None and lat > _wake["us"]]
    out = {"awake": {"held": _wake["fd"] is not None, "us": _wake["us"], "denied_states": deny,
                     "available": os.path.exists(DEV), "writable": os.access(DEV, os.W_OK)},
           "threads": {"cpus": _pin["cpus"], "pinned": _pin["pinned"], "hybrid": hybrid()}}
    if sys.platform == "win32":
        from . import win_cores
        out["windows"] = win_cores.status()
    return out
