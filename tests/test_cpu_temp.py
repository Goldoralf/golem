# SPDX-License-Identifier: GPL-3.0-or-later
"""La température du processeur (tuile CPU du Dashboard) : le bon capteur, sur un faux /sys."""
import pytest

from bridge import rigstatus


def _chip(root, n, name, temps):
    d = root / f"hwmon{n}"
    d.mkdir()
    (d / "name").write_text(name + "\n")
    for i, (label, milli) in enumerate(temps, 1):
        (d / f"temp{i}_label").write_text(label + "\n")
        (d / f"temp{i}_input").write_text(f"{milli}\n")


@pytest.mark.parametrize("chip, temps, want", [
    ("k10temp", [("Tctl", 67500), ("Tccd1", 71875)], 67.5),             # le rack : Ryzen 7 7700X
    ("k10temp", [("Tctl", 77000), ("Tdie", 50000)], 50.0),              # Tctl décalé : Tdie fait foi
    ("coretemp", [("Core 0", 64000), ("Package id 0", 71000)], 71.0),
])
def test_le_capteur_du_processeur(monkeypatch, tmp_path, chip, temps, want):
    _chip(tmp_path, 0, "nvme", [("Composite", 80850)])                  # plus chaud, mais ce n'est pas le processeur
    _chip(tmp_path, 1, chip, temps)
    monkeypatch.setattr(rigstatus, "HWMON", str(tmp_path))
    assert rigstatus.temp_c() == want


def test_sans_capteur_les_zones_thermiques(monkeypatch, tmp_path):
    monkeypatch.setattr(rigstatus, "HWMON", str(tmp_path / "absent"))
    assert rigstatus._cpu_sensor() is None
    t = rigstatus.temp_c()
    assert t is None or 1 < t < 150
