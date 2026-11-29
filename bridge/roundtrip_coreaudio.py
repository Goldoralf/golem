# SPDX-License-Identifier: GPL-3.0-or-later
"""La mesure de l'aller-retour au câble sous macOS, en Core Audio — le pendant de bridge/roundtrip_asio.py (Windows) et
de bridge/roundtrip.py (ALSA, Linux). CODÉ À L'AVEUGLE (2026-11-29) : aucun Mac ne l'a fait tourner
(docs/platforms.md, « macOS — first session on a real Mac »).

Même interface (held, levels, measure, channels, row, parse_sizes, profile, save, Busy), mêmes clics, même callback :
le balayage, la corrélation et la médiane de dix clics viennent de roundtrip.py, le callback duplex de roundtrip_asio.
Seule change la façon d'ouvrir la carte :

· PortAudio, API hôte « Core Audio » (la roue `sounddevice` universal2 embarque sa libportaudio.dylib). L'entrée et la
  sortie sont le MÊME périphérique : un câble boucle une sortie de la carte sur une de ses entrées ; deux périphériques
  (micro et haut-parleurs d'un MacBook) n'ont pas la même horloge, la mesure n'aurait pas de sens.
· Core Audio n'a pas de « périodes » : REAPER y tourne à un tampon par sens. Un réglage s'écrit donc « 128x2 », comme
  sous ASIO, et c'est la clé que monitors._asio_measured relit au buffer ouvert.
· `sd.CoreAudioSettings(change_device_parameters=True, fail_if_conversion_required=True)` : PortAudio règle le
  périphérique à 48 kHz et à la taille demandée, et REFUSE plutôt que de mesurer à travers un convertisseur de taux
  (la mesure serait celle du convertisseur). Une taille ou un taux refusés : une ligne en erreur, jamais une mesure.
· Core Audio est MULTI-CLIENT : la carte n'est jamais « tenue » au sens ASIO, mais un REAPER qui joue sur la même
  sortie mêlerait son son aux clics — REAPER lancé -> Busy, comme sous Windows (la séance l'arrête d'abord).
· LE MICRO DE macOS (TCC) : sans l'autorisation « Microphone » de l'app qui a lancé golem, Core Audio rend du silence
  NUMÉRIQUE (des zéros exacts) au lieu d'une erreur. `levels` le dit en clair — à vérifier sur un vrai Mac.
· TOUJOURS DANS UN PROCESSUS À PART (`python -m bridge.roundtrip_coreaudio '<json>'`), comme sous Windows : un
  pilote de carte qui plante n'emporte pas le bridge.

La carte est identifiée par le NOM du périphérique Core Audio configuré (reaper.ini coreaudioindevnew, le même que
coreaudiooutdevnew) : c'est l'id de cards.connected() sous macOS.

LE RÉSULTAT dans config/cards/coreaudio/<périphérique>.json (état local, gitignoré, sauvegardé avec config/cards/) —
hors du registre des cartes, pour la même raison que config/cards/asio/ (roundtrip_asio.py, en tête).
"""
import json
import os
import re
import subprocess
import sys
import time

from . import roundtrip as RT
from . import roundtrip_asio as RA

RATE = RT.RATE
SECONDS = RT.SECONDS
CLICK_EVERY = RT.CLICK_EVERY
DEFAULT_SIZES = "64x2,128x2,256x2,512x2"
HOSTAPI = "Core Audio"                       # le nom de l'API hôte dans PortAudio (pa_mac_core)
WORKER_TIMEOUT = 45
MAX_CH = RA.MAX_CH
Busy = RT.Busy                               # la même classe partout : latency_check l'attrape une fois


# ── côté bridge : lancer le processus de mesure ───────────────────────────────

def held():
    """Les programmes qui joueraient sur la carte pendant la mesure : le REAPER principal (le Golem Engine n'existe pas
    sous macOS, docs/platforms.md)."""
    try:
        from provision import desktop
        return ["REAPER"] if desktop.reaper_running() else []
    except Exception:
        return []


