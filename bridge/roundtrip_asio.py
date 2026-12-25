# SPDX-License-Identifier: GPL-3.0-or-later
"""La mesure de l'aller-retour au câble sous WINDOWS, en ASIO — le pendant de bridge/roundtrip.py (ALSA, Linux).

Même mesure, même interface (levels, measure, row, parse_sizes, save, Busy), mêmes clics : le balayage, la corrélation
et la médiane de dix clics viennent de roundtrip.py, sans copie. Seule change la façon d'ouvrir la carte :

· PortAudio, compilé avec ASIO (la roue `sounddevice`, SD_ENABLE_ASIO=1) — la même couche que le Golem Engine sous
  Windows ; capture et lecture dans le MÊME callback, au même compteur d'échantillons : l'écart entre ce qui est écrit
  et ce qui revient EST l'aller-retour qu'un moteur ASIO fait entendre à ce buffer (deux buffers + la carte).
· ASIO n'a pas de « périodes » : il tourne toujours en DOUBLE tampon. Un réglage s'écrit donc « 128x2 », et rien
  d'autre n'est accepté (la clé reste celle de config/cards/<carte>.json, lue par monitors).
· UN PILOTE QUI IMPOSE SA TAILLE (la Volt a tourné à 512 quand golem demandait 256, 2026-11-24) : PortAudio
  s'adapterait en AJOUTANT un tampon, et la mesure serait rangée sous la mauvaise taille. On demande d'abord au
  pilote ce qu'il accepte (PaAsio_GetAvailableBufferSizes, la règle de bridge/asio_probe.sizes) ; une taille
  refusée est une ligne en erreur, jamais une mesure.
· TOUJOURS DANS UN PROCESSUS À PART (`python -m bridge.roundtrip_asio '<json>'`), comme bridge/asio_probe : importer
  PortAudio charge TOUS les pilotes ASIO de la machine, et un pilote qui plante n'emporte pas le bridge.
· LA CARTE DOIT ÊTRE LIBRE : la plupart des pilotes ASIO sont mono-client. REAPER ou le Golem Engine lancés -> Busy.

La carte est identifiée par le NOM DU PILOTE ASIO de golem (reaper.ini asio_driver_name, desktop_audio.settings) :
c'est l'id de cards.connected() sous Windows.

LE RÉSULTAT dans config/cards/asio/<pilote>.json (état local, gitignoré, sauvegardé avec config/cards/) — PAS dans
config/cards/<id>.json : cette fiche-là est le REGISTRE des cartes (cards.registry), qui nourrit le choix de carte des
modes. La première version y créait une fiche « Universal Audio Volt » et les modes montraient la Volt deux fois, à côté
de « asio:Universal Audio Volt » (2026-11-29). Lu par monitors._asio_measured.
"""
import json
import os
import re
import subprocess
import sys
import time

from . import roundtrip as RT

RATE = RT.RATE
SECONDS = RT.SECONDS
CLICK_EVERY = RT.CLICK_EVERY
DEFAULT_SIZES = "64x2,128x2,256x2,512x2"
ENGINE_IMAGES = ("ardour9-lua.exe",)          # le Golem Engine sous Windows (bridge/engine/ardour.py PROC_NAMES)
WORKER_TIMEOUT = 45
MAX_CH = 18
Busy = RT.Busy                                # la même classe : un appelant qui attrape RT.Busy l'attrape aussi


# ── côté bridge : lancer le processus de mesure ───────────────────────────────

def held():
    """Les programmes qui tiennent (ou peuvent tenir) le pilote ASIO : REAPER principal, le Golem Engine."""
    out = []
    try:
        from provision import desktop
        if desktop.reaper_running():
            out.append("REAPER")
    except Exception:
        pass
    try:
        raw = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout or b""
        names = {ln.split(",")[0].strip('"').lower()
                 for ln in raw.decode("mbcs" if sys.platform == "win32" else "utf-8", errors="replace").splitlines()
                 if ln.startswith('"')}
        out += ["Golem Engine" for img in ENGINE_IMAGES if img in names]
    except (OSError, subprocess.SubprocessError):
        pass
    return out


