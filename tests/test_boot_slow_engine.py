# SPDX-License-Identifier: GPL-3.0-or-later
"""Un moteur LENT au premier démarrage reçoit quand même son premier preset (2026-12-01,
docs/windows-test-2026-12-01-setup-exe.md) : sur un Windows neuf, le lanceur du Golem Engine scanne d'abord chaque VST3
(2 min 30 en VM) ; boot_recall renonçait à 60 s et rien ne rappelait la bank 00 ensuite. Horloge et moteur simulés."""
import asyncio

from bridge import boot_progress, recall, startup_home
from bridge.state import state


def _run(monkeypatch, arrives_after, wait_s=None):
    clock = [0.0]
    monkeypatch.setattr(recall.time, "time", lambda: clock[0])
    monkeypatch.setattr(state, "reaper_running", False)
    monkeypatch.setattr(state, "preset_id", None)
    if wait_s is not None:
        monkeypatch.setattr(recall, "BOOT_ENGINE_WAIT_S", wait_s)

    async def tick(s):                                   # chaque attente avance l'horloge ; le moteur arrive à son heure
        clock[0] += s
        if clock[0] >= arrives_after:
            state.reaper_running = True
    monkeypatch.setattr(recall.asyncio, "sleep", tick)
    monkeypatch.setattr(recall, "_read_json", lambda *a, **k: {})
    monkeypatch.setattr(startup_home, "plan", lambda: None)
    monkeypatch.setattr(startup_home, "first_slot", lambda sl=None: 1)
    slots, failed = [], []

    async def slot_async(n, *a, **k):
        slots.append(n)
        return True
    monkeypatch.setattr(recall, "slot_async", slot_async)
    monkeypatch.setattr(boot_progress, "fail", lambda why: failed.append(why))
    monkeypatch.setattr(boot_progress, "preset_done", lambda ok=True: None)
    asyncio.run(recall.boot_recall())
    return slots, failed


def test_un_moteur_arrive_apres_2_min_30_recoit_la_bank_00(monkeypatch):
    slots, failed = _run(monkeypatch, arrives_after=150)
    assert slots == [1] and failed == []


def test_un_moteur_jamais_venu_est_dit_par_son_nom_pas_reaper(monkeypatch):
    monkeypatch.setattr(state, "engine", {"id": "ardour", "name": "Golem Engine"}, raising=False)
    slots, failed = _run(monkeypatch, arrives_after=10 ** 9, wait_s=120)
    assert slots == [] and failed == ["Golem Engine did not start within 2 min"]


def test_un_seul_demarrage_a_la_fois(monkeypatch):
    """monitors._remount_after_restart ne double pas un démarrage qui attend encore le moteur."""
    monkeypatch.setattr(recall, "_boot_running", True)
    assert recall.boot_recall_running() is True
    slots, _ = _run(monkeypatch, arrives_after=0)
    assert slots == []
