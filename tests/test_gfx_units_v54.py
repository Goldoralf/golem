# SPDX-License-Identifier: GPL-3.0-or-later
"""Catalogue v54 : bitcrusher, surge-freqshift et stretch joués par gfx-crusher, gfx-freqshift et gfx-stretch
(docs/golem-fx-migration.md §4). Les réglages sur une échelle 0-1 de tiers (MDA Degrade, Surge XT, PaulXStretch) ont
changé d'unité, donc d'id (`was`) ; bridge/option_renames.py convertit FIDÈLEMENT un document ancien au chargement, avec
les formules de golem-fx (gfx-crusher/README « Conversion from MDA », gfx-freqshift et gfx-stretch/README §3.4)."""
import copy
import json
import os

import pytest

from bridge import golem_fx
from bridge import option_renames as R

ROOT = os.path.join(os.path.dirname(__file__), "..")
TYPES = {"bitcrusher": ("GoleMFxCrusher01", {"quant": "bits", "rate": "rate_hz", "nonlin": "nonlin_pct"}),
         "surge-freqshift": ("GoleMFxFreqSh001", {"shift": "shift_hz", "shift_r": "shift_r_pct", "time": "time_ms",
                                                  "fbk": "fbk_pct", "mix": "mix_pct"}),
         "stretch": ("GoleMFxStretch01", {"spread": "spread_ct", "fft": "fft_ms"})}


def _json(*path):
    return json.load(open(os.path.join(ROOT, *path), encoding="utf-8"))


def _entry(t):
    c = _json("library", "catalog", "effects.json")
    return c, next(e for e in c["effects"] if e["type"] == t)


@pytest.mark.parametrize("t", sorted(TYPES))
def test_l_entree_est_celle_d_un_bloc_golem_fx(t):
    c, e = _entry(t)
    assert c["catalog_version"] >= 54 and "was" in c["_gfx_units_v54_comment"]
    assert e["plugin"].startswith("VST3: GoleM FX ") and e["quarantine"].startswith("golem-fx only")
    spec = _json("library", "catalog", "effects-golem-engine.json")["effects"][t]
    assert spec["golem_fx"] is True and bytes.fromhex(spec["vst3"]).decode() == TYPES[t][0]
    for osname in ("windows", "macos"):
        assert "unsupported" in _json("library", "catalog", f"effects-{osname}.json")["effects"][t]


@pytest.mark.parametrize("t", sorted(TYPES))
def test_chaque_reglage_du_catalogue_est_un_reglage_du_plugin_aux_memes_bornes(t):
    _, e = _entry(t)
    desc, _ = golem_fx.descriptor_for(t)
    by_name = {p["name"]: p for p in desc["params"].values()}
    for p in e["params"]:
        d = by_name[p["name"]]
        assert "map" not in p, p["id"]                                    # linéaire dans l'unité de la pédale
        if p.get("type") == "bool":
            assert d["kind"] == "bool" and p["default"] == bool(d["default"])
        elif p.get("type") == "enum":
            assert p["options"] == d["options"], p["id"]
        else:
            assert (p["min"], p["max"], p["default"]) == (d["min"], d["max"], d["default"]), p["id"]
    if t == "stretch":                                                    # épinglé pour ce bloc (gfx-stretch §3.4)
        assert next(p for p in e["params"] if p["id"] == "mode")["default"] == "Capture"


@pytest.mark.parametrize("t", sorted(TYPES))
def test_un_ancien_id_n_est_jamais_un_nouveau(t):
    _, e = _entry(t)
    was = {p["was"]: p["id"] for p in e["params"] if p.get("was")}
    assert was == TYPES[t][1]
    params, sheet = golem_fx.merged(t, e["params"])
    ids = {d["id"] for d in params}
    assert sheet and not (set(was) & ids) and set(was.values()) <= ids


