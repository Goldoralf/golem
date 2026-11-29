# SPDX-License-Identifier: GPL-3.0-or-later
"""macOS rattrapé le 2026-11-29 (docs/platforms.md, « macOS — first session on a real Mac ») — à l'aveugle, sans Mac :
le REAPER que golem a laissé ouvert, les phases de l'écran d'installation, le Golem Engine jamais atteint sous macOS.
Faux `ps`, faux Apple Events : tourne partout (CI Linux)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from bridge import engines as E
from provision import desktop, desktop_window

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PS = """  101 /Applications/REAPER.app/Contents/MacOS/REAPER -nosplash {root}/sets/golem-set.rpp
  202 /Applications/REAPER.app/Contents/MacOS/REAPER -nosplash /Users/w/Music/my-song.rpp
  303 /usr/bin/grep REAPER {root}/sets
"""


def test_le_reaper_de_golem_se_reconnait_a_son_projet():
    root = "/Users/w/golem"
    out = PS.format(root=root)
    sets = (root + "/sets").casefold()
    assert desktop._mac_golem_reaper_pids(out, {101, 202}, sets) == {101}
    # un processus qui n'est pas un REAPER (le grep qui cherche) n'est jamais pris, même si sa ligne cite sets/
    assert desktop._mac_golem_reaper_pids(out, {202}, sets) == set()


@pytest.fixture
def mac_reaper(monkeypatch):
    """Un REAPER de golem ouvert (PID 101) ; le « quit » par Apple Event le ferme."""
    alive = {101}
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setattr(desktop, "reaper_pids", lambda: set(alive))
    sets = str(desktop.ROOT / "sets")

    def run(cmd, **kw):
        assert cmd[:2] == ["ps", "-axww"]                                 # jamais pgrep -f (il se trouverait lui-même)
        lines = [f"{p} /Applications/REAPER.app/Contents/MacOS/REAPER -nosplash {sets}/golem-set.rpp" for p in alive]
        return subprocess.CompletedProcess(cmd, 0, stdout="\n".join(lines) + "\n", stderr="")
    monkeypatch.setattr(desktop.subprocess, "run", run)
    quits = []

    def quit_():
        quits.append(1)
        alive.clear()
        return True
    monkeypatch.setattr(desktop_window, "mac_quit_reaper", quit_)
    monkeypatch.setattr(desktop_window.sys, "platform", "darwin")
    return alive, quits


def test_le_lanceur_ferme_le_reaper_que_golem_a_laisse(mac_reaper):
    alive, quits = mac_reaper
    assert desktop._golem_reaper_pids() == {101}
    assert desktop._close_leftover_reaper(wait_s=2) is True and quits == [1] and not alive


def test_un_reaper_ouvert_a_la_main_n_est_jamais_ferme(mac_reaper, monkeypatch):
    alive, quits = mac_reaper
    monkeypatch.setattr(desktop.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, stdout="101 /Applications/REAPER.app/Contents/MacOS/REAPER /Users/w/Music/song.rpp\n", stderr=""))
    assert desktop._close_leftover_reaper(wait_s=1) is True and quits == [] and alive == {101}


def test_un_reaper_de_golem_fige_n_est_pas_tue_sous_macos(mac_reaper):
    # reaper_hung est une question Windows (WM_NULL) : sous macOS il n'y a rien à terminer, `start` le dira
    assert desktop._close_hung_reaper() == 0


# ── l'écran Install : des phases comme sous Windows ───────────────────────────

def test_l_installateur_mac_a_ses_phases():
    sys.path.insert(0, os.path.join(ROOT, "installer"))
    import platform_macos as M
    import phases as PH
    ph = M.phases({"src": ROOT, "dir": ROOT, "packs": ["di", "guitar"]})
    steps = [s for s, _ in M.STEPS]
    assert [p["step"] for p in ph] == steps                               # une phase par étape, dans l'ordre
    assert all(p["est"] >= 0 for p in ph) and "442 MB" in ph[3]["label"]
    assert "reverb" not in dict(M.STEPS)["system"]                       # Dragonfly est parti le 2026-11-27
    tr = PH.Tracker(ph, M.STEPS).public()
    assert tr["total_est"] and len(tr["phases"]) == len(steps)


# ── le Golem Engine n'est jamais atteint sous macOS ───────────────────────────

@pytest.fixture
def root(tmp_path, monkeypatch):
    built = tmp_path / "built"
    (built / "golem" / "engine").mkdir(parents=True)
    for f in ("run.sh", "run.py"):
        (built / "golem" / "engine" / f).write_text("")
    monkeypatch.setenv("GOLEM_ENGINE_DIR", str(built))                    # même construit, il n'est pas porté
    shutil.copytree(os.path.join(ROOT, "config", "engines"), tmp_path / "config" / "engines")
    return str(tmp_path)


def test_le_golem_engine_n_est_pas_choisissable_sous_macos(root):
    eng = {e["id"]: e for e in E.descriptors(root, "darwin")}
    assert not eng["ardour"]["available"] and "macOS" in eng["ardour"]["reason"]
    with pytest.raises(ValueError, match="macOS"):
        E.write_choice("ardour", root=root, platform="darwin")
    # un engine.json copié d'un PC (ou écrit à la main) : macOS reste sur REAPER
    with open(os.path.join(root, "config", E.CHOICE_FILE), "w") as f:
        json.dump({"engine": "ardour"}, f)
    assert E.current(root, "darwin") == "reaper" and E.current(root, "linux") == "ardour"


def test_sous_macos_aucun_statut_du_golem_engine_n_est_lu(monkeypatch, tmp_path):
    from bridge import cards
    from bridge import config as C
    monkeypatch.setattr(C, "PRESETS_DIR", str(tmp_path))
    (tmp_path / ".engine-status.json").write_text("{not json")             # un fichier cassé laissé par un autre moteur
    monkeypatch.setattr(E, "current", lambda *a, **k: "reaper")
    assert cards.engine_card() is None


def test_le_lanceur_mac_ne_demarre_jamais_le_golem_engine(monkeypatch):
    monkeypatch.setattr(E, "current", lambda root=None, platform=None: E.default_id(root, "darwin"))
    assert desktop.chosen_engine() == "reaper"
