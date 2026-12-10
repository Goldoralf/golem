"""Une lane qui sort sur une sortie que la carte n'a pas (test grandeur nature du 2026-12-10 : basse sur OUT 3 d'une
carte à deux sorties — muette, et le contrôle du rig disait ok) : non montée, et dite."""
from bridge import scene_bake as SB


def _paths():
    return [{"id": "guitar-1", "_lane_name": "Guitar 1", "input": 2, "out_sel": "1-2", "chain": []},
            {"id": "bass-1", "_lane_name": "Bass 1", "input": 1, "out_sel": "3", "chain": []},
            {"id": "keys-1", "_lane_name": "Keys 1", "input": "usb1", "out_sel": "2-3", "chain": []},
            {"id": "voice-1", "_lane_name": "Voice 1", "input": 1, "out_sel": "NONE", "chain": []}]


def test_une_lane_sans_sortie_sur_la_carte_n_est_pas_montee_et_le_dit(monkeypatch):
    monkeypatch.setattr(SB, "_card_outputs", lambda: 2)
    um = []
    kept = SB._lanes_with_an_output(_paths(), um)
    assert [p["id"] for p in kept] == ["guitar-1", "keys-1", "voice-1"]   # 2-3 : la sortie 2 existe, elle sonne
    assert um == [{"id": "bass-1", "name": "Bass 1", "input": "1",
                   "reason": "plays to OUT 3, this card has 2 outputs"}]


def test_la_meme_lane_sur_une_carte_a_huit_sorties_est_montee(monkeypatch):
    monkeypatch.setattr(SB, "_card_outputs", lambda: 8)
    um = []
    assert len(SB._lanes_with_an_output(_paths(), um)) == 4 and um == []


def test_carte_inconnue_rien_n_est_retire(monkeypatch):
    monkeypatch.setattr(SB, "_card_outputs", lambda: None)
    um = []
    assert len(SB._lanes_with_an_output(_paths(), um)) == 4 and um == []
