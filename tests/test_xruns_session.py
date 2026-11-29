# SPDX-License-Identifier: GPL-3.0-or-later
"""Une fenêtre golem rouverte repart sans les dropouts d'avant (2026-11-29). Fermer la fenêtre (✕) laisse le bridge et
le moteur tourner : le compteur affichait 156 dropouts et « ⚠ 4 » sur Live à la réouverture. Le lanceur annonce une
session neuve (POST /api/system/session-open) ; seuls les dropouts qui suivent comptent. Rien de réel n'est lu."""
import asyncio

import pytest

from bridge import monitors
from bridge.state import state


class Eng:
    def __init__(self):
        self.n = 0

    def xruns(self):
        return self.n


@pytest.fixture
def eng(monkeypatch):
    from bridge import engine
    e = Eng()
    monkeypatch.setattr(engine, "get", lambda: e)
    monkeypatch.setattr(monitors, "_ENGINE_XRUN", {"last": None, "acc": 0})
    monkeypatch.setattr(monitors, "_DESKTOP_XRUN", {"stamp": None, "clock": 0, "count": 0})
    monkeypatch.setattr(monitors, "_XRUN_EVENTS", [])
    monkeypatch.setattr(monitors, "_AUDIO_START", "2026-11-29 19:08:17")
    monkeypatch.setattr(state, "xruns", 0)
    monkeypatch.setattr(state, "xruns_recent", 0)
    monkeypatch.setattr(state, "xruns_last", None)
    return e


def test_une_session_neuve_repart_de_zero_sans_perdre_les_suivants(eng):
    eng.n = 150
    monitors._engine_xruns()                                   # premier relevé : la base
    eng.n = 156
    assert monitors._engine_xruns() == 6
    monitors._XRUN_EVENTS.append((1.0, 6))
    state.xruns, state.xruns_recent, state.xruns_last = 156, 4, 1.0
    monitors.xruns_new_session()
    assert (state.xruns, state.xruns_recent, state.xruns_last) == (0, 0, None)
    assert monitors._XRUN_EVENTS == [] and monitors._AUDIO_START != "2026-11-29 19:08:17"
    assert monitors._engine_xruns() == 0                       # le moteur n'a rien fait depuis : zéro, pas 156
    eng.n = 158
    assert monitors._engine_xruns() == 2                       # les nouveaux, eux, comptent


def test_la_route_annonce_la_session(eng, monkeypatch):
    from bridge import app as _app, routes_system

    async def nothing():
        return None
    monkeypatch.setattr(_app, "_broadcast", nothing)
    state.xruns = 12
    assert asyncio.run(routes_system.session_open()) == {"ok": True}
    assert state.xruns == 0


def test_le_lanceur_windows_annonce_la_session(monkeypatch):
    from provision import desktop
    seen = []

    class R:
        def close(self):
            pass
    monkeypatch.setattr(desktop.urllib.request, "urlopen", lambda req, timeout=None: seen.append(
        (req.full_url, req.get_method())) or R())
    desktop.session_open(8770)
    assert seen == [("http://127.0.0.1:8770/api/system/session-open", "POST")]

    def down(req, timeout=None):
        raise desktop.urllib.error.URLError("refused")
    monkeypatch.setattr(desktop.urllib.request, "urlopen", down)
    desktop.session_open(8770)                                  # bridge absent : jamais fatal


def test_le_lanceur_linux_annonce_la_session():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "provision" / "golem").read_text(encoding="utf-8")
    body = src[src.index("open_shell() {"):src.index("\n}\n", src.index("open_shell() {"))]
    assert "/api/system/session-open" in body and body.index("session-open") < body.index('--app="$u"')
