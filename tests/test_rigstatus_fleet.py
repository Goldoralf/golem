# SPDX-License-Identifier: GPL-3.0-or-later
"""Ce que golem.fm sait d'un golem appairé par le battement (audit 2026-12-24) : verdict de Health et incidents ouverts
en CODES, état du moteur et dernier rappel refusé, décrochages sur une fenêtre, bridage thermique, énergie, versions
au démarrage et quand elles changent."""
import json
import time

from bridge import rigstatus
from bridge.state import state


def test_la_sante_part_en_codes_sans_texte(monkeypatch):
    from bridge import health, incidents
    monkeypatch.setattr(health, "cached", lambda: {
        "at": 1766600000, "verdict": {"level": "warn", "counts": {"bad": 0, "warn": 1}},
        "facts": [{"id": "engine", "level": "ok", "text": "REAPER · running"},
                  {"id": "perf", "level": "warn", "text": "off — the processor is saving power"}]})
    monkeypatch.setattr(incidents, "items", lambda limit=30: [
        {"id": "i2", "kind": "fact", "code": "midi", "stage": "warn", "state": "open", "opened_at": 1766600000,
         "title": "Pedalboard port « My FCB » is not plugged in", "detail": "chemin /home/x"},
        {"id": "i1", "kind": "fact", "code": "audio", "state": "closed", "opened_at": 1}])
    h = rigstatus.health_state_doc()
    assert h["level"] == "warn" and (h["bad"], h["warn"]) == (0, 1)
    assert h["facts"] == [{"id": "perf", "level": "warn"}]
    assert h["incidents"] == [{"id": "i2", "kind": "fact", "code": "midi", "stage": "warn", "since": "2025-12-24T18:13:20Z"}]
    assert "FCB" not in json.dumps(h) and "saving" not in json.dumps(h)          # aucun texte libre


class _Eng:
    id = "ardour"

    def pid(self):
        return None

    def version(self):
        return "9.9-g13"

    def talking(self):
        return None


def test_le_moteur_et_le_dernier_rappel_refuse(monkeypatch):
    from bridge import diag, engine
    monkeypatch.setattr(engine, "get", lambda: _Eng())
    monkeypatch.setattr(diag, "_read_timeline", lambda *a, **k: [
        {"type": "reaper", "state": "down"}, {"type": "reaper", "state": "down", "why": "requested"},
        {"type": "reaper", "state": "restart"}, {"type": "scene"}])
    monkeypatch.setattr(state, "rig_error", None, raising=False)
    monkeypatch.setattr(state, "rig_error_at", None, raising=False)
    e = rigstatus.engine_state_doc()
    assert (e["id"], e["version"], e["running"], e["talking"]) == ("ardour", "9.9-g13", False, False)
    assert (e["restarts"], e["crashes"]) == (1, 1) and "rig_error" not in e
    monkeypatch.setattr(state, "rig_error", "unknown preset 'mon-son-perso'", raising=False)
    monkeypatch.setattr(state, "rig_error_last", "unknown preset 'mon-son-perso'", raising=False)
    monkeypatch.setattr(state, "rig_error_at", 1766600000, raising=False)
    e = rigstatus.engine_state_doc()
    assert e["rig_error"] == {"code": "unknown-preset", "at": "2025-12-24T18:13:20Z", "active": True}
    assert "mon-son-perso" not in json.dumps(e)
    monkeypatch.setattr(state, "rig_error", None, raising=False)                # un rappel suivant est passé
    assert rigstatus.engine_state_doc()["rig_error"]["active"] is False
    assert rigstatus._rig_error_code("lane amp: KeyError 'x'") == "compile"


def test_les_decrochages_portent_leur_fenetre(monkeypatch):
    from bridge import monitors
    now = time.time()
    monkeypatch.setattr(monitors, "_XRUN_DAY", [(now - 7200, 3), (now - 60, 2)])
    monkeypatch.setattr(monitors, "_XRUN_DAY_FROM", [now - 3 * 3600])
    x = rigstatus.xruns_doc()
    assert x["recent"] == {"count": 2, "window_s": 600, "covered_s": 600}
    assert x["day"]["count"] == 5 and x["day"]["window_s"] == 86400 and 3 * 3600 - 5 <= x["day"]["covered_s"] <= 3 * 3600 + 5
    monitors.xruns_clear()                                                       # l'acquittement de la tuile
    assert rigstatus.xruns_doc()["day"]["count"] == 5                            # ne vide pas la journée


def test_le_bridage_compte_les_nouveaux_evenements(tmp_path, monkeypatch):
    import glob
    for cpu, (core, pkg) in enumerate([(3, 10), (4, 10)]):
        d = tmp_path / f"cpu{cpu}" / "thermal_throttle"
        d.mkdir(parents=True)
        (d / "core_throttle_count").write_text(str(core))
        (d / "package_throttle_count").write_text(str(pkg))
    monkeypatch.setattr(glob, "glob", lambda pat: sorted(str(p) for p in tmp_path.glob("cpu*/thermal_throttle")))
    monkeypatch.setattr(rigstatus, "_THROTTLE_PREV", {})
    assert rigstatus.thermal_doc() == {"core_events": 7, "package_events": 10, "new": None}
    (tmp_path / "cpu0" / "thermal_throttle" / "core_throttle_count").write_text("5")
    assert rigstatus.thermal_doc()["new"] == 2
    monkeypatch.setattr(glob, "glob", lambda pat: [])
    assert rigstatus.thermal_doc() is None                                       # AMD, Windows, macOS : dit null


def test_les_versions_partent_au_demarrage_et_quand_elles_changent(tmp_path, monkeypatch):
    from bridge import config as C
    monkeypatch.setattr(C, "ROOT", str(tmp_path))                                 # rien n'écrit dans le vrai config/
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path / "config"))
    for name in ("health_state_doc", "engine_state_doc", "power_doc", "engine_doc", "health_doc", "controllers_doc",
                 "cards_doc", "inputs_doc", "captures", "keys_instruments"):
        monkeypatch.setattr(rigstatus, name, lambda *a, **k: None)
    v = {"os": "ubuntu 24.04", "components": [{"id": "golem-fx", "installed": True, "version": "0.8.4"}]}
    monkeypatch.setattr(rigstatus, "versions_doc", lambda: v)
    monkeypatch.setattr(rigstatus, "_versions_sent", {"hash": None})
    monkeypatch.setattr(rigstatus, "golem_version", lambda: "v1.9.0")
    monkeypatch.setattr(rigstatus, "reaper_version", lambda: "7.86")
    h = rigstatus._versions_hash(v)
    assert rigstatus.light()["versions"] == v                                     # jamais envoyées : elles partent
    rigstatus._versions_sent.update(hash=h, at=time.time())                         # (ce que fait un push accepté)
    st = rigstatus.light()
    assert "versions" not in st and st["versions_hash"] == h                      # en cadence : le hash seul
    assert rigstatus.light(with_modes=True)["versions"] == v                      # premier battement du boot
    v["components"][0]["version"] = "0.8.5"
    assert rigstatus.light()["versions"]["components"][0]["version"] == "0.8.5"   # un composant mis à jour
