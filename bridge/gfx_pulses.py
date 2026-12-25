# SPDX-License-Identifier: GPL-3.0-or-later
"""Les IMPULSIONS que demandent certains plugins golem-fx après un rappel (2026-12-25, golem-fx 0.8.5).

L'anti-larsen (feedback-suppressor, gfx-suppressor, README « As coded » §3) : `clear` est pulsé (1 puis 0) à l'insertion
et au chargement d'un patch. Sans lui, des crans « collants » restés dans l'état du plugin (une session REAPER
sauvegardée, un plugin réutilisé d'un patch à l'autre) continueraient d'entailler le son d'une autre salle. La banque
Fixed (fixN_*), elle, n'est jamais touchée : c'est la salle que le musicien a apprise.

QUAND : après la passe de vérification du rig (presets/.rig-check.json, ~2 s après le rappel — jamais pendant le SETTLE
où toucher un FX est interdit), et SEULEMENT si le patch a changé ou si un anti-larsen est apparu (ajouté au Designer).
Un changement de scène ne vide rien : en plein morceau, ce serait jeter ce que le bloc vient d'apprendre.

COMMENT : le chemin rapide de la pédale EXP (livemap + set_fx_param), le même sous REAPER et sous le Golem Engine :
aucun code moteur de plus. Sous REAPER, golem_rig inscrit les booléens des blocs golem-fx au livemap depuis ce jour-là.
"""
import json
import logging
import os
import time

from . import config as C

log = logging.getLogger("golem.gfx_pulses")

LIVEMAP = os.path.join(C.PRESETS_DIR, ".livemap.json")
# type de bloc -> le paramètre booléen à pulser
PULSE = {"feedback-suppressor": "clear"}
PULSE_S = 0.15                    # le temps que le plugin voie le 1 (un bloc audio au moins) avant le 0

_last = {"key": None}


def _read_livemap(path=LIVEMAP):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def targets(lm):
    """[(id du bloc, piste, fx, index du paramètre)] des blocs à pulser dans ce livemap."""
    out = []
    for bid, b in sorted(((lm or {}).get("blocks") or {}).items()):
        param = PULSE.get((b or {}).get("type"))
        pm = ((b or {}).get("params") or {}).get(param) if param else None
        if pm and "p" in pm and "track" in b and "fx" in b:
            out.append((bid, b["track"], b["fx"], pm["p"]))
    return out


def after_rig_check(set_param, lm=None, sleep=time.sleep):
    """Appelé quand une passe de vérification du rig arrive. Pulse les blocs concernés si le patch ou l'ensemble de ces
    blocs a changé depuis la dernière fois. Rend le nombre de blocs pulsés. Jamais d'exception."""
    if lm is None and os.environ.get("GOLEM_GFX_PULSES", "1") == "0":      # la suite de tests : jamais vers un vrai moteur
        return 0
    try:
        lm = _read_livemap() if lm is None else lm
        tg = targets(lm)
        key = (lm.get("preset"), tuple(t[0] for t in tg))
        if key == _last["key"]:
            return 0
        _last["key"] = key
        if not tg:
            return 0
        for _bid, tr, fx, p in tg:
            set_param(tr, fx, p, 1.0)
        sleep(PULSE_S)
        for _bid, tr, fx, p in tg:
            set_param(tr, fx, p, 0.0)
        log.info(f"golem-fx : clear pulsé sur {len(tg)} anti-larsen ({', '.join(t[0] for t in tg)})")
        return len(tg)
    except Exception as e:
        log.warning(f"golem-fx : impulsion non envoyée ({e})")
        return 0
