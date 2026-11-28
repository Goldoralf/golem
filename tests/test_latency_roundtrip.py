# SPDX-License-Identifier: GPL-3.0-or-later
"""La latence affichée sous Linux suit la mesure au câble (tools/check-roundtrip.py), pas « 2 × buffer ».

Portable de dev, Volt 276, 2026-11-28 : l'écran disait 2,7 ms à 64 échantillons, le câble a dit 9,2 ms — le moteur ouvre
3 périodes, et la carte ajoute 3 à 5 ms (USB, convertisseurs)."""
from bridge import monitors

VOLT = {"rate": 48000, "frames": {"256x3": 928, "128x3": 537, "64x3": 442, "256x2": 672, "128x2": 452}}


def hw(period, nper, rate=48000):
    return {"period": period, "buffer": period * nper, "rate": rate}


def test_reglage_mesure_au_cable():
    assert monitors.latency_from_hw(hw(64, 3), hw(64, 3), VOLT) == (9.2, "measured")
    assert monitors.latency_from_hw(hw(128, 2), hw(128, 2), VOLT) == (9.4, "measured")


def test_autre_reglage_estime_avec_la_part_de_la_carte_la_plus_proche():
    ms, src = monitors.latency_from_hw(hw(96, 3), hw(96, 3), VOLT)
    # mesuré au câble ensuite : 96×3 = 10,48 ms. L'estimation prend la part de carte la plus grande à égale distance
    # (64 et 128) : elle reste au-dessus, jamais en dessous
    assert src == "estimated" and 10.48 <= ms < 12.0


def test_sans_mesure_les_tampons_seuls_un_minimum():
    assert monitors.latency_from_hw(hw(64, 3), hw(64, 3), None) == (5.3, "buffers")
    assert monitors.latency_from_hw(hw(64, 3), hw(64, 3), {**VOLT, "rate": 44100}) == (5.3, "buffers")


def test_le_tableau_des_pastilles(monkeypatch):
    from bridge import cards
    monkeypatch.setattr(cards, "known", lambda cid: {"roundtrip": VOLT})
    monkeypatch.setitem(monitors._LAT, "nper", 3)
    t = monitors.latency_table([64, 96, 128])
    assert t[64] == [9.2, "measured"] and t[96][1] == "estimated" and t[128] == [11.2, "measured"]
