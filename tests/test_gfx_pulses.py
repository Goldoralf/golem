# SPDX-License-Identifier: GPL-3.0-or-later
"""L'impulsion `clear` de l'anti-larsen après un rappel (bridge/gfx_pulses.py)."""
import pytest

from bridge import gfx_pulses as GP


def _lm(preset="p1", blocks=None):
    return {"preset": preset, "blocks": blocks if blocks is not None else {
        "afb": {"track": 3, "fx": 1, "type": "feedback-suppressor", "params": {"clear": {"p": 41, "pmin": 0, "pmax": 1}}},
        "dly": {"track": 3, "fx": 2, "type": "delay", "params": {"mix": {"p": 2, "pmin": 0, "pmax": 1}}}}}


@pytest.fixture(autouse=True)
def _reset():
    GP._last["key"] = None


def test_un_patch_charge_pulse_clear_un_puis_zero():
    w = []
    assert GP.after_rig_check(lambda *a: w.append(a), _lm(), sleep=lambda s: w.append("pause")) == 1
    assert w == [(3, 1, 41, 1.0), "pause", (3, 1, 41, 0.0)]


def test_une_scene_du_meme_patch_ne_vide_rien():
    w = []
    GP.after_rig_check(lambda *a: w.append(a), _lm(), sleep=lambda s: None)
    w.clear()
    assert GP.after_rig_check(lambda *a: w.append(a), _lm(), sleep=lambda s: None) == 0
    assert w == []


def test_un_autre_patch_ou_un_anti_larsen_ajoute_pulse_de_nouveau():
    w = []
    GP.after_rig_check(lambda *a: w.append(a), _lm(blocks={}), sleep=lambda s: None)
    assert w == []                                                   # rien à pulser
    assert GP.after_rig_check(lambda *a: w.append(a), _lm(), sleep=lambda s: None) == 1   # ajouté au Designer
    assert GP.after_rig_check(lambda *a: w.append(a), _lm("p2"), sleep=lambda s: None) == 1


def test_sans_le_parametre_au_livemap_rien_n_est_ecrit():
    w = []
    lm = _lm(blocks={"afb": {"track": 3, "fx": 1, "type": "feedback-suppressor", "params": {}}})
    assert GP.after_rig_check(lambda *a: w.append(a), lm, sleep=lambda s: None) == 0
    assert w == []


def test_une_ecriture_qui_echoue_ne_leve_jamais():
    def boom(*a):
        raise OSError("OSC")
    assert GP.after_rig_check(boom, _lm(), sleep=lambda s: None) == 0


# ── le Ring out (routes_dev.gfx_ringout) ──
class _Req:
    def __init__(self, body):
        self._b = body

    async def json(self):
        return self._b


class _Eng:
    id = "reaper"

    def __init__(self):
        self.w = []

    def set_fx_param(self, *a):
        self.w.append(a)


def _ringout(monkeypatch, tmp_path, body, lm, eng):
    import asyncio
    import json
    from bridge import config as C, engine, routes_dev as R
    (tmp_path / ".livemap.json").write_text(json.dumps(lm), encoding="utf-8")
    monkeypatch.setattr(C, "PRESETS_DIR", str(tmp_path))
    sent = []
    monkeypatch.setattr(R, "write_command", lambda cmd: (sent.append(cmd), 1)[1])
    prev = engine.use(eng)
    try:
        return asyncio.run(R.gfx_ringout(_Req(body))), sent
    finally:
        engine.use(prev)


def test_ring_out_verrouille_learn_et_arme_les_meters_une_fois(monkeypatch, tmp_path):
    lm = {"blocks": {"afb": {"track": 3, "fx": 1, "type": "feedback-suppressor",
                             "params": {"learn": {"p": 40, "pmin": 0, "pmax": 1}}}}}
    eng = _Eng()
    r, sent = _ringout(monkeypatch, tmp_path, {"block": "afb", "on": True}, lm, eng)
    assert r["ok"] and r["meters"]
    assert eng.w == [(3, 1, 40, 1.0)]
    assert len(sent) == 1 and sent[0]["action"] == "meters" and "live1_kind" in sent[0]["names"]
    r, sent = _ringout(monkeypatch, tmp_path, {"block": "afb", "on": False}, lm, eng)
    assert eng.w[-1] == (3, 1, 40, 0.0) and sent == []                 # Stop : learn relâché, rien d'armé


def test_les_meters_partent_par_titre_et_reviennent_par_id(monkeypatch, tmp_path):
    # 2026-12-26 : un hôte VST3 ne lit que les TITRES (« Live 1 Freq ») — demandés par id, aucun meter n'était trouvé
    lm = {"blocks": {"afb": {"track": 3, "fx": 1, "type": "feedback-suppressor",
                             "params": {"learn": {"p": 40, "pmin": 0, "pmax": 1}}}}}
    from bridge import routes_dev as R
    _r, sent = _ringout(monkeypatch, tmp_path, {"block": "afb", "on": True}, lm, _Eng())
    assert {"State", "Notches", "Live 1 Freq", "Live 6 Kind"} <= set(sent[0]["names"])
    d = R._by_id({"vals": {"Live 1 Freq": 708.8, "Live 1 Kind": 4}})
    assert d["vals"] == {"live1_hz": 708.8, "live1_kind": 4}
    assert {"Ride", "Voice Loudness", "Voice"} <= set(R._names_for_engine("leveler", ["ride", "loud", "state"]))
    assert "Step" in R._names_for_engine("arpeggiator", ["step"])


def test_ring_out_refuse_un_autre_bloc(monkeypatch, tmp_path):
    lm = {"blocks": {"dly": {"track": 3, "fx": 1, "type": "delay", "params": {}}}}
    r, sent = _ringout(monkeypatch, tmp_path, {"block": "dly", "on": True}, lm, _Eng())
    assert r.status_code == 404 and sent == []