def _call(req):
    """Le processus de mesure : une requête JSON, une ligne JSON en retour."""
    who = held()
    if who:
        raise Busy(f"the sound card is in use ({', '.join(who)})")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        r = subprocess.run([sys.executable, "-m", "bridge.roundtrip_coreaudio", json.dumps(req)], cwd=root,
                           env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True, text=True,
                           timeout=WORKER_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError("the sound card did not answer (timed out)") from None
    try:
        out = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        tail = ((r.stderr or "").strip().splitlines() or ["no output"])[-1]
        raise RuntimeError(f"the measuring process stopped (code {r.returncode}: {tail[:160]})") from None
    if out.get("busy"):
        raise Busy(out.get("error") or "the sound card is in use")
    if out.get("fatal"):
        raise RuntimeError(out["fatal"])
    return out


def levels(dev, out_ch, seconds=2):
    """Un son de test (1 kHz, −12 dBFS) sur la sortie `out_ch` ; la crête reçue par CHAQUE entrée (dBFS)."""
    return _call({"op": "levels", "dev": dev, "out": int(out_ch), "seconds": seconds})


def measure(dev, period, nper, out_ch, in_ch):
    """{"frames", "spread", "clicks", "peak_db", "declared_frames"} ou {"error"} pour un tampon Core Audio `period`."""
    if int(nper) != 2:
        raise ValueError("Core Audio runs one buffer each way: write sizes as 128x2")
    return _call({"op": "measure", "dev": dev, "period": int(period), "out": int(out_ch), "in": int(in_ch)})


def channels(dev):
    """{"inputs", "outputs"} du périphérique, ou {"error"}."""
    return _call({"op": "channels", "dev": dev})


def row(period, nper, r):
    """La ligne de roundtrip_asio.row : ce que Core Audio DÉCLARE (latence du périphérique + marge de sécurité) en plus."""
    return RA.row(period, nper, r)


def parse_sizes(spec):
    out = RT.parse_sizes(spec or DEFAULT_SIZES)
    if any(n != 2 for _, n in out):
        raise ValueError("Core Audio runs one buffer each way: write sizes as 128x2")
    return out


def _path(device):
    from . import cards
    return os.path.join(cards.CARDS_DIR, "coreaudio", re.sub(r"[^\w-]", "_", str(device)) + ".json")


def profile(device):
    """{rate, frames: {"128x2": 433, …}, at} mesuré pour ce périphérique, ou None."""
    try:
        with open(_path(device), encoding="utf-8") as f:
            return (json.load(f) or {}).get("roundtrip") or None
    except (OSError, ValueError):
        return None


def save(card, frames, rate=RATE, inputs=None, outputs=None):
    """Range les réglages propres dans config/cards/coreaudio/<périphérique>.json (fusionnés avec ceux d'avant au même
    taux, comme roundtrip_asio.save). Rend le chemin."""
    path = _path(card)
    prev = profile(card) or {}
    old = (prev.get("frames") or {}) if prev.get("rate") == rate else {}
    doc = {"device": card, "inputs": inputs, "outputs": outputs,
           "roundtrip": {"rate": rate, "frames": {**old, **frames}, "at": time.strftime("%Y-%m-%d %H:%M")}}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)
    return path


# ── côté processus de mesure : PortAudio + Core Audio ─────────────────────────

def _device(sd, name):
    """(index, info) du périphérique Core Audio `name`, qui doit avoir des entrées ET des sorties."""
    mine = [(i, d) for i, d in enumerate(sd.query_devices()) if sd.query_hostapis(d["hostapi"])["name"] == HOSTAPI]
    hit = next(((i, d) for i, d in mine if d["name"] == name), None) or \
        next(((i, d) for i, d in mine if d["name"].casefold() == str(name).casefold()), None)
    if hit is None:
        raise LookupError(f"Core Audio device not found: {name} (seen: {', '.join(d['name'] for _, d in mine) or 'none'})")
    return hit


