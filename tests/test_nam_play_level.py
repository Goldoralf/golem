# SPDX-License-Identifier: GPL-3.0-or-later
"""Le niveau JOUÉ des têtes NAM (docs/nam-play-level.md) : le trim de la compile, le cache de la mesure, et la garde des
documents réglés à l'oreille (tools/keep-nam-levels.py --played). Sans plugin ni rendu : la mesure est simulée."""
import copy
import importlib.util
import os

from bridge import compile_rig as R
from bridge import nam_play_level as N

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("keep_nam_played", os.path.join(ROOT, "tools", "keep-nam-levels.py"))
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)

PLAYED = {"twin": -41.2, "jcm": -17.5, "jc": -34.2}


def _fake(monkeypatch, enabled=True):
    monkeypatch.setenv("GOLEM_NAM_PLAY_LEVEL", "1" if enabled else "0")
    monkeypatch.setattr(R, "_resolve", lambda ref, comps, model=None: f"/caps/{ref}.nam")
    monkeypatch.setattr(N, "played_lufs", lambda path, role: PLAYED.get(os.path.basename(path)[:-4])
                        if role in N.REFS and N.enabled() else None)


def _chain():
    return [{"id": "g", "type": "gate"},
            {"id": "a", "type": "amp-nam", "ref": "twin", "params": {"output": 0}},
            {"id": "c", "type": "cab", "ref": "ir"},
            {"id": "h", "type": "amp", "ref": "jcm", "params": {"output": 1}}]


def test_clean_head_comes_up_and_spills_into_its_cab(monkeypatch):
    _fake(monkeypatch)
    b = _chain()
    R._play_level_trims(b, {}, "guitar")
    assert b[1]["params"]["output"] == 20.0 and b[1]["params"]["_played"] == -41.2
    assert b[2]["params"]["level"] == 3.2                      # 23,2 dB : 20 au potard, le reste au baffle
    assert b[3]["params"]["output"] == 0.5                     # une tête saturée bouge à peine


def test_cab_spill_stops_at_the_convolver_bound(monkeypatch):
    _fake(monkeypatch)
    b = _chain()
    b[1]["params"]["output"] = 5
    R._play_level_trims(b, {}, "guitar")
    assert b[1]["params"]["output"] == 20.0 and b[2]["params"]["level"] == 6.0


def test_no_correction_off_guitar_or_when_disabled(monkeypatch):
    _fake(monkeypatch)
    b = _chain()
    R._play_level_trims(b, {}, "bass")
    assert b == _chain()
    _fake(monkeypatch, enabled=False)
    R._play_level_trims(b, {}, "guitar")
    assert b == _chain()


def test_played_level_is_measured_once(monkeypatch, tmp_path):
    monkeypatch.setenv("GOLEM_NAM_PLAY_LEVEL", "1")
    monkeypatch.setattr(N, "CACHE", str(tmp_path / "cache.json"))
    monkeypatch.setattr(N, "_mem", None)
    cap = tmp_path / "x.nam"
    cap.write_text("{}")
    calls = []
    monkeypatch.setattr(N, "measure", lambda path, role: calls.append(path) or -30.04)
    assert N.played_lufs(str(cap), "guitar") == -30.0
    assert N.played_lufs(str(cap), "guitar") == -30.0
    assert len(calls) == 1 and (tmp_path / "cache.json").is_file()
    assert N.played_lufs(str(cap), "keys") is None


def test_keep_played_gives_back_the_old_level(monkeypatch):
    _fake(monkeypatch)
    doc = {"lanes": [{"id": "guitar-1", "role": "guitar", "chain": {"pre": [
        {"id": "a", "type": "amp-nam", "ref": "twin", "params": {"output": 16}}]}},
        {"id": "bass-1", "role": "bass", "chain": {"pre": [{"id": "b", "type": "amp", "ref": "twin"}]}}],
        "scenes": [{"id": "A", "params": {"a": {"output": 14}}}]}
    before = copy.deepcopy(doc)

    def trim_of(b, role):
        p = N.played_lufs(f"/caps/{b['ref']}.nam", role)
        return None if p is None else round(R.LOUD_TARGET - p, 1)
    ch = K.keep_played(doc, trim_of)
    head = doc["lanes"][0]["chain"]["pre"][0]
    assert head["params"]["output"] == -7.2 and doc["scenes"][0]["params"]["a"]["output"] == -9.2
    assert doc["lanes"][1] == before["lanes"][1]               # la basse n'est pas corrigée : rien à garder
    assert len(ch) == 2
    # la compile rajoute le trim : le document sonne comme avant
    blocks = [copy.deepcopy(head)]
    R._play_level_trims(blocks, {}, "guitar")
    assert blocks[0]["params"]["output"] == 16.0
