# SPDX-License-Identifier: GPL-3.0-or-later
"""La mesure de l'aller-retour au câble (sortie -> câble -> entrée de la même carte), en ALSA brut — Linux.

Le cœur de tools/check-roundtrip.py et de l'écran guidé (bridge/latency_check.py, Settings ▸ Gear ▸ Soundcard ▸
Measure latency). Pourquoi cette mesure, ce qu'elle a appris : docs/low-latency-linux.md §4.

COMMENT : capture et lecture LIÉES (snd_pcm_link), le tampon de lecture amorcé de N périodes de silence, puis à chaque
cycle une période lue et une écrite — le rythme d'Ardour et de REAPER. Un balayage de 5 ms part toutes les 0,5 s ;
l'écart (corrélation) entre ce qui est écrit et ce qui revient, en trames, EST l'aller-retour qu'un moteur synchrone à
ce réglage fait entendre (tampon de lecture + carte). Dix clics par réglage ; ils tombent à la même trame quand la
mesure est propre.

LA CARTE DOIT ÊTRE LIBRE : le moteur la tient sinon (Busy). Le nombre de canaux est celui que la carte impose (2 sur
une Volt, 18 sur un XR18) : on ouvre au minimum qu'elle accepte, la sortie et l'entrée choisies y sont des colonnes.
"""
import ctypes as C
import json
import math
import os
import struct
import time

RATE = 48000
STREAM_PLAYBACK, STREAM_CAPTURE = 0, 1
ACCESS_RW_INTERLEAVED, FORMAT_S32_LE, FORMAT_S24_3LE = 3, 10, 32
CLICK_EVERY = RATE // 2
SECONDS = 6
DEFAULT_SIZES = "64x2,64x3,96x2,96x3,128x2,128x3,256x2,256x3"

_A = None


class Busy(RuntimeError):
    """La carte est tenue par un autre programme (le moteur)."""


def _alsa():
    global _A
    if _A is None:
        a = C.CDLL("libasound.so.2")
        a.snd_strerror.restype = C.c_char_p
        for f in ("snd_pcm_readi", "snd_pcm_writei"):
            getattr(a, f).argtypes = (C.c_void_p, C.c_void_p, C.c_ulong)
            getattr(a, f).restype = C.c_long
        a.snd_pcm_link.argtypes = (C.c_void_p, C.c_void_p)
        a.snd_pcm_close.argtypes = (C.c_void_p,)
        a.snd_pcm_hw_params_get_channels_min.argtypes = (C.c_void_p, C.POINTER(C.c_uint))
        _A = a
    return _A


def _chk(r, what):
    if r < 0:
        msg = _alsa().snd_strerror(r).decode()
        if r == -16:                                          # EBUSY
            raise Busy(msg)
        raise RuntimeError(f"{what}: {msg}")
    return r


def _open(dev, stream, period, nper):
    """(pcm, canaux, octets par échantillon) ouvert à 48 kHz, period × nper, au nombre de canaux minimum que la carte
    accepte. S32_LE, sinon S24_3LE : « hw: » ne convertit rien, et un XR18 ne parle que 24 bits sur 3 octets."""
    A = _alsa()
    pcm, hw = C.c_void_p(), C.c_void_p()
    _chk(A.snd_pcm_open(C.byref(pcm), dev.encode(), stream, 0), "open")
    _chk(A.snd_pcm_hw_params_malloc(C.byref(hw)), "hw_params")
    try:
        _chk(A.snd_pcm_hw_params_any(pcm, hw), "any")
        nch = C.c_uint(0)
        _chk(A.snd_pcm_hw_params_get_channels_min(hw, C.byref(nch)), "channels")
        nch = max(1, nch.value)
        _chk(A.snd_pcm_hw_params_set_access(pcm, hw, ACCESS_RW_INTERLEAVED), "access")
        width = 4
        if A.snd_pcm_hw_params_set_format(pcm, hw, FORMAT_S32_LE) < 0:
            width = 3
            _chk(A.snd_pcm_hw_params_set_format(pcm, hw, FORMAT_S24_3LE), "format S32_LE or S24_3LE")
        _chk(A.snd_pcm_hw_params_set_channels(pcm, hw, nch), f"{nch} channels")
        _chk(A.snd_pcm_hw_params_set_rate(pcm, hw, RATE, 0), f"rate {RATE}")
        _chk(A.snd_pcm_hw_params_set_period_size(pcm, hw, C.c_ulong(period), 0), f"period {period}")
        _chk(A.snd_pcm_hw_params_set_periods(pcm, hw, nper, 0), f"{nper} periods")
        _chk(A.snd_pcm_hw_params(pcm, hw), "apply")
    except Exception:
        A.snd_pcm_close(pcm)
        raise
    finally:
        A.snd_pcm_hw_params_free(hw)
    return pcm, nch, width


