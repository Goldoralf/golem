"""Index des DI : les références d'usine (index.json, versionné) + celles que CE golem a enregistrées
(index.local.json, jamais versionné). Le local ne remplace jamais une référence d'usine du même id."""
import json

import bridge.preview as PV


def _write(d, name, refs):
    (d / name).write_text(json.dumps({"refs": refs}))


def test_l_index_local_s_ajoute_sans_ecraser_l_usine(tmp_path, monkeypatch):
    monkeypatch.setattr(PV.C, "DI_REFS_DIR", str(tmp_path))
    _write(tmp_path, "index.json", {"guitar/clean": {"file": "guitar/clean.wav", "name": "usine"}})
    _write(tmp_path, "index.local.json", {"drums/funk-di": {"file": "drums/funk-di.flac"},
                                          "guitar/clean": {"file": "pirate.wav", "name": "local"}})
    idx = PV._di_index()
    assert idx["drums/funk-di"]["file"] == "drums/funk-di.flac"
    assert idx["guitar/clean"]["name"] == "usine"


def test_sans_index_local_rien_ne_change(tmp_path, monkeypatch):
    monkeypatch.setattr(PV.C, "DI_REFS_DIR", str(tmp_path))
    _write(tmp_path, "index.json", {"guitar/clean": {"file": "guitar/clean.wav"}})
    assert list(PV._di_index()) == ["guitar/clean"]


def test_un_index_local_illisible_est_ignore(tmp_path, monkeypatch):
    monkeypatch.setattr(PV.C, "DI_REFS_DIR", str(tmp_path))
    _write(tmp_path, "index.json", {"guitar/clean": {"file": "guitar/clean.wav"}})
    (tmp_path / "index.local.json").write_text("{pas du json")
    assert list(PV._di_index()) == ["guitar/clean"]
