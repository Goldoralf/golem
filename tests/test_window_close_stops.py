# SPDX-License-Identifier: GPL-3.0-or-later
"""La croix de la fenêtre arrête golem desktop (décision du 2026-11-08, docs/ui-architecture.md §5).

Sous Windows, fermer un logiciel par sa croix le ferme : la fenêtre de golem fermée laissait REAPER et le bridge
tourner sans rien à l'écran. Ce qui reste vrai : « Continue on a tablet » ferme la fenêtre SANS arrêter golem,
`golem server` n'a pas de fenêtre, Linux garde son lanceur, et un WebSocket coupé sans que la fenêtre parte n'arrête
rien. Aucun processus réel n'est touché."""
import asyncio
import sys
import time
from pathlib import Path

import pytest

from bridge import app as _app  # noqa: F401 — importé sous la VRAIE plateforme : la fixture se dit win32, et un
from bridge import machine       # premier import de bridge.app sous ce masque cherche winreg (absent sous Linux)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def desktop(monkeypatch):
    machine._reset_for_tests()
    monkeypatch.delenv("GOLEM_MACHINE_DRY", raising=False)
    monkeypatch.setenv("GOLEM_LAUNCH", "desktop")
    monkeypatch.setattr(sys, "platform", "win32")
    yield
    machine._reset_for_tests()


def _closed_since(seconds):
    machine.window_opened()
    machine.window_closed()
    return time.monotonic() + seconds


def test_la_croix_arrete_golem_desktop_apres_le_delai():
    t = _closed_since(0)
    assert not machine.close_stops_golem(now=t + 1)                       # une page qui se recharge se reconnecte avant
    assert machine.close_stops_golem(now=t + machine.CLOSE_STOP_S + 0.1)


def test_une_fenetre_encore_ouverte_n_arrete_rien():
    machine.window_opened()
    machine.window_opened()
    machine.window_closed()
    assert not machine.close_stops_golem(now=time.monotonic() + 60)


