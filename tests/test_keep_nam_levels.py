# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/keep-nam-levels.py : un preset réglé à l'oreille garde son volume quand la compile cesse de doubler le trim."""
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("keep_nam", os.path.join(ROOT, "tools", "keep-nam-levels.py"))
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


def test_base_branches_scenes_et_etats_gardent_l_ancien_niveau():
    doc = {"lanes": [{"chain": {"pre": [{"id": "ped", "type": "pedal-nam", "ref": "x"}],
                                "split": {"branches": [{"blocks": [{"id": "a", "type": "amp", "ref": "x", "params": {"output": 3}}]}]}},
                      "states": [{"id": "s", "params": {"a": {"output": 1}}}]}],
           "scenes": [{"id": "A", "params": {"a": {"output": -2}, "ped": {"output": 5}}}, {"id": "B", "params": {"a": {"input": 2}}}]}
    K.keep(doc, lambda b: -10.0)                                  # l'ancien trim : -8
    amp = doc["lanes"][0]["chain"]["split"]["branches"][0]["blocks"][0]
    assert amp["params"]["output"] == -5
    assert doc["lanes"][0]["states"][0]["params"]["a"]["output"] == -7
    assert doc["scenes"][0]["params"] == {"a": {"output": -10}, "ped": {"output": 5}}     # la pédale n'était pas doublée
    assert doc["scenes"][1]["params"] == {"a": {"input": 2}}


def test_borne_et_capture_sans_loudness():
    assert K.old_output(5, -45.0) == 20.0
    doc = {"chain": [{"id": "a", "type": "amp", "ref": "x"}]}
    assert K.keep(doc, lambda b: None) == [] and "params" not in doc["chain"][0]
