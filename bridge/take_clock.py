# SPDX-License-Identifier: GPL-3.0-or-later
"""L'HEURE D'UNE PRISE, pour caler une vidéo dessus sans rien mesurer (docs/recording-timecode.md).

Trois choses, toutes posées APRÈS la prise (rien ne touche l'audio temps réel) :

  1. `start_epoch_ms(perf)` — l'instant du PREMIER ÉCHANTILLON de la prise, à la milliseconde. Le moteur le publie
     (REAPER : golem_perfrec.lua ; Golem Engine : golem_watch.lua) : il a calé son horloge précise sur l'horloge du PC
     (`os.time`, à la seconde) en gardant, sur une fenêtre glissante de fronts de seconde, l'écart le plus grand — à
     chaque front, l'écart lu ne peut être QUE trop petit (le tick arrive après le front), donc le plus grand des
     derniers est le plus juste ; puis il a lu, au même tick, sa position de lecture, et retranché la distance au début
     de la prise. Sans lui (un moteur d'avant), l'heure de départ à la seconde.
  2. `stamp_bwf(path, epoch_ms, srate)` — l'heure du jour dans le chunk BWF `bext` du WAV : TimeReference (échantillons
     depuis minuit, heure LOCALE : celle de la salle, celle que filme le téléphone) + date et heure lisibles. Un WAV
     SANS `bext` (Golem Engine, ffmpeg) en reçoit un, inséré avant ses données : la prise se recopie une fois.
  3. `clock_sync()` — l'horloge du PC était-elle à l'heure d'internet ? Un téléphone l'est presque toujours ; si le
     PC l'est aussi, les deux heures concordent à quelques ms. Sinon la vidéo et la prise peuvent différer de secondes.

Et `songs_from_marks(marks, duration)` : la setlist MINUTÉE de la prise — chaque morceau joué, son début et sa fin.
"""
import contextlib
import os
import shutil
import struct
import subprocess
import sys
import time

# la structure du chunk `bext` (EBU Tech 3285) : les offsets dans ses DONNÉES
_DESC, _ORIG, _REF = 256, 32, 32
_DATE = _DESC + _ORIG + _REF                     # OriginationDate « YYYY-MM-DD »
_TIME = _DATE + 10                               # OriginationTime « HH:MM:SS »
_TREF = _TIME + 8                                # TimeReferenceLow, TimeReferenceHigh (2 × uint32)
_VERSION = _TREF + 8                             # Version (uint16)
_BEXT_SIZE = 602                                 # jusqu'à CodingHistory exclu (version 1 : UMID + 190 réservés)


def time_reference(epoch_ms, srate):
    """Échantillons depuis MINUIT, heure locale de l'instant — ce qu'un logiciel de montage lit comme timecode."""
    t = epoch_ms / 1000.0
    lt = time.localtime(t)
    midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    return int(round((t - midnight) * int(srate)))


def _chunks(f):
    """[(fourcc, offset des données, taille)] d'un RIFF/WAVE, ou None si ce n'en est pas un."""
    f.seek(0)
    head = f.read(12)
    if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    out = []
    while True:
        h = f.read(8)
        if len(h) < 8:
            return out
        cid, size = h[:4], int.from_bytes(h[4:8], "little")
        out.append((cid, f.tell(), size))
        f.seek(size + (size & 1), 1)              # les chunks sont alignés sur 2 octets


def _bext_fields(epoch_ms, srate):
    t = epoch_ms / 1000.0
    lt = time.localtime(t)
    return (time.strftime("%Y-%m-%d", lt).encode("ascii"), time.strftime("%H:%M:%S", lt).encode("ascii"),
            time_reference(epoch_ms, srate))


def _new_bext(epoch_ms, srate):
    date, hms, ref = _bext_fields(epoch_ms, srate)
    b = bytearray(_BEXT_SIZE)
    b[0:len(b"golem take")] = b"golem take"
    b[_DESC:_DESC + 5] = b"golem"
    b[_DATE:_DATE + 10] = date
    b[_TIME:_TIME + 8] = hms
    b[_TREF:_TREF + 8] = struct.pack("<Q", ref)
    b[_VERSION:_VERSION + 2] = struct.pack("<H", 1)
    return bytes(b)


def stamp_bwf(path, epoch_ms, srate=48000):
    """Pose l'heure de début dans le `bext` du WAV (en ajoute un s'il n'y en a pas). True si posé.
    Un fichier qui n'est pas un RIFF/WAVE (RF64 d'une prise de plus de 4 Go, MIDI…) n'est jamais touché."""
    if epoch_ms is None:
        return False
    try:
        with open(path, "r+b") as f:
            chunks = _chunks(f)
            if chunks is None:
                return False
            date, hms, ref = _bext_fields(epoch_ms, srate)
            for cid, off, size in chunks:
                if cid == b"bext":
                    if size < _TREF + 8:
                        return False             # tronqué : on ne fabrique rien par-dessus
                    f.seek(off + _DATE)
                    f.write(date + hms)
                    f.write(struct.pack("<Q", ref))
                    return True
        return _insert_bext(path, epoch_ms, srate)
    except OSError:
        return False


