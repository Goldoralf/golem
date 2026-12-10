"""Sous le Golem Engine, le tempo entendu arrive par le témoin d'horloge (`bpm`) — l'OSC /tempo/raw est celui de REAPER
(test grandeur nature du 2026-12-10 : l'écran disait 120 sur un morceau à 112)."""
from bridge import monitors as M
from bridge.state import state


def test_le_temoin_du_golem_engine_donne_le_tempo(monkeypatch):
    monkeypatch.setattr(state, "tempo", 120)
    M._tempo_from_witness({"ticks": 1, "t": 2.0, "on": True, "bpm": 112.0})
    assert state.tempo == 112


def test_le_temoin_de_reaper_sans_bpm_ne_touche_a_rien(monkeypatch):
    monkeypatch.setattr(state, "tempo", 97)
    M._tempo_from_witness({"ticks": 1, "t": 2.0, "on": True})
    M._tempo_from_witness({"ticks": 1, "t": 2.0, "bpm": "n/a"})
    M._tempo_from_witness({"ticks": 1, "t": 2.0, "bpm": 0})
    assert state.tempo == 97