def _pack24(b):
    """int32 -> 24 bits sur 3 octets (petit-boutiste) : l'octet de poids faible tombe."""
    out = bytearray(len(b) // 4 * 3)
    for k in range(3):
        out[k::3] = b[k + 1::4]
    return out


def _unpack24(b):
    """24 bits sur 3 octets -> int32."""
    out = bytearray(len(b) // 3 * 4)
    for k in range(3):
        out[k + 1::4] = b[k::3]
    return out


def _burst():
    """5 ms, balayage 500 Hz -> 8 kHz, −12 dBFS, fenêtré (Hann)."""
    n = 240
    out = []
    for i in range(n):
        t = i / RATE
        tn = (n - 1) / RATE
        ph = 2 * math.pi * (500 * t + 7500 / (2 * tn) * t * t)
        out.append(0.25 * math.sin(ph) * (0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1))))
    return out


def _ptr(buf, offset):
    return C.addressof((C.c_char * (len(buf) - offset)).from_buffer(buf, offset))


def _duplex(dev, period, nper, play_fn, seconds):
    """Joue `play_fn(nch_out, n)` (bytearray int32 entrelacé, n trames) et enregistre en même temps, liés, au rythme
    d'un moteur. Rend (enregistrement bytearray int32 entrelacé, canaux d'entrée, None) ou (None, 0, « xrun … »)."""
    A = _alsa()
    play, pch, pw = _open(dev, STREAM_PLAYBACK, period, nper)
    try:
        cap, cch, cw = _open(dev, STREAM_CAPTURE, period, nper)
    except Exception:
        A.snd_pcm_close(play)
        raise
    try:
        n = (RATE * seconds // period) * period
        out = play_fn(pch, n)
        if pw == 3:
            out = _pack24(out)
        rec = bytearray(cw * n * cch)
        _chk(A.snd_pcm_link(cap, play), "link")
        silence = bytearray(pw * period * pch)
        for _ in range(nper):                                 # le tampon de lecture plein : le départ des deux flux
            _chk(A.snd_pcm_writei(play, _ptr(silence, 0), period), "prefill")
        for i in range(0, n, period):
            if A.snd_pcm_readi(cap, _ptr(rec, cw * i * cch), period) != period:
                return None, 0, f"xrun (capture) at frame {i}"
            if A.snd_pcm_writei(play, _ptr(out, pw * i * pch), period) != period:
                return None, 0, f"xrun (playback) at frame {i}"
        return (_unpack24(rec) if cw == 3 else rec), cch, None
    finally:
        A.snd_pcm_close(cap)
        A.snd_pcm_close(play)


def _channel(rec, nch, ch):
    """Les échantillons (float, ±1) de l'entrée `ch` (1…) d'un enregistrement entrelacé."""
    v = memoryview(rec).cast("i")
    return [x / 2 ** 31 for x in v[ch - 1::nch]]


def _write(out, nch, ch, frame, value):
    struct.pack_into("<i", out, 4 * (frame * nch + ch - 1), max(-2 ** 31, min(2 ** 31 - 1, int(value * 2 ** 31))))


def _peak_db(x):
    return round(20 * math.log10(max((abs(v) for v in x), default=0.0) + 1e-12), 1)


def levels(dev, out_ch, seconds=2):
    """Un son de test (1 kHz, −12 dBFS) sur la sortie `out_ch` ; la crête reçue par CHAQUE entrée (dBFS). Sert à
    trouver l'entrée bouclée et à régler son gain avant la mesure."""
    def tone(nch, n):
        if out_ch > nch:
            raise ValueError(f"the card has {nch} outputs")
        o = bytearray(4 * n * nch)
        for i in range(n):
            _write(o, nch, out_ch, i, 0.25 * math.sin(2 * math.pi * 1000 * i / RATE))
        return o
    rec, nch, err = _duplex(dev, 256, 3, tone, seconds)
    if err:
        return {"error": err}
    skip = RATE // 4                                          # le début du flux, avant que le son revienne
    return {"inputs": [_peak_db(_channel(rec, nch, c)[skip:]) for c in range(1, nch + 1)]}


def _lag(seg, burst):
    """L'arrivée du balayage dans `seg` (trames), par corrélation AUTOUR de la crête (pas sur tout le segment : sans
    numpy, 0,5 s × 240 points par clic coûterait des secondes). None sans retour."""
    if not seg:
        return None
    top = max(range(len(seg)), key=lambda i: abs(seg[i]))
    if abs(seg[top]) < 1e-3:
        return None
    best, at = 0.0, None
    L = len(burst)
    for j in range(max(0, top - L - 64), min(len(seg) - L, top + 64) + 1):
        c = abs(sum(seg[j + k] * burst[k] for k in range(L)))
        if c > best:
            best, at = c, j
    return at


def measure(dev, period, nper, out_ch, in_ch):
    """{"frames", "spread", "clicks", "peak_db"} ou {"error"} pour un réglage period × nper."""
    burst = _burst()
    starts = []

    def clicks(nch, n):
        if out_ch > nch:
            raise ValueError(f"the card has {nch} outputs")
        starts[:] = list(range(CLICK_EVERY, n - CLICK_EVERY, CLICK_EVERY))
        o = bytearray(4 * n * nch)
        for k in starts:
            for i, v in enumerate(burst):
                _write(o, nch, out_ch, k + i, v)
        return o
    rec, nch, err = _duplex(dev, period, nper, clicks, SECONDS)
    if err:
        return {"error": err}
    if in_ch > nch:
        return {"error": f"the card has {nch} inputs"}
    x = _channel(rec, nch, in_ch)
    peak = _peak_db(x)
    lags = [j for j in (_lag(x[k:k + CLICK_EVERY], burst) for k in starts) if j is not None]
    if len(lags) < len(starts) // 2:
        return {"error": f"no return on input {in_ch} (peak {peak:.1f} dBFS)", "peak_db": peak}
    lags.sort()
    return {"frames": lags[len(lags) // 2], "spread": lags[-1] - lags[0], "clicks": len(lags), "peak_db": peak}


def row(period, nper, r):
    """Une ligne de résultat lisible (ms), à partir de `measure`."""
    if "error" in r:
        return {"size": f"{period}x{nper}", "period": period, "periods": nper, "error": r["error"]}
    return {"size": f"{period}x{nper}", "period": period, "periods": nper, "frames": r["frames"],
            "ms": round(r["frames"] / RATE * 1000, 2), "buffer_ms": round(nper * period / RATE * 1000, 2),
            "card_ms": round((r["frames"] - nper * period) / RATE * 1000, 2), "clicks": r["clicks"],
            "clean": r["spread"] <= 2}


def parse_sizes(spec):
    out = []
    for s in str(spec or DEFAULT_SIZES).split(","):
        period, nper = (int(v) for v in s.lower().strip().split("x"))
        out.append((period, nper))
    return out


def save(card, frames, rate=RATE):
    """Range les réglages PROPRES dans config/cards/<carte>.json `roundtrip` (état local) ; le bridge s'en sert pour
    afficher la latence (monitors.latency_from_hw). Rend le chemin, ou None si la carte n'a pas de fiche et ne se sonde
    pas. Pas de fiche : la carte est inscrite au registre d'abord (cards.remember) — comme les pilotes ASIO sous
    Windows (config/cards/asio/), la mesure ne se perd plus en silence (iTwo, portable de test, 2026-11-29 : saved
    false, rien rangé). Une fiche réduite à `roundtrip` n'est pas posée : le registre attend une carte sondée."""
    from . import cards
    path = cards._path(card)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = cards.remember(card)
        if not doc:
            return None
    prev = ((doc.get("roundtrip") or {}).get("frames") or {}) if (doc.get("roundtrip") or {}).get("rate") == rate else {}
    doc["roundtrip"] = {"rate": rate, "frames": {**prev, **frames}, "at": time.strftime("%Y-%m-%d %H:%M")}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)
    return path
