# SPDX-License-Identifier: GPL-3.0-or-later
"""golem-fx 0.8.5, ce que le rack ajoute : la pédale sur la bouche de la talkbox, une course log en Hz, l'arpégiateur
qui suit la tonalité du morceau (READMEs « As coded » de gfx-talkbox, gfx-seqfilter, gfx-arp)."""
import math
from pathlib import Path

from bridge import app as A
from bridge import compile_rig as CR

ROOT = Path(__file__).resolve().parent.parent


def test_une_plage_en_hz_se_parcourt_en_octaves():
    hz = {"unit": "Hz"}
    assert A._exp_value(20, 18000, 0, hz) == 20
    assert math.isclose(A._exp_value(20, 18000, 127, hz), 18000)
    # mi-course = la moyenne géométrique (600 Hz), pas 9 kHz
    assert math.isclose(A._exp_value(20, 18000, 63.5, hz), math.sqrt(20 * 18000))


def test_le_reste_reste_lineaire():
    assert A._exp_value(0, 100, 63.5, {"unit": "%"}) == 50
    assert A._exp_value(-60, 0, 127, {"unit": "dB"}) == 0
    # une plage en Hz qui touche 0 n'a pas d'octaves : linéaire
    assert A._exp_value(0, 1000, 63.5, {"unit": "Hz"}) == 500


def test_la_coupure_de_seq_filter_est_lue_comme_des_hz():
    assert A._exp_pdef("seq-filter", "cutoff").get("unit") == "Hz"


def test_une_talkbox_prend_la_pedale_libre_sur_talk():
    p = {"lanes": [{"id": "g", "chain": {"pre": [{"id": "tb1", "type": "talkbox", "params": {}}]}}]}
    blocks = list(A._iter_ui_blocks(p))
    assert blocks, "le patron de document de test ne donne aucun bloc"
    assert A._exp_blk_assign(p) == {"block": "tb1", "param": "talk", "min": 0, "max": 100}
    # une assignation explicite gagne
    p["exp2"] = {"block": "tb1", "param": "q", "min": 25, "max": 400}
    assert A._exp_blk_assign(p)["param"] == "q"


def test_le_designer_pose_la_pedale_a_l_ajout_d_une_talkbox():
    src = (ROOT / "app" / "page-designer.js").read_text(encoding="utf-8")
    assert "type === 'talkbox' && !n.exp2" in src


def test_l_arpegiateur_en_scale_suit_la_tonalite_du_morceau():
    blocks = [{"type": "arpeggiator", "params": {"harmony": "Scale", "scale": "Dorian"}},
              {"type": "arpeggiator", "params": {"harmony": "Off"}}]
    CR._expand_pitch_harmony(blocks, (9, True))                     # la mineur
    assert blocks[0]["params"]["key"] == CR._GFX_KEYS[9]
    assert blocks[0]["params"]["scale"] == "Dorian"                # une gamme mineure gardée
    assert "key" not in blocks[1]["params"]                         # harmonie Off : intervalles fixes