def _call(req):
    """Le processus de mesure : une requête JSON, une ligne JSON en retour."""
    who = held()
    if who:
        raise Busy(f"the ASIO driver is in use ({', '.join(who)})")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {**os.environ, "SD_ENABLE_ASIO": "1", "PYTHONUTF8": "1"}
    try:
        r = subprocess.run([sys.executable, "-m", "bridge.roundtrip_asio", json.dumps(req)], cwd=root, env=env,
                           capture_output=True, text=True, timeout=WORKER_TIMEOUT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RuntimeError("the ASIO driver did not answer (timed out)") from None
    try:
        out = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        tail = ((r.stderr or "").strip().splitlines() or ["no output"])[-1]
        raise RuntimeError(f"the measuring process stopped (code {r.returncode}: {tail[:160]})") from None
    if out.get("busy"):
        raise Busy(out.get("error") or "the ASIO driver is in use")
    if out.get("fatal"):
        raise RuntimeError(out["fatal"])
    return out


def levels(dev, out_ch, seconds=2):
    """Un son de test (1 kHz, −12 dBFS) sur la sortie `out_ch` ; la crête reçue par CHAQUE entrée (dBFS)."""
    return _call({"op": "levels", "dev": dev, "out": int(out_ch), "seconds": seconds})


def measure(dev, period, nper, out_ch, in_ch):
    """{"frames", "spread", "clicks", "peak_db", "declared_frames"} ou {"error"} pour un buffer ASIO `period`."""
    if int(nper) != 2:
        raise ValueError("ASIO always runs two buffers")
    return _call({"op": "measure", "dev": dev, "period": int(period), "out": int(out_ch), "in": int(in_ch)})


def channels(dev):
    """{"inputs", "outputs"} que le pilote ouvre, ou {"error"}."""
    return _call({"op": "channels", "dev": dev})


def row(period, nper, r):
    """La ligne de roundtrip.row, plus ce que le PILOTE déclare (ms) — l'écart, c'est ce qu'il ne compte pas."""
    w = RT.row(period, nper, r)
    if "error" not in r and r.get("declared_frames"):
        w["declared_ms"] = round(r["declared_frames"] / RATE * 1000, 2)
    return w


def parse_sizes(spec):
    out = RT.parse_sizes(spec or DEFAULT_SIZES)
    if any(n != 2 for _, n in out):
        raise ValueError("ASIO always runs two buffers: write sizes as 128x2")
    return out


def _path(driver):
    from . import cards
    return os.path.join(cards.CARDS_DIR, "asio", re.sub(r"[^\w-]", "_", str(driver)) + ".json")


def profile(driver):
    """{rate, frames: {"128x2": 433, …}, at} mesuré pour ce pilote, ou None."""
    try:
        with open(_path(driver), encoding="utf-8") as f:
            return (json.load(f) or {}).get("roundtrip") or None
    except (OSError, ValueError):
        return None


def save(card, frames, rate=RATE, inputs=None, outputs=None):
    """Range les réglages propres dans config/cards/asio/<pilote>.json (fusionnés avec ceux d'avant au même taux,
    comme roundtrip.save). Rend le chemin."""
    path = _path(card)
    prev = profile(card) or {}
    old = (prev.get("frames") or {}) if prev.get("rate") == rate else {}
    doc = {"driver": card, "inputs": inputs, "outputs": outputs,
           "roundtrip": {"rate": rate, "frames": {**old, **frames}, "at": time.strftime("%Y-%m-%d %H:%M")}}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)
    return path


# ── côté processus de mesure : PortAudio + ASIO ───────────────────────────────

def _device(sd, name):
    asio = [(i, d) for i, d in enumerate(sd.query_devices()) if sd.query_hostapis(d["hostapi"])["name"] == "ASIO"]
    for i, d in asio:
        if d["name"] == name:
            return i, d
    for i, d in asio:
        if d["name"].casefold() == str(name).casefold():
            return i, d
    raise LookupError(f"ASIO driver not found: {name} (seen: {', '.join(d['name'] for _, d in asio) or 'none'})")


def _buffer_info(sd, idx):
    """{min, max, preferred, granularity} du pilote (PaAsio_GetAvailableBufferSizes), ou None."""
    import ctypes as C
    try:
        lib = C.CDLL(sd._libname)                 # la DLL déjà chargée par sounddevice : le même état PortAudio
        f = lib.PaAsio_GetAvailableBufferSizes
        f.argtypes = (C.c_int,) + (C.POINTER(C.c_long),) * 4
        vals = [C.c_long() for _ in range(4)]
        if f(idx, *(C.byref(v) for v in vals)) != 0:
            return None
        return dict(zip(("min", "max", "preferred", "granularity"), (v.value for v in vals)))
    except (OSError, AttributeError):
        return None


