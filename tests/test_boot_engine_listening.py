# SPDX-License-Identifier: GPL-3.0-or-later
"""Le premier démarrage d'un golem dédié (2026-12-31) : le preset partait avant que le moteur n'écoute (perdu), et le
lanceur oubliait la paire de retour de la console."""
import asyncio
import os
import subprocess
import time

import pytest

from bridge import boot_progress, config as C, engine, recall, startup_home
from bridge.engine import ardour
from bridge.state import state

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def eng(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "PRESETS_DIR", str(tmp_path))
    pid = tmp_path / ".engine.pid"
    pid.write_text("4242")
    monkeypatch.setattr(ardour, "pid_file", lambda: str(pid))
    e = ardour.ArdourEngine()
    monkeypatch.setattr(e, "pid", lambda: 4242)
    return e


def _beat(tmp_path, at):
    f = tmp_path / ".engine-status.json"
    f.write_text("{}")
    os.utime(f, (at, at))


def test_le_battement_d_avant_le_lancement_ne_compte_pas(eng, tmp_path, monkeypatch):
    from bridge import monitors
    now = time.time()
    os.utime(tmp_path / ".engine.pid", (now, now))
    assert eng.listening() is False
    _beat(tmp_path, now - 30)                          # le moteur d'avant le redémarrage
    monkeypatch.setattr(monitors, "_watch_started_since", lambda t0: True)      # sa ligne « démarré », encore au journal
    assert eng.listening() is False and not eng.ready_since(now - 5)
    _beat(tmp_path, now + 4)
    assert eng.listening() is True and eng.ready_since(now - 5)


def test_le_premier_preset_attend_que_le_moteur_ecoute(monkeypatch):
    clock, sent = [0.0], []

    class Eng:
        def listening(self):
            return clock[0] >= 7

    async def tick(s):
        clock[0] += s

    async def slot_async(n, *a, **k):
        sent.append(clock[0])
        return True
    monkeypatch.setattr(engine, "get", lambda: Eng())
    monkeypatch.setattr(recall.time, "time", lambda: clock[0])
    monkeypatch.setattr(recall.asyncio, "sleep", tick)
    monkeypatch.setattr(state, "reaper_running", True)
    monkeypatch.setattr(state, "preset_id", None)
    monkeypatch.setattr(recall, "_read_json", lambda *a, **k: {})
    monkeypatch.setattr(startup_home, "plan", lambda: None)
    monkeypatch.setattr(startup_home, "first_slot", lambda sl=None: 1)
    monkeypatch.setattr(recall, "slot_async", slot_async)
    monkeypatch.setattr(boot_progress, "preset_done", lambda ok=True: None)
    asyncio.run(recall.boot_recall())
    assert len(sent) == 1 and sent[0] >= 7


@pytest.mark.skipif(os.name == "nt", reason="lanceur bash")
def test_le_lanceur_passe_la_paire_de_retour(tmp_path):
    run = tmp_path / "eng" / "golem" / "engine" / "run.sh"
    run.parent.mkdir(parents=True)
    out = tmp_path / "vu"
    run.write_text(f'#!/bin/bash\necho "[$GOLEM_ENGINE_MAIN_OUT]" > {out}.tmp; mv {out}.tmp {out}\n')
    run.chmod(0o755)
    here = tmp_path / "golem"                          # un golem factice : seul bridge.engine.ardour est lu
    (here / "bridge" / "engine").mkdir(parents=True)
    for p in ("bridge/__init__.py", "bridge/engine/__init__.py"):
        (here / p).write_text("")
    (here / "bridge/engine/ardour.py").write_text(
        "def card_device(): return ''\ndef main_out_env(): return {'GOLEM_ENGINE_MAIN_OUT': '17'}\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GOLEM_ENGINE")}
    subprocess.run(["bash", "-c", f'. "{ROOT}/provision/lib-engine.sh"; start_golem_engine "{here}"'], check=True,
                   env={**env, "GOLEM_ENGINE_DIR": str(tmp_path / "eng"), "GOLEM_ENGINE_LOG": str(tmp_path / "log")})
    for _ in range(100):
        if out.exists():
            break
        time.sleep(0.05)
    assert out.read_text().strip() == "[17]"
