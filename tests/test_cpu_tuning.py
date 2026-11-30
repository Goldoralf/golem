# SPDX-License-Identifier: GPL-3.0-or-later
"""Les cœurs éveillés et les fils audio épinglés (bridge/cpu_tuning.py), sur un faux sysfs : la topologie d'un
i9-13900H (6 P-cores à deux fils, 8 E-cores), un /dev/cpu_dma_latency qui est un simple fichier, et des fils dont
l'affinité est simulée — ni la machine ni le moteur qui tourne ne sont touchés."""
import os
import struct

import pytest

from bridge import cpu_tuning as T


@pytest.fixture
def sysfs(tmp_path, monkeypatch):
    cpu = tmp_path / "cpu"
    (cpu).mkdir()
    (cpu / "online").write_text("0-19\n")
    # P-cores 0-11 (paires 0-1, 2-3 … 10-11), E-cores 12-19 (un fil chacun)
    for n in range(20):
        topo = cpu / f"cpu{n}" / "topology"
        topo.mkdir(parents=True)
        sib = f"{n - n % 2}-{n - n % 2 + 1}" if n < 12 else str(n)
        (topo / "thread_siblings_list").write_text(sib + "\n")
    idle = cpu / "cpu0" / "cpuidle"
    for i, (nm, lat) in enumerate((("POLL", 0), ("C1_ACPI", 1), ("C2_ACPI", 127), ("C3_ACPI", 1048))):
        d = idle / f"state{i}"
        d.mkdir(parents=True)
        (d / "name").write_text(nm + "\n")
        (d / "latency").write_text(f"{lat}\n")
        (d / "disable").write_text("0\n")
    pcores = tmp_path / "cpu_core_cpus"
    pcores.write_text("0-11\n")
    dev = tmp_path / "cpu_dma_latency"
    dev.write_bytes(b"")
    monkeypatch.setattr(T, "SYS_CPU", str(cpu))
    monkeypatch.setattr(T, "SYS_PCORES", str(pcores))
    monkeypatch.setattr(T, "DEV", str(dev))
    monkeypatch.setattr(T, "PERF_CFG", str(tmp_path / "perf.json"))
    monkeypatch.setattr(T, "_wake", {"fd": None, "us": None, "error": None})
    monkeypatch.setattr(T, "_pin", {"cpus": None, "pinned": 0, "error": None, "pid": None})
    monkeypatch.setattr(T.sys, "platform", "linux")
    yield tmp_path
    T.wake_release()


def test_un_fil_logique_par_p_core(sysfs):
    assert T.audio_cpus() == [0, 2, 4, 6, 8, 10]                  # jamais deux fils audio sur un même cœur, aucun E-core
    assert T.hybrid()


def test_sans_p_cores_tous_les_coeurs_un_fil_par_coeur(sysfs, monkeypatch):
    monkeypatch.setattr(T, "SYS_PCORES", str(sysfs / "absent"))
    assert T.audio_cpus() == [0, 2, 4, 6, 8, 10, 12, 13, 14, 15, 16, 17, 18, 19]
    assert not T.hybrid()


def test_la_demande_est_tenue_puis_relachee(sysfs):
    st = T.tick(True, None)
    assert st["awake"]["held"] and st["awake"]["us"] == 20
    assert st["awake"]["denied_states"] == ["C2_ACPI", "C3_ACPI"]     # C1 (1 µs) reste permis
    assert struct.unpack("i", (sysfs / "cpu_dma_latency").read_bytes()) == (20,)
    st = T.tick(False, None)                                         # sur batterie, golem arrêté : relâchée
    assert not st["awake"]["held"]


def test_la_valeur_et_l_interrupteur_viennent_de_perf_json(sysfs):
    (sysfs / "perf.json").write_text('{"wake_latency_us": 0}')
    assert T.tick(True, None)["awake"]["us"] == 0
    (sysfs / "perf.json").write_text('{"keep_cores_awake": false}')
    assert not T.tick(True, None)["awake"]["held"]


def test_sans_droit_sur_le_fichier_rien_ne_casse(sysfs, monkeypatch):
    monkeypatch.setattr(T, "DEV", str(sysfs / "absent" / "cpu_dma_latency"))
    st = T.tick(True, None)
    assert not st["awake"]["held"] and not st["awake"]["available"]


@pytest.mark.skipif(not hasattr(os, "SCHED_OTHER"), reason="Linux scheduler: the pinning of real-time threads is Linux only")
def test_seuls_les_fils_temps_reel_du_moteur_sont_epingles(sysfs, monkeypatch):
    task = sysfs / "proc" / "4242" / "task"
    for tid in (4242, 4243, 4244, 4245):
        (task / str(tid)).mkdir(parents=True)
    monkeypatch.setattr(T, "PROC", str(sysfs / "proc"))
    policy = {4242: os.SCHED_OTHER, 4243: os.SCHED_FIFO, 4244: os.SCHED_RR, 4245: os.SCHED_OTHER}
    aff = {t: set(range(20)) for t in policy}
    monkeypatch.setattr(T.os, "sched_getscheduler", lambda t: policy[t])
    monkeypatch.setattr(T.os, "sched_getaffinity", lambda t: aff[t])
    monkeypatch.setattr(T.os, "sched_setaffinity", lambda t, c: aff.__setitem__(t, set(c)))
    assert T.pin_engine(4242) == 2
    assert aff[4243] == aff[4244] == {0, 2, 4, 6, 8, 10}
    assert aff[4242] == aff[4245] == set(range(20))                 # disque, interface : intouchés
    assert T.pin_engine(4242) == 0                                   # déjà en place : rien à refaire
    T.tick(False, 4242)                                              # golem ne veut plus le mode performance
    assert aff[4243] == set(range(20))
