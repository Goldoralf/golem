# SPDX-License-Identifier: GPL-3.0-or-later
"""Où passent les millisecondes (2026-11-29, Dashboard ▸ Audio buffer, Soundcard) : l'aller-retour MESURÉ au câble,
coupé en buffers (ce que golem règle) + carte (ce qu'elle ajoute). Jamais pour une estimation."""
from bridge import monitors


def test_les_deux_parts_font_le_total():
    # iTwo, Linux, 128×2 : 357 échantillons = 7,4 ms ; le tampon de lecture 256 = 5,33 ms
    assert monitors.split_of(7.4, 256 / 48000 * 1000) == {"buffers_ms": 5.3, "card_ms": 2.1}
    # Volt, Linux, 96×2 : 8,58 ms
    sp = monitors.split_of(8.6, 192 / 48000 * 1000)
    assert sp == {"buffers_ms": 4.0, "card_ms": 4.6} and round(sp["buffers_ms"] + sp["card_ms"], 1) == 8.6


def test_une_part_carte_negative_ne_se_dit_pas():
    # iTwo, ASIO, 512 : 20,7 ms mesurés, moins que deux buffers (21,3) — seul le total est vrai
    assert monitors.split_of(20.7, 2 * 512 / 48000 * 1000) is None


def test_windows_la_mesure_asio_donne_sa_decomposition(monkeypatch):
    from bridge import desktop_audio, roundtrip_asio
    monkeypatch.setattr(monitors.sys, "platform", "win32")
    monkeypatch.setattr(desktop_audio, "settings", lambda: {"driver": "AudioBox ASIO Driver"})
    monkeypatch.setattr(roundtrip_asio, "profile", lambda d: {"rate": 48000, "frames": {"64x2": 211}})
    monkeypatch.setattr(monitors, "_WIN_LAT", {"measured": False, "split": None})
    assert monitors._asio_measured(48000, 64, None) == 4.4
    assert monitors._WIN_LAT["split"] == {"buffers_ms": 2.7, "card_ms": 1.7}
    assert monitors._asio_measured(48000, 128, None) is None             # pas de mesure à cette taille


def test_les_pastilles_ne_touchent_pas_la_decomposition_affichee(monkeypatch):
    # latency_table calcule chaque taille : elle ne doit pas écraser la part de la taille OUVERTE
    from bridge import cards
    monkeypatch.setattr(monitors, "_LAT", {"source": "measured", "period": 128, "nper": 2,
                                           "split": {"buffers_ms": 5.3, "card_ms": 2.1}})
    monkeypatch.setattr(cards, "known", lambda c: {"roundtrip": {"rate": 48000, "frames": {"96x2": 297, "256x2": 563}}})
    monitors.latency_table([96, 256])
    assert monitors._LAT["split"] == {"buffers_ms": 5.3, "card_ms": 2.1}