def test_continuer_sur_une_tablette_n_arrete_pas_golem():
    t = _closed_since(0)
    machine.window_detached()
    assert not machine.close_stops_golem(now=t + 60)
    machine.window_opened()                                                 # rouverte : sa croix arrête de nouveau
    machine.window_closed()
    assert machine.close_stops_golem(now=time.monotonic() + machine.CLOSE_STOP_S + 0.1)


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_golem_desktop_sur_les_trois_systemes(monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    t = _closed_since(0)
    assert machine.close_stops_golem(now=t + machine.CLOSE_STOP_S + 0.1)


@pytest.mark.parametrize("launch", ["server", None])
def test_ni_golem_server_ni_l_autostart(monkeypatch, launch):
    """L'autostart d'une boîte dédiée lance `golem server` (provision/autostart) : GOLEM_LAUNCH=server."""
    if launch:
        monkeypatch.setenv("GOLEM_LAUNCH", launch)
    else:
        monkeypatch.delenv("GOLEM_LAUNCH", raising=False)
    t = _closed_since(0)
    assert not machine.close_stops_golem(now=t + 60)


def test_jamais_avant_une_premiere_fenetre():
    assert not machine.close_stops_golem(now=time.monotonic() + 60)


# ── le déclenchement (bridge/app.py) ─────────────────────────────────────────────────────────────────
@pytest.fixture
def app(monkeypatch):
    from bridge import app as A
    from provision import desktop as D
    calls = []
    monkeypatch.setattr(A.routes_dev, "_ui_quit_desktop", lambda full: calls.append(full) or {"ok": True})
    monkeypatch.setattr(A.machine_mod, "close_stops_golem", lambda now=None: True)
    monkeypatch.setattr(A.state, "stopping", False, raising=False)
    return A, D, calls


def test_la_fenetre_partie_arrete_golem_par_le_chemin_du_bouton_stop(app, monkeypatch):
    A, D, calls = app
    monkeypatch.setattr(D, "app_window_pids", lambda: [])
    assert A.stop_if_window_closed() is True
    assert calls == [True] and A.state.stopping is True


def test_un_websocket_coupe_sans_que_la_fenetre_parte_n_arrete_rien(app, monkeypatch):
    A, D, calls = app
    monkeypatch.setattr(D, "app_window_pids", lambda: [4242])
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    wanted = iter([True, True, False])                           # la page se reconnecte au deuxième regard
    monkeypatch.setattr(A.machine_mod, "close_stops_golem", lambda now=None: next(wanted))
    assert A.stop_if_window_closed() is False
    assert calls == [] and A.state.stopping is False


def test_la_fenetre_fermee_sur_un_autre_golem_arrete_celui_d_ici(app, monkeypatch):
    """Partie voir un autre golem (Settings ▸ Connect ▸ Golems), la fenêtre vit sans WebSocket : golem continue, puis
    s'arrête quand elle se ferme là-bas."""
    A, D, calls = app
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    pids = iter([[1], [1], [1], []])
    monkeypatch.setattr(D, "app_window_pids", lambda: next(pids))
    assert A.stop_if_window_closed() is True and calls == [True]


def test_deja_en_train_de_s_arreter(app, monkeypatch):
    A, D, calls = app
    monkeypatch.setattr(D, "app_window_pids", lambda: [])
    monkeypatch.setattr(A.state, "stopping", True, raising=False)
    assert A.stop_if_window_closed() is False and calls == []


def test_fermer_sans_stop_marque_la_fermeture_voulue(monkeypatch):
    """« Continue on a tablet » : /api/ui/quit sans `stop`."""
    from bridge import routes_dev
    monkeypatch.setattr(routes_dev, "_ui_quit_desktop", lambda full: {"ok": True})
    machine.window_opened()
    asyncio.run(routes_dev.ui_quit(None))
    machine.window_closed()
    assert not machine.close_stops_golem(now=time.monotonic() + 60)


def test_echap_ne_ferme_plus_la_fenetre():
    """Fermer arrête maintenant golem : Échap, pressé par réflexe, ne doit plus le faire."""
    html = (ROOT / "app" / "device.html").read_text(encoding="utf-8")
    handler = html[html.index("addEventListener('keydown'"):]
    handler = handler[:handler.index("});") + 3]
    assert "Escape" in handler and "quit()" not in handler


# ── Linux : le profil dédié de provision/golem, où qu'il soit (snap compris) ─────────────────────────
@pytest.mark.parametrize("ps, alive", [
    ("/usr/bin/chromium --app=http://127.0.0.1:8770/app/device.html --user-data-dir=/home/u/.local/share/golem/browser --window-size=1024,664", True),
    ("/snap/chromium/123/usr/lib/chromium-browser/chrome --user-data-dir=/home/u/snap/chromium/common/golem/browser", True),
    ("/usr/bin/google-chrome --user-data-dir=/home/u/.config/google-chrome", False),        # le navigateur personnel
    ("/usr/bin/firefox", False),
])
def test_linux_reconnait_la_fenetre_de_golem_seulement(monkeypatch, ps, alive):
    import subprocess
    from bridge import app as A
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: type("R", (), {"stdout": ps + "\n"})())
    assert A._window_alive() is alive


# ── Linux : l'arrêt complet (routes_dev._linux_full_stop), corrigé le 2026-11-08 au premier essai réel ──────────
@pytest.fixture
def linux_stop(monkeypatch):
    """Rien de réel : os.kill, pkill, l'OSC et /proc sont simulés ; on note l'ordre des gestes."""
    import os
    import subprocess
    from bridge import desktop_audio, routes_dev, routes_system
    steps, alive = [], {"reaper": [111, 112]}
    monkeypatch.setattr(routes_system, "_rack_reaper_pids", lambda: list(alive["reaper"]))
    monkeypatch.setattr(routes_system, "_wait_reaper_dead",
                        lambda timeout=12.0: steps.append("wait-reaper") or alive["reaper"] == [])
    monkeypatch.setattr(desktop_audio, "save_project_in_place",
                        lambda wait=1.0: steps.append("save") or "/x/sets/golem-set.rpp")

    def kill(pid, sig):
        steps.append(("kill", pid))
        if pid in alive["reaper"]:
            alive["reaper"].remove(pid)
    monkeypatch.setattr(os, "kill", kill)
    monkeypatch.setattr(subprocess, "run", lambda argv, **k: steps.append(tuple(argv)))
    monkeypatch.setattr(routes_dev, "_stop_xvfb", lambda: steps.append("xvfb") or 1)
    monkeypatch.setattr(routes_system, "restore_perf", lambda: steps.append("perf"))
    monkeypatch.setattr(routes_dev, "_stop_golem_engine_for_shutdown", lambda: steps.append("engine"))
    return routes_dev, steps, alive