def test_les_formules_sont_celles_de_golem_fx():
    # gfx-stretch §3.4 : les deux tables, au cent et au dixième de ms près
    assert [R.stretch_fft(x) for x in (0, 30, 50, 70, 100)] == [5.3, 42.7, 170.7, 682.7, 5461.3]
    assert [R.stretch_spread(x) for x in (0, 50, 70, 85, 100)] == [0, 4.5, 26.0, 131.8, 904.8]   # README : 0, 5, 26, 132, 907
    # gfx-freqshift §3.4 : les trois presets à la main, convertis comme golem-fx les a écrits
    d = {"type": "surge-freqshift", "id": "f", "params": {"shift": 0.52, "shift_r": 0.52, "time": 0.4, "fbk": 0.65, "mix": 0.45}}
    R.apply(d)
    assert d["params"] == {"shift_hz": 4.0, "shift_r_pct": 4.0, "time_ms": 143.59, "fbk_pct": 27.46, "mix_pct": 45.0}
    # gfx-crusher « Conversion from MDA », colonne fidèle : 8-bit (0,65 ; 0,45 ; 0,1) et Broken speaker (0,4 ; 0,3 ; 0,6)
    for (q, r, n), want in (((0.65, 0.45, 0.1), (11, 24000, "Raw", 80, 100)), ((0.4, 0.3, 0.6), (8, 1333.33, "Raw", 20, 0)),
                            ((0.5, 0.5, 0.0), (10, 48000, None, 100, 100)), ((0.5, 0.75, 0.5), (10, 533.33, "Average", 0, 0))):
        d = {"type": "bitcrusher", "id": "c", "params": {"quant": q, "rate": r, "nonlin": n}}
        R.apply(d)
        pm = d["params"]
        assert (pm["bits"], pm["rate_hz"], pm.get("model"), pm["nonlin_pct"], pm["asym"]) == pytest.approx(want), (q, r, n)
        assert pm["quantizer"] == "Truncate" and pm["high_cut"] == 9300 and pm["tails"] == "Raw"


def test_un_document_ancien_est_converti_une_fois_avec_ses_scenes():
    doc = {"lanes": [{"id": "g", "chain": {"pre": [
        {"id": "cr", "type": "bitcrusher", "params": {"quant": 0.5, "rate": 0.4, "nonlin": 0.1}},
        {"id": "fs", "type": "surge-freqshift", "params": {"shift": 0.5, "time": 0.3}},
        {"id": "st", "type": "stretch", "params": {"spread": 70, "fft": 70, "maxlen": 120, "amount": 8}}]},
        "states": [{"id": "s1", "params": {"cr": {"rate": 0.75}, "fs": {"mix": 1.0}, "st": {"fft": 50}}}]}]}
    R.apply(doc)
    chain = doc["lanes"][0]["chain"]["pre"]
    assert chain[0]["params"]["rate_hz"] == 8000 and chain[0]["params"]["model"] == "Raw"
    assert chain[1]["params"] == {"shift_hz": 0.0, "time_ms": pytest.approx(58.3, abs=0.02)}
    assert chain[2]["params"] == {"spread_ct": 26.0, "fft_ms": 682.7, "maxlen": 60, "amount": 8}
    ov = doc["lanes"][0]["states"][0]["params"]
    # une surcharge de scène ne dit que ce qu'elle change : pas de réglage de bloc (filtre, quantificateur) ; le modèle
    # suit le côté de 0,5 que la scène choisit
    assert ov == {"cr": {"rate_hz": 533.33, "model": "Average"}, "fs": {"mix_pct": 100.0},
                  "st": {"fft_ms": 170.7}}
    again = copy.deepcopy(doc)
    assert R.apply(again) == 0 and again == doc                          # pur et idempotent


def test_les_presets_de_bloc_et_l_usine_ne_portent_plus_d_ancien_id():
    old = {t: set(TYPES[t][1]) for t in TYPES}
    for t in TYPES:
        d = os.path.join(ROOT, "library", "block-presets", t)
        for f in sorted(os.listdir(d)):
            pm = _json("library", "block-presets", t, f)["params"]
            assert not (old[t] & set(pm)), (t, f)
    for sub in ("patches", "presets"):
        d = os.path.join(ROOT, "library", "factory", sub)
        for f in sorted(os.listdir(d)):
            doc = _json("library", "factory", sub, f)
            assert R._units(copy.deepcopy(doc)) == 0, f                  # déjà dans les nouvelles unités
