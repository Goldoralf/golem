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

WINDOWS (2026-11-29) : la même mesure en ASIO, par bridge/roundtrip_asio.py (PortAudio, dans un processus à part),
sur le pilote ASIO de golem (Settings ▸ Audio) ou `--card "<nom du pilote>"`. ASIO tourne toujours en double tampon :
les réglages s'écrivent 64x2, 128x2… (défaut 64/128/256/512). `golem stop` d'abord : REAPER ou le Golem Engine lancés,
la mesure refuse.

    set "PYTHONUTF8=1"& .venv\\Scripts\\python tools\\check-roundtrip.py --out 1 --in 2

macOS (2026-11-29, CODÉ À L'AVEUGLE) : la même chose en Core Audio, par bridge/roundtrip_coreaudio.py, sur le
périphérique d'entrée de golem (Settings ▸ Audio) ou `--card "<nom du périphérique>"` ; réglages 64x2, 128x2… comme ASIO.
`golem stop` d'abord. Le Terminal qui la lance doit avoir le droit au micro (Réglages ▸ Confidentialité ▸ Micro).

    .venv/bin/python tools/check-roundtrip.py --out 1 --in 2

DANGER : JOUE DES CLICS sur la sortie choisie. Jamais pendant qu'on joue ; refuse si la carte est tenue (moteur lancé).
"""
import argparse
import contextlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bridge import roundtrip as RT  # noqa: E402  (le cœur de la mesure, partagé avec l'écran guidé)

if sys.platform == "win32":
    from bridge import roundtrip_asio as RT  # noqa: E402,F811  (Windows : ASIO, même interface)
elif sys.platform == "darwin":
    from bridge import roundtrip_coreaudio as RT  # noqa: E402,F811  (macOS : Core Audio, même interface)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--card", help="id ALSA, ou le nom du pilote ASIO (Windows) / du périphérique Core Audio (macOS) "
                                   "(défaut : la carte active de golem)")
    ap.add_argument("--sizes", default=RT.DEFAULT_SIZES, help="réglages buffer×périodes, séparés par des virgules")
    ap.add_argument("--out", type=int, default=2, help="sortie bouclée (1…)")
    ap.add_argument("--in", dest="inp", type=int, default=2, help="entrée bouclée (1…)")
    ap.add_argument("--no-save", action="store_true", help="ne pas ranger dans config/cards/<carte>.json")
    a = ap.parse_args()
    card = a.card
    win = sys.platform in ("win32", "darwin")          # le pilote ASIO ou le périphérique Core Audio, pas « hw: »
    if not card and win:
        from bridge import desktop_audio
        st = desktop_audio.settings()
        card = st.get("driver") if sys.platform == "win32" else st.get("input_device")
        if card == desktop_audio.DEFAULT_DEVICE:
            card = None
    elif not card:
        from bridge import config as BC
        card = BC.alsa_card()
    if not card:
        sys.exit("aucune carte active : --card <id ALSA | pilote ASIO | périphérique Core Audio>")
    if not win:
        with contextlib.suppress(OSError):
            os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(70))
    dev = card if win else f"hw:{card}"
    n_in = n_out = None
    if win:
        try:
            ch = RT.channels(dev)
        except RT.Busy as e:
            sys.exit(f"✗ {dev} est tenu ({e}) : `golem stop`, mesurer, puis `golem desktop`")
        n_in, n_out = ch.get("inputs"), ch.get("outputs")
    print(f"→ {dev} · sortie {a.out} → entrée {a.inp} · {RT.RATE} Hz")
    frames = {}
    for period, nper in RT.parse_sizes(a.sizes):
        try:
            r = RT.measure(dev, period, nper, a.out, a.inp)
        except RT.Busy:
            sys.exit(f"✗ {dev} est tenue (le moteur ?) : `golem stop`, mesurer, puis `golem desktop`")
        except (RuntimeError, ValueError) as e:
            print(f"  {period}×{nper} : refusé par la carte ({e})")
            continue
        w = RT.row(period, nper, r)
        if "error" in w:
            print(f"  {period}×{nper} : ✗ {w['error']}")
            continue
        flag = "" if w["clean"] else f"  ⚠ dispersion {r['spread']} trames"
        said = f" · le pilote déclare {w['declared_ms']:.2f} ms" if w.get("declared_ms") else ""
        print(f"  {period}×{nper} : {w['ms']:5.2f} ms aller-retour ({w['frames']} trames) · tampon {w['buffer_ms']:.2f} ms"
              f" + carte {w['card_ms']:.2f} ms · {w['clicks']} clics{said}{flag}")
        if w["clean"]:
            frames[w["size"]] = w["frames"]
    if frames and not a.no_save:
        p = RT.save(card, frames, inputs=n_in, outputs=n_out) if win else RT.save(card, frames)
        print(f"✓ rangé dans {os.path.relpath(p, ROOT)} ({len(frames)} réglages)" if p
              else "· carte sans fiche dans config/cards : résultat non rangé")


if __name__ == "__main__":
    main()
