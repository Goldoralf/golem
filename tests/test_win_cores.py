# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows : le moteur sur les cœurs que les pilotes laissent tranquilles (bridge/win_cores.py, 2026-11-29). Le portable de
dev : DPC NVIDIA jusqu'à 5,35 ms sur les CPU 0, 4, 6, 8 ; le moteur sur 2, 3, 10, 11 = 0 craquement en 2 min à 512.
Topologie, charge et affinité simulées : tourne partout (CI Linux)."""
import struct

import pytest

from bridge import win_cores as W

# le i9-13900H : 6 cœurs P (deux fils, classe 1), 8 cœurs E (un fil, classe 0)
CORES = [([0, 1], 1), ([2, 3], 1), ([4, 5], 1), ([6, 7], 1), ([8, 9], 1), ([10, 11], 1)] + [([i], 0) for i in range(12, 20)]
# DPC + interruptions depuis le démarrage, comme LatencyMon les répartissait (CPU 0, 4, 6, 8 chargés)
LOAD = {0: 450.0, 1: 25.0, 2: 9.0, 3: 6.0, 4: 320.0, 5: 60.0, 6: 175.0, 7: 120.0, 8: 91.0, 9: 19.0, 10: 7.0, 11: 4.0,
        **{i: 30.0 for i in range(12, 20)}}


def _record(cpus, eff, group=0):
    mask = sum(1 << c for c in cpus)
    body = struct.pack("<II", 0, 48) + bytes([0, eff]) + bytes(20) + struct.pack("<H", 1) + struct.pack("<QH6x", mask, group)
    return body.ljust(48, b"\0")


def test_la_topologie_windows_se_lit():
    raw = _record([0, 1], 1) + _record([2, 3], 1) + _record([12], 0) + _record([0, 1], 1, group=1)
    assert W.parse_topology(raw) == [([0, 1], 1), ([2, 3], 1), ([12], 0)]          # le groupe 1 est ignoré


def test_les_coeurs_rapides_les_plus_tranquilles():
    cpus, scores = W.choose(CORES, LOAD)
    assert cpus == [2, 3, 10, 11]                                                  # ce qui a joué sans craquement
    assert scores[(0, 1)] == 475.0 and scores[(10, 11)] == 11.0
    assert all(c < 12 for c in cpus)                                              # jamais un cœur E


def test_jamais_tous_les_coeurs_rapides_et_rien_sans_donnees():
    two = [([0, 1], 1), ([2, 3], 1)]
    assert W.choose(two, {0: 1.0, 1: 1.0, 2: 9.0, 3: 9.0}, n=2)[0] == [0, 1]       # un cœur reste à Windows
    assert W.choose([], LOAD) == ([], {}) and W.choose(CORES, {}) == ([], {})
    flat = [([i], 0) for i in range(4)]                                            # non hybride, sans hyperthreading
    assert W.choose(flat, {0: 5.0, 1: 0.1, 2: 0.2, 3: 9.0})[0] == [1, 2]


@pytest.fixture
def win(monkeypatch, tmp_path):
    aff = {}
    monkeypatch.setattr(W.sys, "platform", "win32")
    monkeypatch.setattr(W, "PERF_CFG", str(tmp_path / "perf.json"))
    monkeypatch.setattr(W.C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(W, "topology", lambda: CORES)
    monkeypatch.setattr(W, "driver_load", lambda: LOAD)
    monkeypatch.setattr(W, "boot_time", lambda: 1_000_000)
    monkeypatch.setattr(W, "_st", {"cpus": None, "pid": None, "mask": None, "why": None, "scores": None, "error": None})

    def affinity(pid, mask=None):
        if mask is None:
            return aff.get(pid, (1 << 20) - 1)
        aff[pid] = mask
        return True
    monkeypatch.setattr(W, "_affinity", affinity)
    return aff


def test_le_moteur_est_pose_et_le_choix_retenu_pour_ce_demarrage(win, monkeypatch):
    st = W.tick(4242)
    assert st["cpus"] == [2, 3, 10, 11] and win[4242] == W.mask_of([2, 3, 10, 11])
    # le moteur a joué sur 2,3 : le pilote audio les « charge » — le choix ne bouge pas pendant ce démarrage
    monkeypatch.setattr(W, "driver_load", lambda: {**LOAD, 2: 200.0, 3: 200.0})
    assert W.tick(5151)["cpus"] == [2, 3, 10, 11] and win[5151] == W.mask_of([2, 3, 10, 11])
    # un nouveau démarrage de Windows : des compteurs neufs, un choix neuf
    monkeypatch.setattr(W, "boot_time", lambda: 2_000_000)
    assert W.tick(6161)["cpus"] == [8, 9, 10, 11]


def test_reglage_a_la_main_et_interrupteur(win):
    W._save_cfg({"audio_cpus": [1, 9]})
    assert W.tick(77)["cpus"] == [1, 9] and "by hand" in W.status()["why"]
    W._save_cfg({"pin_audio_threads": False})
    W.tick(77)
    assert W.status()["cpus"] is None and win[77] == (1 << (W.os.cpu_count() or 1)) - 1   # rendu à tous les cœurs


def test_hors_windows_rien(monkeypatch):
    monkeypatch.setattr(W.sys, "platform", "linux")
    called = []
    monkeypatch.setattr(W, "_affinity", lambda *a: called.append(a))
    W.tick(1)
    assert called == []
