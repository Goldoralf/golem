# SPDX-License-Identifier: GPL-3.0-or-later
"""NAM bâti par golem (0.7.15 le 2026-10-22, 0.8.0 le 2026-12-07, 0.8.1 le 2026-12-09, 0.8.2 le 2026-12-15) : les versions officielles depuis 0.7.14 ne publient
aucun binaire et 0.7.13 ne lit pas les captures A2 — le build du tag amont les lit (mesuré en 0.7.15). Épinglé dans les
deux pins.json, posé PAR-DESSUS l'officiel ou un build golem plus ancien ; l'A2 n'est refusée que là où il n'est pas posé."""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pins(osn):
    return json.load(open(os.path.join(ROOT, "provision", osn, "pins.json"), encoding="utf-8"))


def test_les_deux_pins_portent_le_build_golem():
    win, mac = _pins("windows"), _pins("macos")
    for p in (win, mac):
        assert p["nam_golem"]["version"] == "0.8.2" and re.fullmatch(r"[0-9a-f]{64}", p["nam_golem"]["sha256"])
        assert p["nam_golem"]["url"].startswith("https://github.com/Goldoralf/golem-binaries/releases/download/nam-0.8.2-golem/")
    assert re.fullmatch(r"[0-9a-f]{64}", win["nam_golem"]["replaces_sha256"])     # la DLL du 0.7.13 officiel…
    ups = win["nam_golem"]["upgrades_sha256"]                                       # … ou celle d'un build golem plus ancien
    assert ups and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in ups)
    assert win["nam_golem"]["replaces_sha256"] not in ups
    # la DLL du build golem 0.8.0 (2026-12-07) : un Windows qui l'a reçue passe à la suivante
    assert "1c0e6c1eec1b7c8bae2b802a932147c08371052d45eb61a8e36e4c0ba2b89d90" in ups
    # celle du build golem 0.8.1 (2026-12-09) aussi
    assert "a8e89d561a04409d047f320a31874dfd25da09731a3515519e611c785720162e" in ups


def test_l_installeur_windows_ne_remplace_que_l_officiel():
    s = open(os.path.join(ROOT, "provision", "windows", "install-system.ps1"), encoding="utf-8-sig").read()
    assert "$pins.nam_golem.replaces_sha256" in s and "$pins.nam_golem.upgrades_sha256" in s and "CheckSha $gz $pins.nam_golem.sha256" in s
    assert "kept as is (A2 captures stay unavailable)" in s and "golem-nam-version.txt" in s


def test_l_a2_n_est_refusee_que_sans_le_build_golem(monkeypatch):
    from bridge import rig
    monkeypatch.setattr(rig, "_platform", lambda: "win32")
    monkeypatch.setattr(rig, "_nam_golem_version", lambda: "")
    assert rig.nam_unreadable() == ["SlimmableContainer"]
    monkeypatch.setattr(rig, "_nam_golem_version", lambda: "0.7.15")
    assert rig.nam_unreadable() == []
    monkeypatch.setattr(rig, "_nam_golem_version", lambda: "0.8.0")
    assert rig.nam_unreadable() == []
    monkeypatch.setattr(rig, "_nam_golem_version", lambda: "0.8.1")
    assert rig.nam_unreadable() == []
    monkeypatch.setattr(rig, "_nam_golem_version", lambda: "0.8.2")
    assert rig.nam_unreadable() == []
    monkeypatch.setattr(rig, "_platform", lambda: "linux")
    assert rig.nam_unreadable() == []


def test_golem_rig_accepte_l_etat_0_7_15_et_regle_slim():
    lua = open(os.path.join(ROOT, "reaper", "Scripts", "golem_rig.lua"), encoding="utf-8").read()
    assert 'fields[2] ~= "0.7.15"' in lua and 'fields[2] ~= "0.8.0"' in lua and 'fields[2] ~= "0.8.1"' in lua and 'fields[2] ~= "0.8.2"' in lua and "function set_nam_slim(tr, fx)" in lua
    assert lua.count("set_nam_slim(tr, fx)") >= 3                          # la définition + le cœur + les blocs NAM
