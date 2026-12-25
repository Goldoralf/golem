# SPDX-License-Identifier: GPL-3.0-or-later
"""Les gestes golem-fx au pied (bridge/gfx_gestures.py) : momentané si le switch relâche, une bascule sinon."""
from bridge import engine, gfx_gestures as G

LM = {"blocks": {"arp": {"track": 4, "fx": 2, "type": "arpeggiator",
                         "params": {"hold": {"p": 33, "pmin": 0, "pmax": 1}}}}}
CLAIM = {"block": "arp", "param": "hold"}


class _Eng:
    id = "reaper"

    def __init__(self):
        self.w = []

    def set_fx_param(self, *a):
        self.w.append(a)


def _with(fn):
    eng, prev = _Eng(), None
    prev = engine.use(eng)
    try:
        G.reset()
        fn()
        return eng.w
    finally:
        engine.use(prev)


def test_les_gestes_viennent_du_descripteur_et_pas_l_apprentissage():
    assert "hold" in G.gesture_ids("arpeggiator")
    assert "kill" in G.gesture_ids("killswitch")
    assert G.gesture_ids("feedback-suppressor") == set()
    assert G.gesture_ids("delay-nope") == set()


def test_un_switch_qui_relache_tient_le_geste():
    w = _with(lambda: (G.edge(7, True, CLAIM, LM, True), G.edge(7, False, CLAIM, LM, True)))
    assert w == [(4, 2, 33, 1.0), (4, 2, 33, 0.0)]


def test_un_switch_sans_relachement_bascule():
    def run():
        assert G.edge(7, True, CLAIM, LM, False) is True
        assert G.edge(7, False, CLAIM, LM, False) is None        # le relâchement fabriqué n'éteint rien
        assert G.edge(7, True, CLAIM, LM, False) is False
    assert _with(run) == [(4, 2, 33, 1.0), (4, 2, 33, 0.0)]


def test_le_tap_de_l_ecran_bascule_et_un_rappel_repart_de_zero():
    def run():
        assert G.tap(8, CLAIM, LM) is True
        G.reset()
        assert G.tap(8, CLAIM, LM) is True
    assert _with(run) == [(4, 2, 33, 1.0), (4, 2, 33, 1.0)]


def test_un_bloc_absent_du_livemap_n_ecrit_rien():
    assert _with(lambda: G.edge(7, True, {"block": "x", "param": "hold"}, LM, True)) == []


def test_switches_ne_garde_que_les_gestes_connus(monkeypatch):
    from bridge import store
    blocks = [({"id": "arp", "type": "arpeggiator", "foot": 7, "foot_gesture": "hold"}, "k"),
              ({"id": "ks", "type": "killswitch", "foot": 8, "foot_gesture": "bogus"}, "k"),
              ({"id": "d", "type": "delay", "foot": 9}, "k")]
    monkeypatch.setattr(store, "_foot_blocks", lambda p: blocks)
    assert G.switches({"x": 1}) == {7: {"block": "arp", "param": "hold"}}


def test_le_pied_et_l_ecran_passent_par_le_geste(monkeypatch):
    from bridge import app, foot
    monkeypatch.setattr(app.state, "gesture_switches", {7: CLAIM})
    monkeypatch.setattr(app.state, "stomps", {})
    monkeypatch.setattr(app, "_cached_json", lambda *a: LM)
    monkeypatch.setitem(foot._DEVICE, "edge_switches", {7})

    def run():
        app._on_stomp_edge(7, True)
        assert app.state.stomps[7] is True
        app._on_stomp_edge(7, False)
        assert app.state.stomps[7] is False
        app._do_stomp(7, source="ui")                   # l'écran : une bascule
        assert app.state.stomps[7] is True
        app._do_stomp(7, want=False, source="foot")     # le CC du pied cède aux fronts : rien
        assert app.state.stomps[7] is True
    assert _with(run) == [(4, 2, 33, 1.0), (4, 2, 33, 0.0), (4, 2, 33, 1.0)]
