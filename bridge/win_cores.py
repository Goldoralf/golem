# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows : le moteur audio sur les cœurs que les PILOTES laissent tranquilles (2026-11-29).

POURQUOI. Sur le portable de dev (i9-13900H, ROG Zephyrus M16), des craquements à 512 échantillons sous le Golem Engine
comme sous REAPER, alors que la carte, l'USB et le pilote ASIO étaient hors de cause (mesuré en boucle : 0 coupure une
fois le thread audio sur un cœur tranquille). LatencyMon : le pilote NVIDIA (nvlddmkm.sys 610.62) tient un cœur jusqu'à
5,35 ms en DPC, toujours les mêmes cœurs (0, 4, 6, 8) ; les CPU 1-3 et 9-11 presque vierges. Le moteur restreint aux CPU
2, 3, 10, 11 : 0 craquement en 2 min (contre 3-4). Essayés et pires : tous les cœurs sauf 4-7 (CPU 8 chargé, cœurs E
lents), et le parcage des cœurs désactivé (5 à 10 fois plus de décrochages). La carte graphique reste allumée : c'est le
choix de l'utilisateur, golem fait avec.

COMMENT, sans droits administrateur ni PowerShell :
  · la TOPOLOGIE : GetLogicalProcessorInformationEx — quels CPU logiques forment un cœur physique, et leur classe
    d'efficacité (la plus haute = les cœurs P d'un processeur hybride) ;
  · la CHARGE DES PILOTES par CPU : NtQuerySystemInformation(SystemProcessorPerformanceInformation) — temps passé en DPC
    et en interruptions, CUMULÉ DEPUIS LE DÉMARRAGE de Windows (indépendant de la langue, contrairement aux compteurs de
    performance). Un échantillon de quelques secondes ne voit pas un pic toutes les 15 s ; le cumul, si ;
  · le CHOIX : les N cœurs P physiques (les deux fils logiques de chacun) au plus faible DPC + interruptions ;
  · l'APPLICATION : SetProcessAffinityMask sur le processus du moteur (le sien : aucun privilège), reposée à chaque
    nouveau processus — elle se perd quand le moteur redémarre.

UN CHOIX PAR DÉMARRAGE DE WINDOWS. Le pilote audio a sa propre DPC, qui suit le moteur : une fois le moteur posé sur des
cœurs, ceux-ci « chargent » à leur tour. Re-choisir à chaque démarrage de golem ferait fuir les cœurs où l'on vient de
jouer. Le choix est donc retenu (config/perf.json `win_audio_cores`) avec l'instant du démarrage de Windows, et refait au
démarrage suivant, sur des compteurs neufs. Réglages (config/perf.json) : `pin_audio_threads: false` coupe tout ;
`audio_cpus: [2, 3, 10, 11]` impose les CPU.
"""
import ctypes
import json
import os
import struct
import sys
import time

from . import config as C
from .golog import get

log = get("cpu")

PERF_CFG = os.path.join(C.CONFIG_DIR, "perf.json")
CORES = 2                          # cœurs physiques donnés au moteur (4 fils logiques sur un cœur P à deux fils)
_st = {"cpus": None, "pid": None, "mask": None, "why": None, "scores": None, "error": None}


def _cfg():
    try:
        with open(PERF_CFG, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def _save_cfg(d):
    from . import store
    os.makedirs(C.CONFIG_DIR, exist_ok=True)
    store._write_json_atomic(PERF_CFG, d, indent=1)


# ── la machine (Windows) ──────────────────────────────────────────────────────────────────────────────────────────
def topology():
    """[(cpus, classe d'efficacité)] — un élément par cœur physique. [] si illisible."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    n = wintypes.DWORD(0)
    k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(n))            # RelationProcessorCore
    if not n.value:
        return []
    buf = ctypes.create_string_buffer(n.value)
    if not k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(n)):
        return []
    return parse_topology(buf.raw[:n.value])


def parse_topology(raw):
    """SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX (RelationProcessorCore) -> [(cpus, classe)] (pur, testable). Groupe 0
    seulement : au-delà de 64 fils logiques, les autres groupes sont ignorés."""
    out, off = [], 0
    while off + 40 <= len(raw):
        _rel, size = struct.unpack_from("<II", raw, off)
        if size <= 0:
            break
        eff = raw[off + 9]
        mask = struct.unpack_from("<Q", raw, off + 32)[0]
        group = struct.unpack_from("<H", raw, off + 40)[0] if off + 42 <= len(raw) else 0
        if group == 0:
            out.append(([i for i in range(64) if mask >> i & 1], eff))
        off += size
    return out


