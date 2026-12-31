# SPDX-License-Identifier: GPL-3.0-or-later
"""Éteindre et redémarrer le rack (docs/installer.md §4, 2026-12-31). RIEN de réel : aucun sudo, aucun process, aucun
signal — un test qui éteint la machine du développeur serait le pire des tests."""
import asyncio
import json
import os
import subprocess
import sys
import threading

import pytest

from bridge import auth, machine, routes_dev
from bridge import config as C
from bridge import routes_machine as R
from bridge.state import state

DEVS = {"phone": {"id": "m", "kind": "Phone"}, "guest": {"id": "g", "expires": 9e12, "person": "guest:bob"},
        "admin": {"id": "a", "admin": True}}


class Req:
    def __init__(self, method, path, tok=""):
        self.method = method
        self.headers = {"host": "192.168.0.22:8770", **({"x-golem-token": tok} if tok else {})}
        self.cookies, self.query_params = {}, {}
        self.url = type("U", (), {"path": path, "hostname": "192.168.0.22"})()
        self.client = type("C", (), {"host": "192.168.0.25"})()


@pytest.fixture(autouse=True)
def rack(monkeypatch):
    machine._reset_for_tests()
    monkeypatch.delenv("GOLEM_MACHINE_DRY", raising=False)
    monkeypatch.setenv("GOLEM_LAUNCH", "server")
    monkeypatch.setattr(sys, "platform", "linux")
    ran = []

    def fake_run(argv, **k):
        ran.append(argv)
        return type("P", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    def never(*a, **k):
        raise AssertionError(f"a real process or signal: {a}")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(subprocess, "Popen", never)
    monkeypatch.setattr(os, "kill", never)
    monkeypatch.setattr(machine, "autostart_status", lambda: {"on": True})
    monkeypatch.setattr(machine, "POWER_BIN", __file__)           # un fichier qui existe : l'autorisation est posée
    monkeypatch.setattr(state, "perf", {"recording": False})
    monkeypatch.setattr(state, "stopping", False, raising=False)
    yield ran
    machine._reset_for_tests()


def _post(body):
    r = asyncio.run(R.power_post(body))
    return (200, r) if isinstance(r, dict) else (r.status_code, json.loads(r.body))


def test_tout_appareil_appaire_et_personne_d_autre(monkeypatch):
    monkeypatch.setattr(auth, "_device_by_token", lambda t: DEVS.get(t))
    monkeypatch.setattr(auth, "other_band_ok", lambda d: True)
    for tok in DEVS:
        assert auth.allowed_http(Req("POST", "/api/system/power", tok)), tok
        assert auth.allowed_http(Req("GET", "/api/system/power", tok)), tok
    assert not auth.allowed_http(Req("POST", "/api/system/power"))
    assert not auth.allowed_http(Req("GET", "/api/system/power", "inconnu"))


def test_un_golem_dedie_seulement(monkeypatch, rack):
    assert machine.power_status()["available"] is True
    assert rack == [["sudo", "-n", __file__, "check"]]             # la question ne fait rien
    machine.window_opened()                                        # une fenêtre golem : c'est le PC de quelqu'un
    assert machine.power_status()["dedicated"] is False
    machine._reset_for_tests()
    monkeypatch.setenv("GOLEM_LAUNCH", "desktop")
    assert machine.power_status()["dedicated"] is False
    monkeypatch.setenv("GOLEM_LAUNCH", "server")
    monkeypatch.setattr(machine, "autostart_status", lambda: {"on": False})
    assert machine.power_status()["dedicated"] is False
    assert _post({"action": "shutdown"})[0] == 409


def test_sans_l_autorisation_on_dit_quoi_faire(monkeypatch):
    monkeypatch.setattr(machine, "POWER_BIN", "/nulle/part")
    st = machine.power_status()
    assert st["dedicated"] and not st["available"] and "setup-power-sudo.sh" in st["why"]
    assert _post({"action": "restart"})[0] == 409


def test_refus_puis_un_seul_geste(monkeypatch):
    gone = []
    monkeypatch.setattr(routes_dev, "stop_then_power", gone.append)
    assert _post({"action": "poweroff"})[0] == 400 and _post(None)[0] == 400
    monkeypatch.setattr(state, "perf", {"recording": True})
    code, d = _post({"action": "shutdown"})
    assert code == 409 and d["recording"] is True and machine.ui_state()["ui"]["power"] is None
    assert _post({"action": "shutdown", "force": True})[0] == 200
    assert machine.ui_state()["ui"]["power"] == {"action": "shutdown"}      # tous les écrans l'apprennent
    assert _post({"action": "restart", "force": True})[0] == 409
    assert gone == ["shutdown"]


def _run_power(monkeypatch, action, accepted):
    """Le vrai enchaînement, golem et la machine simulés : rend l'ordre des gestes."""
    order = []
    from bridge import engine, routes_system
    monkeypatch.setattr(routes_system, "_rack_reaper_pids", lambda: [])
    monkeypatch.setattr(routes_dev, "_stop_golem_engine_for_shutdown", lambda: order.append("engine"))
    monkeypatch.setattr(routes_dev, "_stop_xvfb", lambda: None)
    monkeypatch.setattr(routes_system, "restore_perf", lambda: None)
    monkeypatch.setattr(routes_dev.time, "sleep", lambda s: None)
    monkeypatch.setattr(machine, "_power_run", lambda v: (order.append(v), (accepted, "refused"))[1])
    monkeypatch.setattr(os, "kill", lambda pid, sig: order.append("bridge"))
    monkeypatch.setattr(engine, "get", lambda: type("E", (), {"restart": lambda self, why: order.append("again")})())
    monkeypatch.setattr(threading.Thread, "start", lambda self: self._target(*self._args, **self._kwargs))
    machine.power_begin(action)
    routes_dev.stop_then_power(action)
    return order


def test_golem_s_arrete_avant_la_machine(monkeypatch):
    assert _run_power(monkeypatch, "shutdown", True) == ["engine", "poweroff", "bridge"]


def test_redemarrer_n_eteint_pas(monkeypatch):
    assert _run_power(monkeypatch, "restart", True) == ["engine", "reboot", "bridge"]


def test_la_machine_refuse_golem_repart(monkeypatch):
    assert _run_power(monkeypatch, "shutdown", False) == ["engine", "poweroff", "again"]
    assert state.stopping is False and machine.ui_state()["ui"]["power"] is None


def test_la_commande_root_n_accepte_que_trois_verbes(monkeypatch):
    monkeypatch.undo()                                             # subprocess réel : le script, jamais ses deux verbes
    sh = os.path.join(C.ROOT, "provision", "power.sh")
    assert subprocess.run(["sh", sh, "check"]).returncode == 0
    for bad in ([], ["halt"], ["poweroff;reboot"], ["--help"]):
        assert subprocess.run(["sh", sh, *bad], capture_output=True).returncode == 2
    src = open(os.path.join(C.ROOT, "provision", "setup-power-sudo.sh"), encoding="utf-8").read()
    assert "$SBIN check, $SBIN poweroff, $SBIN reboot" in src and "NOPASSWD: ALL" not in src


def test_l_installation_pose_l_autorisation_sans_en_dependre():
    src = open(os.path.join(C.ROOT, "provision", "install.sh"), encoding="utf-8").read()
    assert '"$HERE/setup-power-sudo.sh" ||' in src
