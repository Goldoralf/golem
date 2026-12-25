# SPDX-License-Identifier: GPL-3.0-or-later
"""L'écran guidé « Measure latency » (Settings ▸ Gear ▸ Soundcard) : la latence aller-retour mesurée au câble.

Une SÉANCE, une seule à la fois, sur la carte active — Linux (ALSA, bridge/roundtrip.py), Windows (le pilote ASIO de
golem, bridge/roundtrip_asio.py : même interface, buffers « 128x2 », la mesure dans un processus à part) ou macOS (le
périphérique Core Audio de golem, bridge/roundtrip_coreaudio.py : la même chose qu'ASIO, CODÉ À L'AVEUGLE 2026-11-29) :
  start   -> le moteur est ARRÊTÉ (intention posée : ni la relance après plantage, ni la récupération audio ne le
             relancent pendant la séance) ; la carte est libre.
  level   -> un son de test sur la sortie choisie, la crête reçue par chaque entrée : trouver l'entrée bouclée, régler
             son gain. Autant de fois que voulu.
  measure -> chaque réglage buffer × périodes, en fil séparé ; les réglages propres sont rangés dans
             config/cards/<carte>.json (monitors.latency_from_hw les affiche).
  finish  -> le moteur est RELANCÉ. Toujours : sur « Done », sur « Cancel », sur une erreur, et seul après
             IDLE_S sans un geste (une séance oubliée ne laisse jamais le rack muet).

Refusée pendant une prise. Le cœur de la mesure : bridge/roundtrip.py. Pourquoi : docs/low-latency-linux.md §4.
"""
import contextlib
import sys
import threading
import time

from .golog import get

log = get("audio")

IDLE_S = 300.0                 # une séance sans geste depuis 5 min se referme seule : le moteur repart
_LOCK = threading.Lock()
_S = {"phase": "idle"}         # idle | stopping | ready | level | measuring | done | restarting | error
_SEQ = [0]                     # le numéro de séance : chaque surveillant ne garde QUE la sienne


def active():
    """Vrai pendant une séance : le moteur est arrêté EXPRÈS (monitors n'y touche pas)."""
    return _S.get("phase") not in ("idle", None)


def status():
    out = {k: v for k, v in _S.items() if not k.startswith("_")}
    out["available"], out["why_not"] = _available()
    if active():
        out["idle_left_s"] = max(0, round(IDLE_S - (time.time() - _S.get("_touched", time.time()))))
    return out


def _rt():
    """Le cœur de la mesure de cette plateforme : ALSA (Linux), ASIO (Windows) ou Core Audio (macOS). Même interface."""
    if sys.platform == "win32":
        from . import roundtrip_asio
        return roundtrip_asio
    if sys.platform == "darwin":
        from . import roundtrip_coreaudio
        return roundtrip_coreaudio
    from . import roundtrip
    return roundtrip


def _dev(card):
    """Ce que le cœur ouvre : « hw:<id ALSA> » sous Linux, le nom du pilote ASIO (Windows) ou du périphérique Core
    Audio (macOS) ailleurs."""
    return card if sys.platform in ("win32", "darwin") else f"hw:{card}"


def _asio_driver():
    from . import desktop_audio
    return desktop_audio.settings().get("driver") or None


def _coreaudio_card():
    """macOS : (périphérique, None) — celui que golem a choisi pour l'entrée ET la sortie —, ou (None, pourquoi)."""
    from . import desktop_audio
    st = desktop_audio.settings()
    dev_in, dev_out = st.get("input_device") or "", st.get("output_device") or ""
    if not dev_in or dev_in == desktop_audio.DEFAULT_DEVICE:
        return None, "Choose the sound card itself in Configure CoreAudio… first (not the system default devices)."
    if dev_in != dev_out:
        return None, (f"The cable loops one card: choose {dev_in} for the output too in Configure CoreAudio… "
                      "(golem now plays on another output).")
    return dev_in, None


def _desktop_card():
    """La carte que la séance mesure sous Windows / macOS (le nom que le cœur ouvre), ou None."""
    return _asio_driver() if sys.platform == "win32" else _coreaudio_card()[0]


def _available():
    if sys.platform == "win32":
        if not _asio_driver():
            return False, "No ASIO driver is chosen: Settings ▸ Audio first."
        return True, None
    if sys.platform == "darwin":
        card, why = _coreaudio_card()
        return (True, None) if card else (False, why)
    if sys.platform != "linux":
        return False, "Measuring on this computer is not available yet."
    from . import config as C
    if not C.alsa_card():
        return False, "No sound card is active."
    return True, None