def driver_load():
    """{cpu: secondes de DPC + interruptions depuis le démarrage de Windows}. {} si illisible."""
    if sys.platform != "win32":
        return {}
    from ctypes import wintypes
    ntdll = ctypes.WinDLL("ntdll")
    b = ctypes.create_string_buffer(48 * 64)
    r = wintypes.ULONG(0)
    if ntdll.NtQuerySystemInformation(8, b, len(b), ctypes.byref(r)) != 0:      # SystemProcessorPerformanceInformation
        return {}
    out = {}
    for i in range(r.value // 48):
        _idle, _kernel, _user, dpc, isr, _count = struct.unpack_from("<qqqqqI", b.raw, i * 48)
        out[i] = (dpc + isr) / 1e7
    return out


def boot_time():
    """L'instant (epoch, à la minute) du démarrage de Windows : la clé du choix retenu."""
    up = ctypes.windll.kernel32.GetTickCount64() / 1000.0 if sys.platform == "win32" else 0.0
    return int((time.time() - up) // 60 * 60)


# ── le choix (pur) ────────────────────────────────────────────────────────────────────────────────────────────────
def choose(cores, load, n=CORES):
    """Les CPU logiques des `n` cœurs physiques les plus RAPIDES (classe d'efficacité la plus haute) au plus faible
    DPC + interruptions. Rend (cpus triés, {cœur: score}) ; ([], {}) si rien d'utilisable."""
    if not cores or not load:
        return [], {}
    top = max(eff for _c, eff in cores)
    fast = [cpus for cpus, eff in cores if eff == top and cpus]
    scores = {tuple(c): round(sum(load.get(i, 0.0) for i in c), 1) for c in fast}
    best = sorted(fast, key=lambda c: (scores[tuple(c)], c[0]))[:max(1, n)]
    if len(best) == len(fast) and len(fast) > 1:
        best = best[:-1]                       # jamais TOUS les cœurs rapides : il en reste un aux pilotes et à Windows
    return sorted(i for c in best for i in c), scores


def mask_of(cpus):
    return sum(1 << c for c in cpus)


# ── l'application ─────────────────────────────────────────────────────────────────────────────────────────────────
def _affinity(pid, mask=None):
    """Lit (mask=None) ou pose l'affinité du processus `pid`. Rend le masque lu / vrai si posé ; None en cas d'échec."""
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    h = k32.OpenProcess(0x0200 | 0x1000, False, int(pid))    # PROCESS_SET_INFORMATION | QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        if mask is None:
            proc, system = ctypes.c_size_t(0), ctypes.c_size_t(0)
            ok = k32.GetProcessAffinityMask(wintypes.HANDLE(h), ctypes.byref(proc), ctypes.byref(system))
            return proc.value if ok else None
        return bool(k32.SetProcessAffinityMask(wintypes.HANDLE(h), ctypes.c_size_t(mask)))
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def audio_cpus():
    """(cpus, pourquoi) : réglage manuel, sinon le choix de CE démarrage de Windows (retenu), sinon un choix neuf."""
    cfg = _cfg()
    manual = cfg.get("audio_cpus")
    if isinstance(manual, list) and manual and all(isinstance(c, int) and c >= 0 for c in manual):
        return sorted(set(manual)), "set by hand (config/perf.json audio_cpus)"
    boot = boot_time()
    kept = cfg.get("win_audio_cores") or {}
    if abs(int(kept.get("boot") or 0) - boot) <= 120 and kept.get("cpus"):
        _st["scores"] = kept.get("scores")
        return list(kept["cpus"]), "chosen at this Windows start (fewest driver interrupts)"
    cpus, scores = choose(topology(), driver_load())
    if not cpus:
        return [], "CPU topology unreadable"
    _st["scores"] = {",".join(map(str, k)): v for k, v in scores.items()}
    cfg = _cfg()
    cfg["win_audio_cores"] = {"boot": boot, "cpus": cpus, "scores": _st["scores"], "at": int(time.time())}
    _save_cfg(cfg)
    log.info(f"cœurs audio : CPU {cpus} — les cœurs rapides les moins touchés par les pilotes "
             f"(DPC + interruptions depuis le démarrage, s : {_st['scores']})")
    return cpus, "chosen at this Windows start (fewest driver interrupts)"


def tick(engine_pid):
    """Un tour (monitors, toutes les quelques secondes) : le moteur sur ses cœurs. Rend status()."""
    if sys.platform != "win32" or not engine_pid:
        return status()
    if _cfg().get("pin_audio_threads", True) is False:
        if _st["pid"]:
            _affinity(_st["pid"], (1 << (os.cpu_count() or 1)) - 1)
            log.info("cœurs audio : désactivé (config/perf.json) — le moteur rendu à tous les cœurs")
            _st.update(pid=None, cpus=None, mask=None, why="off (config/perf.json pin_audio_threads)")
        return status()
    try:
        cpus, why = audio_cpus()
    except Exception as e:
        _st["error"] = str(e)
        return status()
    if not cpus:
        _st.update(why=why)
        return status()
    want = mask_of(cpus)
    cur = _affinity(engine_pid)
    if cur is None:
        _st.update(error="the engine process could not be opened", why=why)
        return status()
    if cur != want:
        if _affinity(engine_pid, want):
            log.info(f"cœurs audio : moteur (pid {engine_pid}) sur les CPU {cpus} — {why}")
        else:
            _st.update(error="the affinity was refused", why=why)
            return status()
    _st.update(cpus=cpus, pid=engine_pid, mask=want, why=why, error=None)
    return status()


def status():
    return {"cpus": _st["cpus"], "why": _st["why"], "scores": _st["scores"], "error": _st["error"]}