@pytest.mark.parametrize("prev, calls", [("powersave", [False]), ("performance", []), (None, [])])
def test_l_arret_rend_le_mode_du_processeur_d_avant(monkeypatch, tmp_path, prev, calls):
    from bridge import routes_system
    mark, got = tmp_path / ".perf-prev", []
    if prev:
        mark.write_text(prev)
    monkeypatch.setattr(routes_system, "PERF_PREV", str(mark))
    monkeypatch.setattr(routes_system, "apply_perf", lambda on: got.append(on) or (True, ""))
    routes_system.restore_perf()
    assert got == calls and not mark.exists()


def test_reload_garde_la_facon_dont_golem_a_ete_lance():
    """Sans GOLEM_LAUNCH, la croix de la fenêtre n'arrête plus golem après un reload.sh lancé d'un terminal."""
    sh = (ROOT / "provision" / "reload.sh").read_text(encoding="utf-8")
    assert sh.index("export GOLEM_LAUNCH") < sh.index('pkill -f "$BRIDGE_PAT"')


def test_linux_ferme_reaper_puis_l_ecran_virtuel_puis_le_bridge_par_son_pid_sans_enregistrer(linux_stop):
    """Pas d'enregistrement du set sous Linux : SIGTERM n'ouvre aucune boîte, le rig est reconstruit au rappel."""
    import os
    routes_dev, steps, _ = linux_stop
    me = os.getpid()
    routes_dev._linux_full_stop(grace=0)
    assert steps == [("kill", 111), ("kill", 112), "wait-reaper", "engine", ("pkill", "-x", "aseqdump"), "xvfb",
                     "perf", ("kill", me)]


def test_linux_sans_reaper_le_bridge_s_arrete_quand_meme(linux_stop):
    import os
    routes_dev, steps, alive = linux_stop
    alive["reaper"] = []
    routes_dev._linux_full_stop(grace=0)
    assert "wait-reaper" not in steps and steps[-3:] == ["xvfb", "perf", ("kill", os.getpid())]


def test_linux_ne_tue_plus_par_motif():
    """Ni `pkill -f "uvicorn bridge.app"` (le shell qui le cite, les bridges des sondes), ni `pkill -x reaper` (le
    REAPER d'un banc)."""
    import inspect
    from bridge import routes_dev
    code = [ln for ln in inspect.getsource(routes_dev).splitlines() if not ln.lstrip().startswith(("#", "-", "`"))]
    assert not any("pkill" in ln and ("uvicorn" in ln or '"reaper"' in ln) for ln in code)


def test_xvfb_seulement_l_ecran_du_rack(monkeypatch, tmp_path):
    import os
    from bridge import routes_dev
    procs = {"10": [b"Xvfb", b":99", b"-screen", b"0"], "11": [b"/usr/bin/Xvfb", b":98"],
             "12": [b"bash", b"-c", b"Xvfb :99"], "13": [b"/usr/bin/Xvfb", b":99", b"-nolisten", b"tcp"]}
    real_open = open
    monkeypatch.setattr(os, "listdir", lambda p: list(procs) + ["self"] if p == "/proc" else os.listdir(p))

    def fake_open(path, mode="r", *a, **k):
        if isinstance(path, str) and path.startswith("/proc/"):
            return __import__("io").BytesIO(b"\0".join(procs[path.split("/")[2]]) + b"\0")
        return real_open(path, mode, *a, **k)
    monkeypatch.setattr("builtins.open", fake_open)
    killed = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed.append(pid))
    monkeypatch.delenv("GOLEM_XVFB_DISPLAY", raising=False)
    assert routes_dev._stop_xvfb() == 2 and sorted(killed) == [10, 13]