def _duplex(sd, idx, period, nin, nout, play, n, extra=None):
    """Joue `play` (n × nout, float32) et enregistre nin entrées dans le MÊME callback. (rec n × nin, None) ou
    (None, « xrun … »). `extra` : les réglages propres à l'API hôte (sd.CoreAudioSettings sous macOS,
    bridge/roundtrip_coreaudio.py) ; rien sous ASIO."""
    import numpy as np
    rec = np.zeros((n, nin), np.float32)
    pos, bad, calls = [0], [], [0]

    def cb(indata, outdata, frames, t, status):
        p = pos[0]
        k = max(0, min(frames, n - p))
        outdata.fill(0)
        if k:
            outdata[:k] = play[p:p + k]
            rec[p:p + k] = indata[:k, :nin]
        calls[0] += 1
        # les premiers cycles : PortAudio amorce la sortie, un drapeau d'amorçage n'est pas une perte
        if (status.input_overflow or status.output_underflow) and calls[0] > 4 and not bad:
            bad.append(p)
        pos[0] = p + frames
        if pos[0] >= n:
            raise sd.CallbackStop
    kw = {"extra_settings": extra} if extra is not None else {}
    with sd.Stream(device=(idx, idx), samplerate=RATE, blocksize=period, channels=(nin, nout), dtype="float32",
                   latency=period / RATE, callback=cb, prime_output_buffers_using_stream_callback=False, **kw) as st:
        lat = st.latency
        while st.active:
            sd.sleep(50)
    if bad:
        return None, f"xrun at frame {bad[0]}", None
    return rec, None, round(lat[0] * RATE) + round(lat[1] * RATE)


def _work(req):
    import numpy as np
    import sounddevice as sd
    try:
        idx, d = _device(sd, req["dev"])
    except LookupError as e:
        return {"fatal": str(e)}
    if req["op"] == "channels":                    # le vrai nombre (desktop_audio._open_all_channels), pas MAX_CH
        return {"inputs": int(d["max_input_channels"]), "outputs": int(d["max_output_channels"])}
    nin_dev, nout_dev = min(MAX_CH, int(d["max_input_channels"])), min(MAX_CH, int(d["max_output_channels"]))
    out_ch = int(req["out"])
    if out_ch > nout_dev:
        return {"error": f"the card has {nout_dev} outputs"}
    try:
        if req["op"] == "levels":
            n = int(RATE * float(req.get("seconds") or 2))
            play = np.zeros((n, out_ch), np.float32)
            play[:, out_ch - 1] = 0.25 * np.sin(2 * np.pi * 1000 * np.arange(n) / RATE)
            rec, err, _ = _duplex(sd, idx, 256, nin_dev, out_ch, play, n)
            if err:
                return {"error": err}
            skip = RATE // 4
            return {"inputs": [RT._peak_db(rec[skip:, c].tolist()) for c in range(nin_dev)]}
        period, in_ch = int(req["period"]), int(req["in"])
        if in_ch > nin_dev:
            return {"error": f"the card has {nin_dev} inputs"}
        info = _buffer_info(sd, idx)
        if info:
            from .asio_probe import sizes
            ok = sizes(info, [period])
            if ok is not None and period not in ok:
                return {"error": f"the driver does not open {period} (it offers {info['min']}–{info['max']}, "
                                 f"preferred {info['preferred']}): set it in the driver's panel",
                        "driver_buffer": info["preferred"]}
        n = (RATE * SECONDS // period) * period
        burst = RT._burst()
        starts = list(range(CLICK_EVERY, n - CLICK_EVERY, CLICK_EVERY))
        play = np.zeros((n, out_ch), np.float32)
        for k in starts:
            play[k:k + len(burst), out_ch - 1] = burst
        rec, err, declared = _duplex(sd, idx, period, in_ch, out_ch, play, n)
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
        # un pilote mono-client tenu ailleurs : ASIOInit ou l'ouverture échoue (« Unanticipated host error »)
        if "host error" in msg.lower() or "device unavailable" in msg.lower():
            return {"busy": True, "error": f"the ASIO driver could not be opened ({msg})"}
        return {"error": msg}


if __name__ == "__main__":
    if sys.platform != "win32" or len(sys.argv) != 2:
        print(json.dumps({"fatal": "usage (Windows): python -m bridge.roundtrip_asio '<json request>'"}))
        sys.exit(2)
    try:
        res = _work(json.loads(sys.argv[1]))
    except Exception as e:                      # tout finit en une ligne JSON : le bridge lit la dernière ligne
        res = {"fatal": f"{type(e).__name__}: {e}"}
    print(json.dumps(res))