def _insert_bext(path, epoch_ms, srate):
    """Recopie le WAV avec un `bext` juste après l'en-tête RIFF : un fichier neuf, renommé à la place de l'ancien —
    une copie ratée laisse l'original intact."""
    tmp = path + ".bext.part"
    try:
        with open(path, "rb") as src:
            src.seek(4)
            riff_size = int.from_bytes(src.read(4), "little")
            chunk = b"bext" + struct.pack("<I", _BEXT_SIZE) + _new_bext(epoch_ms, srate)
            if riff_size + len(chunk) > 0xFFFFFFFF:
                return False                     # plus de 4 Go : un RIFF ne le dit plus
            src.seek(12)
            with open(tmp, "wb") as dst:
                dst.write(b"RIFF" + struct.pack("<I", riff_size + len(chunk)) + b"WAVE" + chunk)
                shutil.copyfileobj(src, dst, 4 << 20)
        os.replace(tmp, path)
        return True
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        return False


def read_bext(path):
    """{date, time, time_reference} du `bext`, ou None — pour les tests et le contrôle d'une prise."""
    try:
        with open(path, "rb") as f:
            for cid, off, size in _chunks(f) or []:
                if cid == b"bext" and size >= _TREF + 8:
                    f.seek(off + _DATE)
                    d = f.read(10 + 8 + 8)
                    return {"date": d[:10].decode("ascii", "replace"), "time": d[10:18].decode("ascii", "replace"),
                            "time_reference": struct.unpack("<Q", d[18:26])[0]}
    except OSError:
        pass
    return None


def start_epoch_ms(perf, started_at=""):
    """(instant du premier échantillon en ms, sa source). La valeur du moteur si elle est là et plausible — à moins
    de 5 s de l'heure à la seconde qu'il publie aussi —, sinon cette heure à la seconde."""
    approx = None
    with contextlib.suppress(Exception):
        approx = int(time.mktime(time.strptime(started_at, "%Y-%m-%dT%H:%M:%S")) * 1000)
    v = (perf or {}).get("started_epoch_ms")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        if approx is None or abs(v - approx) < 5000:
            return int(round(v)), "engine"
    return approx, ("seconds" if approx is not None else None)


def _run(cmd, timeout=4):
    try:
        # errors="replace" : w32tm écrit dans la page de code de la console (cp850 sur un Windows français), le bridge
        # lit en UTF-8 (PYTHONUTF8) — le décodage cassait dans le thread lecteur, stdout revenait vide et `clock` restait
        # {null, null} sur une machine pourtant synchronisée (vu le 2026-12-10). Les noms de source cherchés sont ASCII.
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def clock_sync():
    """{"synced": True|False|None, "via": …} — None : on ne sait pas le dire sur cette machine."""
    if sys.platform.startswith("linux"):
        out = _run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
        if out is not None:
            return {"synced": out.strip() == "yes", "via": "timedatectl"}
    elif sys.platform == "win32":
        out = _run(["w32tm", "/query", "/status"])
        if out is not None:
            # « Source: Local CMOS Clock » / « Free-running System Clock » = jamais synchronisée ; la langue de Windows
            # change les libellés, pas ces deux noms de source
            low = out.lower()
            return {"synced": not ("local cmos clock" in low or "free-running" in low), "via": "w32tm"}
    elif sys.platform == "darwin":
        out = _run(["sntp", "-t", "2", "time.apple.com"], timeout=5)
        if out is not None:
            with contextlib.suppress(Exception):
                off = float(out.split()[0])              # « +0.012345 +/- … »
                return {"synced": abs(off) < 0.1, "via": "sntp", "offset_s": round(off, 4)}
    return {"synced": None, "via": None}


def songs_from_marks(marks, duration_s=None):
    """La setlist minutée : [{title, slug, line, start_s, end_s}] — un morceau commence à la marque qui le nomme et finit
    au début du suivant (ou à la fin de la prise). Le même morceau rappelé deux fois de suite reste UN morceau."""
    out = []
    for m in marks or []:
        if not isinstance(m, dict):
            continue
        song = m.get("song") if m.get("kind") in ("song", "preset") else None
        if not isinstance(song, dict) or not (song.get("line") or song.get("slug") or song.get("title")):
            continue
        key = song.get("line") or song.get("slug") or song.get("title")
        if out and out[-1]["_key"] == key:
            continue
        sec = float(m.get("sec") or 0.0)
        if out:
            out[-1]["end_s"] = sec
        out.append({"_key": key, "title": song.get("title"), "slug": song.get("slug"), "line": song.get("line"),
                    "start_s": sec, "end_s": None})
    if out and duration_s is not None:
        out[-1]["end_s"] = round(float(duration_s), 1)
    return [{k: v for k, v in s.items() if k != "_key" and v is not None} for s in out]


def wav_duration(path):
    """La durée d'un WAV en secondes, lue dans son en-tête (fmt + taille de data), ou None."""
    try:
        with open(path, "rb") as f:
            fmt = data = None
            for cid, off, size in _chunks(f) or []:
                if cid == b"fmt " and size >= 16:
                    f.seek(off)
                    ch, sr, _, align = struct.unpack("<HIIH", f.read(16)[2:14])
                    fmt = (sr, align)
                elif cid == b"data":
                    data = size
            if fmt and data and fmt[0] and fmt[1]:
                return data / fmt[1] / fmt[0]
    except (OSError, struct.error):
        pass
    return None
