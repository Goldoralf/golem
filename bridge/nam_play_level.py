# SPDX-License-Identifier: GPL-3.0-or-later
"""Le niveau JOUÉ d'une capture d'ampli NAM, mesuré avec une vraie DI (docs/nam-play-level.md).

Le plugin NAM ramène chaque capture à -18 LUFS d'après metadata.loudness, mesurée à l'entraînement avec un signal bien
plus chaud qu'une guitare. Une capture saturée sort au même niveau quoi qu'on lui envoie ; une capture quasi linéaire
(un Twin clair, metadata.gain 0,01) perd tout l'écart : jouée avec une vraie DI, elle sortait 20 dB sous les distos
(retours Store du mainteneur, 2026-12-20 : « on n'entend rien des sons clairs »).

Ici : la DI de référence du rôle (library/di-refs) passe dans le VRAI plugin, hors ligne (tools/core_render_lv2.c,
l'hôte LV2 minimal de check-core-parity), et on garde sa loudness intégrée. 0,2 s par capture, une seule fois : le
résultat est gardé par (fichier, date, taille) dans presets/.nam-play-levels.json (état local, jamais commité).

Rend None, et la compile ne corrige rien, quand la mesure n'est pas possible : pas de compilateur C, pas de plugin NAM
LV2 (Windows et macOS sous REAPER), pas de ffmpeg, rôle sans DI, ou GOLEM_NAM_PLAY_LEVEL=0 (la suite de tests)."""
import json
import os
import re
import subprocess
import tempfile
import threading

from . import config as C
from .golog import get

log = get("nam-play")

# la DI de référence par rôle de lane : celle des démos de patch, enregistrée au rack. LA GUITARE SEULE (2026-12-20) :
# la DI basse est 5 dB plus basse que la guitare et remonterait toutes les basses de ~7 dB — décision à part.
REFS = {"guitar": os.path.join("library", "di-refs", "guitar", "crunch.flac")}
CACHE = os.path.join(C.PRESETS_DIR, ".nam-play-levels.json")
WORK = os.path.join(os.path.expanduser("~"), ".cache", "golem", "nam-play")
HOST_SRC = os.path.join(C.ROOT, "tools", "core_render_lv2.c")
NAM_SO = os.environ.get("NAM_SO") or os.path.join(os.path.expanduser("~"), ".lv2", "neural_amp_modeler.lv2",
                                                  "neural_amp_modeler.so")

_lock = threading.Lock()
_mem = None
_broken = set()          # ce qui a déjà échoué une fois dans ce processus : on ne le retente pas à chaque compile


def enabled():
    return os.environ.get("GOLEM_NAM_PLAY_LEVEL", "1") != "0"


def _load():
    global _mem
    if _mem is None:
        try:
            with open(CACHE, encoding="utf-8") as f:
                _mem = json.load(f)
        except (OSError, ValueError):
            _mem = {}
    return _mem


def _save():
    tmp = CACHE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_mem, f, indent=0, sort_keys=True)
        os.replace(tmp, CACHE)
    except OSError as e:
        log.warning(f"cache des niveaux joués non écrit : {e}")


def _host():
    """L'hôte de rendu, compilé une fois à côté du cache (gcc/cc du système). None s'il ne se compile pas."""
    exe = os.path.join(WORK, "core_render_lv2")
    if os.path.isfile(exe) and os.path.getmtime(exe) >= os.path.getmtime(HOST_SRC):
        return exe
    if "host" in _broken:
        return None
    os.makedirs(WORK, exist_ok=True)
    for cc in ("cc", "gcc"):
        try:
            r = subprocess.run([cc, "-O2", "-pthread", HOST_SRC, "-o", exe, "-ldl"], capture_output=True, timeout=120)
            if r.returncode == 0:
                return exe
        except (OSError, subprocess.SubprocessError):
            continue
    _broken.add("host")
    log.warning("hôte de rendu NAM non compilé (pas de compilateur C) : niveaux joués non mesurés")
    return None


def _ref_wav(role):
    """La DI du rôle en WAV mono float 48 kHz (ce que lit l'hôte), convertie une fois."""
    src = os.path.join(C.ROOT, REFS[role])
    dst = os.path.join(WORK, f"di-{role}.wav")
    if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return dst
    os.makedirs(WORK, exist_ok=True)
    try:
        r = subprocess.run([C.ffmpeg(), "-v", "error", "-y", "-i", src, "-ac", "1", "-ar", "48000", "-c:a", "pcm_f32le", dst],
                           capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):         # ffmpeg absent : pas de mesure, jamais d'exception
        return None
    return dst if r.returncode == 0 else None


def _lufs(wav):
    try:
        r = subprocess.run([C.ffmpeg(), "-hide_banner", "-nostats", "-i", wav, "-af", "ebur128", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr or "")
    v = float(m[-1]) if m else None
    return v if v is not None and v > -70 else None          # -70 = la porte d'ebur128 : rien mesuré


def measure(path, role):
    """Rend la DI du rôle dans la capture et rend sa loudness (LUFS), sans cache. None si impossible."""
    if role not in REFS or not os.path.isfile(NAM_SO) or not os.path.isfile(path):
        return None
    host = _host()
    di = _ref_wav(role) if host else None
    if not di:
        return None
    fd, out = tempfile.mkstemp(suffix=".wav", dir=WORK)
    os.close(fd)
    try:
        # nice 19 : le rendu ne prend jamais le pas sur le moteur audio qui joue à côté
        r = subprocess.run(["nice", "-n", "19", host, "amp", di, out, path], capture_output=True, timeout=60,
                           env=dict(os.environ, NAM_SO=NAM_SO))
        return _lufs(out) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def played_lufs(path, role):
    """Le niveau joué de la capture `path` pour une lane de rôle `role`, du cache ou mesuré. None = inconnu."""
    if not enabled() or not path or role not in REFS:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = f"{role}|{os.path.realpath(path)}|{st.st_mtime_ns}|{st.st_size}"
    with _lock:
        hit = _load().get(key)
        if hit is not None or key in _broken:
            return hit
        v = None
        try:
            v = measure(path, role)
        except Exception as e:                                   # une mesure ratée ne casse jamais une compile
            log.warning(f"niveau joué non mesuré ({os.path.basename(path)}) : {e}")
        if v is None:
            _broken.add(key)
            return None
        _mem[key] = round(v, 1)
        _save()
        log.info(f"niveau joué {os.path.basename(path)} ({role}) : {v:.1f} LUFS")
        return _mem[key]
