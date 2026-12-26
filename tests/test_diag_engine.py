# SPDX-License-Identifier: GPL-3.0-or-later
"""Ce que golem.fm voit d'un golem (audit 2026-12-24) : la vraie version sans .git, le moteur ACTIF dans les rapports,
le journal du Golem Engine, le journal du bridge hors systemd, l'OS et le CPU sous Windows / macOS."""
import json
import os
import time

from bridge import config as C, diag, rigstatus


def test_la_version_sans_git_est_le_tag_installe(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "ROOT", str(tmp_path))
    assert rigstatus.golem_version() == "dev"                       # ni clone ni marque : dit, pas inventé
    (tmp_path / ".golem-release").write_text(json.dumps({"tag": "v0.7.6", "at": "2026-12-22"}), encoding="utf-8")
    assert rigstatus.golem_version() == "v0.7.6"                    # Windows / macOS : l'installateur l'a noté


class _Eng:
    id, _pid = "ardour", os.getpid()

    def pid(self):
        return self._pid

    def version(self):
        return "9.9-g13"

    def talking(self):
        return True


def test_la_section_engine_dit_le_moteur_actif(monkeypatch):
    from bridge import engine
    monkeypatch.setattr(engine, "get", lambda: _Eng())
    rows = [{"type": "reaper", "state": "restart"}, {"type": "reaper", "state": "up"}, {"type": "scene"}]
    e = diag._pick("engine", diag._section_engine(rows))
    assert e["id"] == "ardour" and e["version"] == "9.9-g13" and e["running"] is True and e["talking"] is True
    assert e["restarts"] == 1 and e.get("uptime_s", 0) >= 0         # hors Linux : inconnu, donc absent (_pick)
    assert "engine" in diag.EVENTS["reaper"]                        # l'événement dit quel moteur est tombé


def test_le_journal_du_golem_engine_part_quand_il_est_actif(tmp_path, monkeypatch):
    from bridge.engine import ardour
    log = tmp_path / "golem-engine.log"
    log.write_text("lilv: instance freed\n", encoding="utf-8")
    monkeypatch.setattr(ardour, "RUN_LOG", str(log))
    monkeypatch.setattr(diag, "_engine_id", lambda: "ardour")
    out, missing = {}, []
    diag._engine_log(out, missing)
    assert "instance freed" in out["engine.log"] and missing == []
    monkeypatch.setattr(diag, "_engine_id", lambda: "reaper")       # REAPER actif : rien, et rien de « manquant »
    out, missing = {}, []
    diag._engine_log(out, missing)
    assert out == {} and missing == []


def test_hors_systemd_le_journal_du_bridge_est_le_plus_recent(tmp_path, monkeypatch):
    start = tmp_path / "golem-bridge.log"
    start.write_text("start.sh\n", encoding="utf-8")
    res = tmp_path / "REAPER"
    (res / "GoleM" / "logs").mkdir(parents=True)
    desk = res / "GoleM" / "logs" / "bridge.log"
    desk.write_text("desktop\n", encoding="utf-8")
    os.utime(start, (time.time() - 600,) * 2)
    monkeypatch.setenv("GOLEM_BRIDGE_LOG", str(start))
    monkeypatch.setattr(diag.C, "reaper_resource_dir", lambda: str(res))
    assert diag._bridge_log_file() == str(desk)
    desk.unlink()
    assert diag._bridge_log_file() == str(start)
    start.unlink()
    assert diag._bridge_log_file() is None


def test_os_et_cpu_sous_windows(monkeypatch):
    monkeypatch.setattr(diag, "_read_text", lambda path: None)      # ni /etc/os-release ni /proc/cpuinfo
    monkeypatch.setattr(diag.sys, "platform", "win32")
    monkeypatch.setattr(diag.platform, "release", lambda: "11")
    monkeypatch.setattr(diag.platform, "version", lambda: "10.0.26100")
    from bridge import serial
    monkeypatch.setattr(serial, "machine", lambda: {"cpu": "AMD Ryzen 5 8500G"})
    p = diag.platform_info()
    assert p["os"] == "windows 11 10.0.26100" and p["cpu_model"] == "AMD Ryzen 5 8500G"
