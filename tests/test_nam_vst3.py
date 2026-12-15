# SPDX-License-Identifier: GPL-3.0-or-later
"""Le rattrapage du NAM VST3 sous Windows (provision/nam_vst3.py, 2026-12-10) : demandé seulement quand l'étape
élevée remplacerait la DLL — jamais pour un NAM à jour, inconnu ou absent, jamais hors Windows."""
import hashlib
import json

from provision import nam_vst3


def _machine(tmp_path, dll=b"golem 0.7.15", mark="0.7.15"):
    vst = tmp_path / "common" / "VST3" / "NeuralAmpModeler.vst3"
    (vst / "Contents" / "x86_64-win").mkdir(parents=True)
    (vst / "Contents" / "x86_64-win" / "NeuralAmpModeler.vst3").write_bytes(dll)
    if mark is not None:
        (vst / "golem-nam-version.txt").write_text(mark, encoding="utf-8")
    pins = tmp_path / "pins.json"
    pins.write_text(json.dumps({"nam_golem": {
        "version": "0.8.2",
        "replaces_sha256": hashlib.sha256(b"official 0.7.13").hexdigest(),
        "upgrades_sha256": [hashlib.sha256(b"golem 0.7.15").hexdigest(), hashlib.sha256(b"golem 0.8.0").hexdigest(),
                            hashlib.sha256(b"golem 0.8.1").hexdigest()],
    }}), encoding="utf-8")
    return dict(common=tmp_path / "common", pins_path=pins, platform="win32")


def test_un_build_golem_plus_ancien_est_rattrape(tmp_path):
    assert nam_vst3.needed(**_machine(tmp_path))
    assert nam_vst3.needed(**_machine(tmp_path / "b", dll=b"golem 0.8.1", mark="0.8.1"))


def test_le_0713_officiel_est_rattrape(tmp_path):
    assert nam_vst3.needed(**_machine(tmp_path, dll=b"official 0.7.13", mark=None))


def test_un_nam_a_jour_n_est_pas_redemande(tmp_path):
    assert not nam_vst3.needed(**_machine(tmp_path, dll=b"golem 0.8.2", mark="0.8.2"))


def test_un_nam_inconnu_n_est_jamais_touche(tmp_path):
    assert not nam_vst3.needed(**_machine(tmp_path, dll=b"someone's own build", mark=None))


def test_sans_nam_ni_hors_windows_rien(tmp_path):
    m = _machine(tmp_path)
    assert not nam_vst3.needed(**{**m, "platform": "darwin"})
    assert not nam_vst3.needed(**{**m, "common": tmp_path / "nowhere"})


def test_l_interrupteur_le_coupe(tmp_path, monkeypatch):
    monkeypatch.setenv("GOLEM_NAM_CATCH_UP", "0")
    assert not nam_vst3.needed(**_machine(tmp_path))


def test_l_epingle_reelle_reconnait_les_builds_golem_d_avant():
    p = nam_vst3.pin()
    assert p["version"] == "0.8.2" and len(p["upgrades_sha256"]) == 3 and p["replaces_sha256"]