def _recording():
    from .state import state
    return bool((getattr(state, "perf", None) or {}).get("recording"))


def _touch():
    _S["_touched"] = time.time()


def _set(**kv):
    _S.update(kv)
    _touch()


def _engine():
    from . import engine
    return engine.get()


def start():
    """Ouvre la séance : arrête le moteur. Rend status(), ou lève ValueError (le message va à l'écran)."""
    ok, why = _available()
    if not ok:
        raise ValueError(why)
    if _recording():
        raise ValueError("A take is recording: stop it first.")
    with _LOCK:
        if active():
            raise ValueError("A measurement is already open.")
        from . import config as C
        from . import cards
        desktop = sys.platform in ("win32", "darwin")
        card = _desktop_card() if desktop else C.alsa_card()
        rec = cards.known(card) or {}
        if sys.platform == "win32" and not rec.get("inputs"):
            # le pilote ne se sonde pas tant que le moteur le tient : les canaux que REAPER a ouverts, en attendant
            # la sonde faite moteur arrêté (_stop_engine)
            from . import desktop_audio
            st = desktop_audio.settings()
            rec = {**rec, "inputs": st.get("input_last", 1) + 1, "outputs": st.get("output_last", 1) + 1}
        if sys.platform == "darwin" and not rec.get("inputs"):
            # les canaux que REAPER a ouverts (sa télémétrie), en attendant ceux du périphérique (_desktop_free)
            from . import desktop_audio
            actual = desktop_audio._public_actual() or {}
            with contextlib.suppress(KeyError, TypeError, ValueError):
                rec = {**rec, "inputs": int(actual["INPUT_COUNT"]), "outputs": int(actual["OUTPUT_COUNT"])}
        _S.clear()
        _SEQ[0] += 1
        _S.update(_id=_SEQ[0], phase="stopping", card=card, card_name=rec.get("name") or card,
                  inputs=rec.get("inputs"), outputs=rec.get("outputs"), levels=None, results=[], progress=None,
                  error=None, saved=False,
                  backend={"win32": "asio", "darwin": "coreaudio"}.get(sys.platform, "alsa"))
        _touch()
    threading.Thread(target=_stop_engine, name="latency-stop", daemon=True).start()
    threading.Thread(target=_watchdog, args=(_S["_id"],), name="latency-watchdog", daemon=True).start()
    return status()


def _stop_engine():
    try:
        with contextlib.suppress(Exception):
            from . import diag
            diag.intent("reaper", "latency-check")            # un arrêt VOULU : pas de relance « après plantage »
        eng = _engine()
        if not eng.stop():
            raise RuntimeError("the audio engine did not stop")
        time.sleep(0.5)                                       # la carte se libère
        if sys.platform in ("win32", "darwin"):
            _desktop_free()
        log.info(f"latence : moteur arrêté, carte {_S.get('card')} libre pour la mesure")
        _set(phase="ready")
    except Exception as e:
        log.error(f"latence : arrêt du moteur impossible ({e})")
        _set(phase="error", error=f"Could not stop the audio engine: {e}")
        finish()


def _desktop_free():
    """Windows / macOS : attendre que REAPER (et sous Windows le Golem Engine) ait lâché la carte (8 s au plus), puis
    lui demander ses vrais canaux (le pilote ou le périphérique, pas la plage que REAPER a ouverte)."""
    RA = _rt()
    end = time.time() + 8
    while RA.held() and time.time() < end:
        time.sleep(0.3)
    with contextlib.suppress(Exception):
        ch = RA.channels(_S["card"])
        if ch.get("inputs") and ch.get("outputs"):
            cap = getattr(RA, "MAX_CH", None) or max(ch["inputs"], ch["outputs"])   # la mesure ouvre au plus MAX_CH voies
            _S.update(inputs=min(cap, ch["inputs"]), outputs=min(cap, ch["outputs"]))


def level(out_ch):
    """Un son de test sur `out_ch` ; la crête de chaque entrée. Rend status() quand c'est fini (~3 s)."""
    RT = _rt()
    if _S.get("phase") not in ("ready", "done"):
        raise ValueError("The measurement is not ready.")
    _set(phase="level", out=int(out_ch))
    try:
        r = RT.levels(_dev(_S["card"]), int(out_ch))
    except RT.Busy:
        r = {"error": "The sound card is still in use by another program."}
    except (RuntimeError, ValueError) as e:
        r = {"error": str(e)}
    _set(phase="ready", levels=r.get("inputs"), error=r.get("error"))
    return status()