def _settings(sd):
    """Le périphérique réglé au taux et à la taille de la mesure, sans convertisseur de taux caché."""
    try:
        return sd.CoreAudioSettings(change_device_parameters=True, fail_if_conversion_required=True)
    except (AttributeError, TypeError):
        return None


def _work(req):
    import numpy as np
    import sounddevice as sd
    try:
        idx, d = _device(sd, req["dev"])
    except LookupError as e:
        return {"fatal": str(e)}
    nin_dev, nout_dev = min(MAX_CH, int(d["max_input_channels"])), min(MAX_CH, int(d["max_output_channels"]))
    if req["op"] == "channels":
        return {"inputs": nin_dev, "outputs": nout_dev}
    if not nin_dev or not nout_dev:
        return {"fatal": f"{req['dev']} has no {'inputs' if not nin_dev else 'outputs'}: "
                         "the cable must go from an output of the card to one of its inputs"}
    out_ch = int(req["out"])
    if out_ch > nout_dev:
        return {"error": f"the card has {nout_dev} outputs"}
    extra = _settings(sd)
    try:
        if req["op"] == "levels":
            n = int(RATE * float(req.get("seconds") or 2))
            play = np.zeros((n, out_ch), np.float32)
            play[:, out_ch - 1] = 0.25 * np.sin(2 * np.pi * 1000 * np.arange(n) / RATE)
            rec, err, _ = RA._duplex(sd, idx, 256, nin_dev, out_ch, play, n, extra=extra)
            if err:
                return {"error": err}
            if not rec.any():
                # des zéros EXACTS sur toutes les entrées : une vraie carte a toujours un bruit de fond — c'est macOS qui
                # refuse le micro à ce programme (TCC), pas un câble mal branché
                return {"inputs": [None] * nin_dev,
                        "error": "macOS gave pure silence on every input: allow the microphone for the app that "
                                 "started golem (System Settings ▸ Privacy & Security ▸ Microphone), then start golem again"}
            skip = RATE // 4
            return {"inputs": [RT._peak_db(rec[skip:, c].tolist()) for c in range(nin_dev)]}
        period, in_ch = int(req["period"]), int(req["in"])
        if in_ch > nin_dev:
            return {"error": f"the card has {nin_dev} inputs"}
        n = (RATE * SECONDS // period) * period
        burst = RT._burst()
        starts = list(range(CLICK_EVERY, n - CLICK_EVERY, CLICK_EVERY))
        play = np.zeros((n, out_ch), np.float32)
        for k in starts:
            play[k:k + len(burst), out_ch - 1] = burst
        rec, err, declared = RA._duplex(sd, idx, period, in_ch, out_ch, play, n, extra=extra)
        if err:
            return {"error": err}
        x = rec[:, in_ch - 1].tolist()
        peak = RT._peak_db(x)
        lags = [j for j in (RT._lag(x[k:k + CLICK_EVERY], burst) for k in starts) if j is not None]
        if len(lags) < len(starts) // 2:
            return {"error": f"no return on input {in_ch} (peak {peak:.1f} dBFS)", "peak_db": peak}
        lags.sort()
        return {"frames": lags[len(lags) // 2], "spread": lags[-1] - lags[0], "clicks": len(lags), "peak_db": peak,
                "declared_frames": declared}
    except sd.PortAudioError as e:
        msg = str(e)
        # Core Audio : le périphérique pris en mode exclusif (« hog mode ») par un autre programme
        if "device unavailable" in msg.lower() or "hog" in msg.lower():
            return {"busy": True, "error": f"the sound card could not be opened ({msg})"}
        return {"error": msg}


if __name__ == "__main__":
    if sys.platform != "darwin" or len(sys.argv) != 2:
        print(json.dumps({"fatal": "usage (macOS): python -m bridge.roundtrip_coreaudio '<json request>'"}))
        sys.exit(2)
    try:
        res = _work(json.loads(sys.argv[1]))
    except Exception as e:                      # tout finit en une ligne JSON : le bridge lit la dernière ligne
        res = {"fatal": f"{type(e).__name__}: {e}"}
    print(json.dumps(res))
