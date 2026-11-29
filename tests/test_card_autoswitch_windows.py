# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows : golem trouve la carte branchée tout seul (2026-11-29). La Volt débranchée, l'iTwo branchée : le moteur
s'arrêtait sur « carte introuvable » et l'écran disait « Plug it back in » ; une MOTU neuve n'était jamais trouvée à
l'installation (table de deux cartes). La question est posée aux pilotes ASIO (bridge/asio_probe.py --present).
Faux pilotes, faux sous-processus : tourne partout (CI Linux)."""
import json
import subprocess
import sys
import time

import pytest

from bridge import cards, monitors
from provision import desktop

DRIVERS = ["ASIO4ALL v2", "AudioBox ASIO Driver", "MOTU Pro Audio", "Realtek ASIO", "Universal Audio Volt"]


# ── l'installation : le pilote de la carte branchée, même inconnue de la table ──────────────────────────────────────

def test_installation_trouve_une_carte_inconnue_de_la_table():
    probe = lambda drivers: ["MOTU Pro Audio"]                                      # noqa: E731
    assert desktop.select_asio_driver(DRIVERS, [], probe=probe) == ("MOTU Pro Audio", 2)


def test_installation_ne_devine_pas_entre_deux_cartes_branchees():
    probe = lambda drivers: ["MOTU Pro Audio", "AudioBox ASIO Driver"]              # noqa: E731
    assert desktop.select_asio_driver(DRIVERS, [], probe=probe) is None


def test_la_table_connue_passe_avant_la_sonde():
    volt = {"FriendlyName": "Volt 276", "InstanceId": "USB\\VID_2B5A&PID_0023\\X"}
    called = []
    assert desktop.select_asio_driver(DRIVERS, [volt], probe=lambda d: called.append(d) or []) == \
        ("Universal Audio Volt", 4)
    assert called == []                                                             # la sonde n'a pas tourné


def test_la_sonde_ne_demande_jamais_aux_pilotes_generiques(monkeypatch):
    seen = {}

    def run(cmd, **kw):
        seen["names"] = cmd[3:]
        out = "\n".join(json.dumps({"driver": n, "present": n == "MOTU Pro Audio"}) for n in cmd[3:])
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop.subprocess, "run", run)
    assert desktop.present_asio_drivers(DRIVERS) == ["MOTU Pro Audio"]
    assert seen["names"] == ["AudioBox ASIO Driver", "MOTU Pro Audio", "Universal Audio Volt"]   # ni ASIO4ALL, ni Realtek


# ── la sonde du bridge : groupée, gardée en cache, un processus mort = absent ───────────────────────────────────────

@pytest.fixture
def probe_runs(monkeypatch):
    runs = []

    def run(cmd, **kw):
        names = cmd[4:]
        runs.append(list(names))
        out = "\n".join(json.dumps({"driver": n, "present": n in ("AudioBox ASIO Driver",)}) for n in names)
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    monkeypatch.setattr(cards.sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(cards, "_ASIO_PRESENT", {})
    return runs


def test_asio_present_en_un_seul_processus_puis_en_cache(probe_runs):
    names = ["AudioBox ASIO Driver", "Universal Audio Volt"]
    assert cards.asio_present(names, now=100.0) == {"AudioBox ASIO Driver": True, "Universal Audio Volt": False}
    assert cards.asio_present(names, now=110.0) == {"AudioBox ASIO Driver": True, "Universal Audio Volt": False}
    assert probe_runs == [names]                                                    # 10 s plus tard : le cache
    cards.asio_present(names, now=100.0 + cards.ASIO_PRESENT_TTL + 1)
    assert len(probe_runs) == 2


def test_asio_candidates_exclut_le_pilote_tenu_et_les_generiques(probe_runs):
    c = cards.asio_candidates(DRIVERS, exclude=["Universal Audio Volt"])
    assert [x["id"] for x in c] == ["AudioBox ASIO Driver"]
    assert probe_runs == [["AudioBox ASIO Driver", "MOTU Pro Audio"]]


# ── le verdict du moteur : « carte introuvable » au DERNIER démarrage ───────────────────────────────────────────────

def _watch(tmp_path, monkeypatch, lines):
    from bridge import config as C
    monkeypatch.setattr(C, "PRESETS_DIR", str(tmp_path))
    (tmp_path / ".watch.log").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_le_moteur_dit_quelle_carte_il_na_pas_trouvee(tmp_path, monkeypatch):
    _watch(tmp_path, monkeypatch, [
        "2026-11-29 16:10:14 [golem-engine] pilote audio : ASIO (MME, ASIO)",
        "2026-11-29 16:10:14 [golem-engine] ARRÊT : C:\\x\\golem_watch.lua:3619: carte introuvable pour « Universal "
        "Audio Volt » (ce pilote propose : ASIO4ALL v2, AudioBox ASIO Driver)"])
    assert monitors._engine_missing_card() == "Universal Audio Volt"


def test_un_demarrage_reussi_apres_efface_le_verdict(tmp_path, monkeypatch):
    _watch(tmp_path, monkeypatch, [
        "2026-11-29 16:10:14 [golem-engine] ARRÊT : x: carte introuvable pour « Universal Audio Volt » (…)",
        "2026-11-29 16:12:00 [golem-engine] démarré. surveille D:/golem/presets/.command.json"])
    assert monitors._engine_missing_card() is None


# ── la bascule : une seule carte, au démarrage seulement ────────────────────────────────────────────────────────────

@pytest.fixture
def auto(monkeypatch):
    adopted = []
    from bridge import desktop_audio
    monkeypatch.setattr(monitors, "_CARD_AUTO", {"tried": set(), "back": None, "switched": None, "seen_present": False})
    monkeypatch.setattr(desktop_audio, "adopt", lambda d, why="adopt": adopted.append((d, why)) or {"phase": "starting"})
    return adopted


def test_une_seule_carte_branchee_golem_la_prend_une_fois(auto, monkeypatch):
    monkeypatch.setattr(cards, "asio_candidates", lambda drivers, exclude=(): [{"index": 1, "id": "AudioBox ASIO Driver",
                                                                                 "name": "AudioBox ASIO Driver"}])
    c = monitors._win_card_absent("Universal Audio Volt", DRIVERS)
    assert [x["id"] for x in c] == ["AudioBox ASIO Driver"] and auto == [("AudioBox ASIO Driver", "card-auto")]
    monitors._win_card_absent("Universal Audio Volt", DRIVERS)
    assert len(auto) == 1                                                           # jamais deux fois la même bascule
    extras = monitors._win_card_extras("AudioBox ASIO Driver", True)
    assert extras["switched"] == {"from": "Universal Audio Volt", "to": "AudioBox ASIO Driver"}


def test_deux_cartes_branchees_golem_propose(auto, monkeypatch):
    two = [{"index": 1, "id": "AudioBox ASIO Driver", "name": "AudioBox ASIO Driver"},
           {"index": 2, "id": "MOTU Pro Audio", "name": "MOTU Pro Audio"}]
    monkeypatch.setattr(cards, "asio_candidates", lambda drivers, exclude=(): two)
    c = monitors._win_card_absent("Universal Audio Volt", DRIVERS)
    assert len(c) == 2 and auto == []


def test_debranchee_pendant_le_jeu_rien_ne_bascule(auto, monkeypatch):
    # décision du 2026-09-21 : sur scène, une sortie qui change seule de carte est pire qu'un silence qu'on voit
    monkeypatch.setattr(cards, "asio_present", lambda names, now=None: {n: False for n in names})
    monitors._win_card_extras("Universal Audio Volt", True)                        # la carte a joué
    monkeypatch.setattr(cards, "asio_candidates", lambda drivers, exclude=(): [{"index": 1, "id": "AudioBox ASIO Driver",
                                                                                 "name": "AudioBox ASIO Driver"}])
    c = monitors._win_card_absent("Universal Audio Volt", DRIVERS)
    assert len(c) == 1 and auto == []                                              # proposée, pas prise


def test_l_ancienne_carte_revenue_est_proposee(auto, monkeypatch):
    monitors._CARD_AUTO.update(back="Universal Audio Volt")
    monkeypatch.setattr(cards, "asio_present", lambda names, now=None: {n: True for n in names})
    assert monitors._win_card_extras("AudioBox ASIO Driver", True)["back"] == "Universal Audio Volt"
    assert "back" not in monitors._win_card_extras("Universal Audio Volt", True)   # revenue dessus : plus rien
    assert monitors._CARD_AUTO["back"] is None


# ── la bascule relance le Golem Engine (start_apply ne connaît que REAPER) ─────────────────────────────────────────

def test_adopt_relance_le_golem_engine(monkeypatch):
    from bridge import desktop_audio, desktop_midi, engine, engines
    calls = []
    # jamais les vraies prises : follow_card lirait les ports de la machine et réécrirait config/midi-ports.json
    monkeypatch.setattr(desktop_midi, "follow_card", lambda driver=None: {})

    class Eng:
        def restart(self, why="requested"):
            calls.append(why)
    monkeypatch.setattr(desktop_audio, "settings", lambda: {"drivers": DRIVERS, "sample_rate": 48000,
                                                            "sample_rate_use": True, "buffer_size": 256,
                                                            "buffer_size_use": True})

    def fake_apply(body, **kw):
        assert body["driver"] == "AudioBox ASIO Driver"
        desktop_audio._status = {"phase": "done", "error": None}
        return desktop_audio._status
    monkeypatch.setattr(desktop_audio, "start_apply", fake_apply)
    monkeypatch.setattr(engines, "current", lambda: "ardour")
    monkeypatch.setattr(engine, "get", lambda: Eng())
    desktop_audio.adopt("AudioBox ASIO Driver", why="card-auto")
    end = time.time() + 3
    while not calls and time.time() < end:
        time.sleep(0.02)
    assert calls == ["card-auto"]
    with pytest.raises(ValueError):
        desktop_audio.adopt("Nope ASIO")


def test_la_route_adopt_passe_par_adopt(monkeypatch):
    import asyncio
    from bridge import desktop_audio, routes_system
    monkeypatch.setattr(routes_system.sys, "platform", "win32")
    monkeypatch.setattr(desktop_audio, "adopt", lambda d, why="adopt": {"phase": "starting", "d": d})
    r = asyncio.run(routes_system.cards_adopt({"id": "AudioBox ASIO Driver"}))
    assert r == {"ok": True, "card": "AudioBox ASIO Driver", "apply": {"phase": "starting", "d": "AudioBox ASIO Driver"}}


if sys.platform == "win32":
    def test_la_sonde_reelle_repond_par_pilote():
        """Sur une vraie machine Windows : une ligne par pilote, même pour un nom inconnu (sans matériel)."""
        r = subprocess.run([sys.executable, "-m", "bridge.asio_probe", "--present", "Pas De Tel Pilote"],
                           capture_output=True, text=True, timeout=20)
        assert json.loads(r.stdout.strip().splitlines()[-1]) == {
            "driver": "Pas De Tel Pilote", "present": False, "error": "ASIO driver not registered: Pas De Tel Pilote"}


# ── le MIDI : un état périmé ne vaut rien, une prise DIN choisie absente est dite, et suit la carte ──────────────────

def test_etat_midi_perime_et_prise_din_absente(tmp_path, monkeypatch):
    from bridge import config as C, desktop_midi
    monkeypatch.setattr(C, "PRESETS_DIR", str(tmp_path))
    monkeypatch.setattr(monitors.sys, "platform", "win32")
    (tmp_path / ".midi.json").write_text(json.dumps({"ts": "2026-10-24 18:43:55", "ok": True, "issues": []}))
    monkeypatch.setattr(desktop_midi, "din_missing", lambda: [("in", "Volt 276"), ("out", "Volt 276")])
    h = monitors._read_midi_health()
    assert h["ok"] is False and h["ts"] is None
    assert h["issues"] == ["Pedalboard port « Volt 276 » is not plugged in",
                           "Whammy (MIDI OUT) port « Volt 276 » is not plugged in"]
    monkeypatch.setattr(desktop_midi, "din_missing", lambda: [])
    assert monitors._read_midi_health() == {"ok": True, "issues": [], "fix": "", "ts": None}   # le vieux « ok » ignoré


def test_les_prises_din_suivent_la_carte(monkeypatch, tmp_path):
    from bridge import config as C, desktop_midi as M
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    M.set_din_port("in", "Volt 276")
    M.set_din_port("out", "Volt 276")
    monkeypatch.setattr(M, "ports", lambda: {"in": ["AudioBox iTwo MIDI In", "MPK Mini Mk II"],
                                             "out": ["AudioBox iTwo MIDI Out", "MPK Mini Mk II"]})
    monkeypatch.setattr(M, "card_ports", lambda names, driver=None: {"audiobox itwo midi in", "audiobox itwo midi out"})
    assert M.din_missing() == [("in", "Volt 276"), ("out", "Volt 276")]
    assert M.follow_card("AudioBox ASIO Driver") == {"in": "AudioBox iTwo MIDI In", "out": "AudioBox iTwo MIDI Out"}
    assert M.din_port("in") == "AudioBox iTwo MIDI In" and M.din_missing() == []
    M.set_din_port("in", "MPK Mini Mk II")                                          # une prise encore là ne bouge pas
    assert M.follow_card("AudioBox ASIO Driver") == {}


def test_le_tick_de_la_bascule_garde_l_offre_de_retour(auto, monkeypatch):
    # 2026-11-29 : _poll_cards appelle _win_card_extras avec le pilote D'AVANT (absent) dans le tick même de la bascule —
    # `back == driver` effaçait l'offre, et « Use Universal Audio Volt » ne venait jamais quand la Volt revenait
    monkeypatch.setattr(cards, "asio_candidates", lambda drivers, exclude=(): [{"index": 1, "id": "AudioBox ASIO Driver",
                                                                                 "name": "AudioBox ASIO Driver"}])
    monkeypatch.setattr(cards, "asio_present", lambda names, now=None: {n: True for n in names})
    monitors._win_card_absent("Universal Audio Volt", DRIVERS)
    monitors._win_card_extras("Universal Audio Volt", False)                        # le même tick, l'ancien pilote
    assert monitors._CARD_AUTO["back"] == "Universal Audio Volt"
    assert monitors._win_card_extras("AudioBox ASIO Driver", True)["back"] == "Universal Audio Volt"
