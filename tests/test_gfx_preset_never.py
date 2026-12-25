# SPDX-License-Identifier: GPL-3.0-or-later
"""Ce qu'un preset d'usine ne touche jamais (golem-fx 0.8.5, READMEs « As coded » ; tools/sync-golem-fx-presets.py NEVER)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS = ROOT / "library" / "block-presets"


def _params(t):
    out = {}
    for f in sorted((PRESETS / t).glob("*.json")):
        out[f.name] = json.loads(f.read_text(encoding="utf-8")).get("params") or {}
    return out


def test_un_preset_d_anti_larsen_n_efface_jamais_la_banque_apprise():
    ps = _params("feedback-suppressor")
    assert ps
    for name, p in ps.items():
        bad = [k for k in p if k.startswith("fix") or k in ("learn", "clear")]
        assert not bad, f"{name}: {bad}"


def test_un_preset_de_leveler_ne_fixe_ni_la_cible_ni_la_sortie():
    ps = _params("leveler")
    assert ps
    for name, p in ps.items():
        assert not ({"target", "output"} & set(p)), name


def test_l_apprentissage_n_est_pas_un_reglage_stocke_du_catalogue():
    cat = json.loads((ROOT / "library" / "catalog" / "effects.json").read_text(encoding="utf-8"))
    sup = next(e for e in cat["effects"] if e["type"] == "feedback-suppressor")
    assert "learn" not in {p["id"] for p in sup["params"]}


def test_une_seule_source_dit_ce_qu_un_preset_ne_touche_pas():
    from bridge import golem_fx
    sup = golem_fx.never_in_preset("feedback-suppressor")
    assert {"fix1_hz", "fix6_w", "learn", "clear"} <= sup and "sens" not in sup
    assert golem_fx.never_in_preset("leveler") >= {"target", "output"}
    assert golem_fx.never_in_preset("delay", ["mix", "time"]) == set()


def test_une_scene_ne_porte_jamais_la_banque_apprise():
    from bridge import scene_bake
    b = {"id": "afb", "type": "feedback-suppressor", "params": {"fix1_hz": 812, "fix1_cut": 9, "sens": 50}}
    out = scene_bake._bake_block(b, {}, {"afb": {"fix1_hz": 0, "sens": 70}})
    assert out["params"]["fix1_hz"] == 812 and out["params"]["sens"] == 70


def test_le_designer_garde_les_reglages_appris_au_chargement_d_un_preset():
    src = (ROOT / "app" / "page-designer.js").read_text(encoding="utf-8")
    assert "preset_keeps" in src and "...ps, ...keeps" in src
