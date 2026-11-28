#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesure la latence ALLER-RETOUR réelle de la carte son, au câble : le chiffre qu'on met face aux « 3 ms » d'un Kemper.

    golem stop                                   # la carte doit être libre : le moteur la tient sinon
    ./tools/check-roundtrip.py                   # sortie 2 -> entrée 2, buffers 64/96/128/256 × 2 et 3 périodes
    ./tools/check-roundtrip.py --sizes 96x2,96x3 --out 1 --in 2
    ./tools/check-roundtrip.py --no-save         # ne range pas le résultat dans config/cards/<carte>.json
    golem desktop                                # (ou golem server) : le moteur reprend la carte

CÂBLAGE : un câble jack de la SORTIE --out vers l'ENTRÉE --in de la même carte. Sur la carte : DIRECT MONITOR ÉTEINT
(sinon l'entrée repart vers la sortie et la boucle siffle), entrée en niveau ligne (pas INST, pas de 48V), gain vers
14 h. Les clics sortent aussi sur les baffles branchés à cette sortie : baisser le casque.

POURQUOI CE SCRIPT EXISTE (2026-11-28, portable de dev, Volt 276) : l'écran disait 2,7 ms à 64 échantillons ; le câble
a dit 9,2 ms. L'écran comptait deux périodes, le moteur en ouvre trois, et la carte ajoute 3 à 5 ms (USB, convertisseurs)
que rien ne déclare. `jack_iodelay` ne convient pas : JACK2 en mode asynchrone ajoute une période que ni REAPER ni le
Golem Engine n'ajoutent, et en mode synchrone (-S) son client ne tournait pas.

COMMENT : la carte ouverte en ALSA brut, capture et lecture LIÉES (snd_pcm_link), le tampon de lecture amorcé de N
périodes de silence, puis à chaque cycle une période lue et une écrite — le rythme d'Ardour et de REAPER. Un balayage
de 5 ms part toutes les 0,5 s ; l'écart (corrélation) entre ce qui est écrit et ce qui revient, en trames, EST
l'aller-retour qu'un moteur synchrone à ce réglage fait entendre (tampon de lecture + carte). Dix clics par réglage ;
ils tombent à la même trame quand la mesure est propre.

RÉSULTAT RANGÉ dans config/cards/<carte>.json (état local, gitignoré) sous `roundtrip` : {"rate", "frames":
{"64x3": 442, …}, "at"}. Le bridge s'en sert pour afficher la latence (monitors._read_latency_ms).

DANGER : JOUE DES CLICS sur la sortie choisie. Jamais pendant qu'on joue ; refuse si la carte est tenue (moteur lancé).
"""
import argparse
import contextlib
import ctypes as C
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

RATE, NCH = 48000, 2
STREAM_PLAYBACK, STREAM_CAPTURE = 0, 1
ACCESS_RW_INTERLEAVED, FORMAT_S32_LE = 3, 10
CLICK_EVERY = RATE // 2
SECONDS = 6

A = C.CDLL("libasound.so.2")
A.snd_strerror.restype = C.c_char_p
for _f in ("snd_pcm_readi", "snd_pcm_writei"):
    getattr(A, _f).argtypes = (C.c_void_p, C.c_void_p, C.c_ulong)
    getattr(A, _f).restype = C.c_long
A.snd_pcm_link.argtypes = (C.c_void_p, C.c_void_p)
A.snd_pcm_close.argtypes = (C.c_void_p,)


class Busy(RuntimeError):
    pass


def _chk(r, what):
    if r < 0:
        msg = A.snd_strerror(r).decode()
        if r == -16:                                          # EBUSY
            raise Busy(msg)
        raise RuntimeError(f"{what}: {msg}")
    return r


def _open(dev, stream, period, nper):
    pcm, hw = C.c_void_p(), C.c_void_p()
    _chk(A.snd_pcm_open(C.byref(pcm), dev.encode(), stream, 0), "open")
    _chk(A.snd_pcm_hw_params_malloc(C.byref(hw)), "hw_params")
    try:
        _chk(A.snd_pcm_hw_params_any(pcm, hw), "any")
        _chk(A.snd_pcm_hw_params_set_access(pcm, hw, ACCESS_RW_INTERLEAVED), "access")
        _chk(A.snd_pcm_hw_params_set_format(pcm, hw, FORMAT_S32_LE), "format S32_LE")
        _chk(A.snd_pcm_hw_params_set_channels(pcm, hw, NCH), f"{NCH} channels")
        _chk(A.snd_pcm_hw_params_set_rate(pcm, hw, RATE, 0), f"rate {RATE}")
        _chk(A.snd_pcm_hw_params_set_period_size(pcm, hw, C.c_ulong(period), 0), f"period {period}")
        _chk(A.snd_pcm_hw_params_set_periods(pcm, hw, nper, 0), f"{nper} periods")
        _chk(A.snd_pcm_hw_params(pcm, hw), "apply")
    except Exception:
        A.snd_pcm_close(pcm)
        raise
    finally:
        A.snd_pcm_hw_params_free(hw)
    return pcm


def _burst():
    n = 240                                                   # 5 ms, 500 Hz -> 8 kHz, -12 dBFS
    t = np.arange(n) / RATE
    return 0.25 * np.sin(2 * np.pi * (500 * t + 7500 / (2 * t[-1]) * t ** 2)) * np.hanning(n)


def measure(dev, period, nper, out_ch, in_ch):
    """{"frames", "spread", "clicks", "peak_db"} ou {"error"} pour un réglage period × nper."""
    n = (RATE * SECONDS // period) * period
    burst = _burst()
    starts = list(range(CLICK_EVERY, n - CLICK_EVERY, CLICK_EVERY))
    out = np.zeros((n, NCH), dtype=np.int32)
    for k in starts:
        out[k:k + len(burst), out_ch - 1] = (burst * 2 ** 31).astype(np.int32)
    rec = np.zeros((n, NCH), dtype=np.int32)
    play = _open(dev, STREAM_PLAYBACK, period, nper)
    try:
        cap = _open(dev, STREAM_CAPTURE, period, nper)
    except Exception:
        A.snd_pcm_close(play)
        raise
    try:
        _chk(A.snd_pcm_link(cap, play), "link")
        silence = np.zeros((period, NCH), dtype=np.int32)
        for _ in range(nper):                                 # le tampon de lecture plein : le départ des deux flux
            _chk(A.snd_pcm_writei(play, silence.ctypes.data, period), "prefill")
        buf = np.zeros((period, NCH), dtype=np.int32)
        for i in range(0, n, period):
            if A.snd_pcm_readi(cap, buf.ctypes.data, period) != period:
                return {"error": f"xrun (capture) at frame {i}"}
            rec[i:i + period] = buf
            blk = np.ascontiguousarray(out[i:i + period])
            if A.snd_pcm_writei(play, blk.ctypes.data, period) != period:
                return {"error": f"xrun (playback) at frame {i}"}
    finally:
        A.snd_pcm_close(cap)
        A.snd_pcm_close(play)
    x = rec[:, in_ch - 1].astype(np.float64) / 2 ** 31
    peak = float(20 * np.log10(np.abs(x).max() + 1e-12))
    lags = []
    for k in starts:
        cc = np.abs(np.correlate(x[k:k + CLICK_EVERY], burst, mode="valid"))
        j = int(cc.argmax())
        if cc[j] > 1e-3:
            lags.append(j)
    if len(lags) < len(starts) // 2:
        return {"error": f"no return on input {in_ch} (peak {peak:.1f} dBFS) — cable, gain, DIRECT MONITOR?",
                "peak_db": round(peak, 1)}
    lags = np.array(lags)
    return {"frames": int(np.median(lags)), "spread": int(lags.max() - lags.min()), "clicks": len(lags),
            "peak_db": round(peak, 1)}


def save(card, rate, frames):
    from bridge import cards
    path = cards._path(card)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        print(f"· {path} absent : résultat non rangé (carte jamais vue par golem)")
        return None
    prev = ((doc.get("roundtrip") or {}).get("frames") or {}) if (doc.get("roundtrip") or {}).get("rate") == rate else {}
    doc["roundtrip"] = {"rate": rate, "frames": {**prev, **frames}, "at": time.strftime("%Y-%m-%d %H:%M")}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--card", help="id ALSA (défaut : la carte active de golem)")
    ap.add_argument("--sizes", default="64x2,64x3,96x2,96x3,128x2,128x3,256x2,256x3",
                    help="réglages buffer×périodes, séparés par des virgules")
    ap.add_argument("--out", type=int, default=2, help="sortie bouclée (1 ou 2)")
    ap.add_argument("--in", dest="inp", type=int, default=2, help="entrée bouclée (1 ou 2)")
    ap.add_argument("--no-save", action="store_true", help="ne pas ranger dans config/cards/<carte>.json")
    a = ap.parse_args()
    card = a.card
    if not card:
        from bridge import config as BC
        card = BC.alsa_card()
    if not card:
        sys.exit("aucune carte active : --card <id ALSA>")
    with contextlib.suppress(OSError):
        os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(70))
    dev = f"hw:{card}"
    print(f"→ {dev} · sortie {a.out} → entrée {a.inp} · {RATE} Hz")
    frames = {}
    for spec in a.sizes.split(","):
        period, nper = (int(v) for v in spec.lower().split("x"))
        try:
            r = measure(dev, period, nper, a.out, a.inp)
        except Busy:
            sys.exit(f"✗ {dev} est tenue (le moteur ?) : `golem stop`, mesurer, puis `golem desktop`")
        except RuntimeError as e:
            print(f"  {period}×{nper} : refusé par la carte ({e})")
            continue
        if "error" in r:
            print(f"  {period}×{nper} : ✗ {r['error']}")
            continue
        ms = r["frames"] / RATE * 1000
        card_ms = (r["frames"] - nper * period) / RATE * 1000
        flag = "" if r["spread"] <= 2 else f"  ⚠ dispersion {r['spread']} trames"
        print(f"  {period}×{nper} : {ms:5.2f} ms aller-retour ({r['frames']} trames) · tampon {nper * period / RATE * 1000:.2f} ms"
              f" + carte {card_ms:.2f} ms · {r['clicks']} clics{flag}")
        if r["spread"] <= 2:
            frames[f"{period}x{nper}"] = r["frames"]
    if frames and not a.no_save:
        p = save(card, RATE, frames)
        if p:
            print(f"✓ rangé dans {os.path.relpath(p, ROOT)} ({len(frames)} réglages)")


if __name__ == "__main__":
    main()