def measure(out_ch, in_ch, sizes=None):
    """Lance la mesure en fil séparé ; l'écran suit `progress` et `results`."""
    RT = _rt()
    if _S.get("phase") not in ("ready", "done"):
        raise ValueError("The measurement is not ready.")
    plan = RT.parse_sizes(sizes)
    _set(phase="measuring", out=int(out_ch), inp=int(in_ch), results=[], progress=[0, len(plan)], error=None,
         saved=False)
    threading.Thread(target=_run, args=(int(out_ch), int(in_ch), plan), name="latency-measure", daemon=True).start()
    return status()


def _run(out_ch, in_ch, plan):
    RT = _rt()
    frames = {}
    try:
        for i, (period, nper) in enumerate(plan):
            if _S.get("phase") != "measuring":
                return                                        # « Cancel » : finish() relance le moteur
            try:
                r = RT.measure(_dev(_S["card"]), period, nper, out_ch, in_ch)
            except RT.Busy:
                raise                                         # la carte tenue : toute la séance s'arrête
            except (RuntimeError, ValueError) as e:
                r = {"error": f"refused by the card ({e})"}
            if _S.get("phase") != "measuring":
                return
            w = RT.row(period, nper, r)
            if w.get("clean"):
                frames[w["size"]] = w["frames"]
            _S["results"] = _S["results"] + [w]
            _set(progress=[i + 1, len(plan)])
        if _S.get("phase") != "measuring":
            return
        if sys.platform in ("win32", "darwin"):
            saved = bool(frames) and RT.save(_S["card"], frames, inputs=_S.get("inputs"),
                                             outputs=_S.get("outputs")) is not None
        else:
            saved = bool(frames) and RT.save(_S["card"], frames) is not None
        log.info(f"latence : {len(frames)}/{len(plan)} réglages mesurés propres sur {_S['card']}"
                 + (" — rangés" if saved else ""))
        _set(phase="done", saved=saved,
             error=None if frames else "No setting came back: check the cable, the input and its gain.")
    except RT.Busy:
        _set(phase="error", error="The sound card is still in use by another program.")
        finish()
    except Exception as e:
        log.error(f"latence : mesure interrompue ({e})")
        _set(phase="error", error=f"The measurement stopped: {e}")
        finish()


def finish():
    """Ferme la séance et RELANCE le moteur. Sans effet hors séance."""
    with _LOCK:
        if not active() or _S.get("phase") == "restarting":
            return status()
        _S["phase"] = "restarting"                            # une mesure en cours s'arrête après son réglage
    threading.Thread(target=_restart_engine, name="latency-restart", daemon=True).start()
    return status()


def _restart_engine():
    deadline = time.time() + 15
    while any(t.name == "latency-measure" and t.is_alive() for t in threading.enumerate()) and time.time() < deadline:
        time.sleep(0.2)                                       # la carte d'abord rendue par la mesure
    try:
        from . import boot_progress
        with contextlib.suppress(Exception):
            boot_progress.reset("restart")
        _engine().restart("latency-check")
        log.info("latence : séance fermée, moteur relancé")
    except Exception as e:
        log.error(f"latence : relance du moteur impossible ({e}) — Settings ▸ System ▸ Restart")
    with _LOCK:
        keep = {k: _S.get(k) for k in ("results", "saved", "card", "card_name", "error")}
        _S.clear()
        _S.update(phase="idle", last=keep)


def _watchdog(sid):
    """Referme SA séance oubliée. Le surveillant d'une séance close s'arrête, même si une autre s'ouvre entre deux
    réveils (2026-11-28 : celui de la séance d'avant, encore en vie, a lu l'état vidé par la relance et dit « séance
    oubliée » à tort)."""
    while True:
        time.sleep(5)
        with _LOCK:
            mine = _S.get("_id") == sid and active()
            phase, touched = _S.get("phase"), _S.get("_touched", time.time())
        if not mine:
            return
        if phase in ("measuring", "level", "restarting", "stopping"):
            continue
        if time.time() - touched > IDLE_S:
            log.warning("latence : séance oubliée — fermée, moteur relancé")
            finish()
            return
