# SPDX-License-Identifier: GPL-3.0-or-later
"""§4.3 : installer un programme et les modèles de SON catalogue — sans rien connaître du programme."""
import json
import os
import stat
import sys

import pytest

from bridge import separation as S
from bridge import separation_install as SI


def _recipe(tmp_path, monkeypatch, **extra):
    d = tmp_path / "recipes"; d.mkdir()
    r = {"id": "t", "name": "tool", "licence": "MIT", "find": {"names": ["sep-tool"], "paths": []},
         "args": ["{input}", "--m", "{model}", "{outdir}"],
         "fields": [{"token": "{model}", "label": "Model", "required": True}], **extra}
    (d / "t.json").write_text(json.dumps(r))
    monkeypatch.setattr(S, "PROGRAMS_DIR", str(d))
    monkeypatch.setattr(SI, "PROG_DIR", str(tmp_path / "programs"))
    return r


def _fake_tool(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!%s\n%s" % (sys.executable, body))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def test_le_catalogue_est_lu_sans_connaitre_le_programme():
    doc = {"A": {"Model one": {"filename": "one.x", "stems": ["vocals", "other"]},
                 "Model two": {"filename": "two.y", "download_files": ["https://h/two.y", "two.cfg"]}},
           "B": [{"name": "Three", "filename": "three.z"}], "junk": 3}
    got = SI.parse_catalogue(doc)
    assert [(m["name"], m["group"], m["files"]) for m in got] == [
        ("Model one", "A", ["one.x"]), ("Model two", "A", ["two.y", "two.cfg"]), ("Three", "B", ["three.z"])]
    assert got[0]["stems"] == ["vocals", "other"]


def test_le_json_est_trouve_apres_des_lignes_de_journal():
    assert SI._json_in('INFO starting\n{"a": {"filename": "f"}}') == {"a": {"filename": "f"}}


def test_les_variantes_suivent_le_systeme_et_la_carte(monkeypatch):
    r = {"install": {"pip": "p[{variant}]", "variants": [
        {"id": "gpu", "when": "nvidia", "systems": ["linux", "windows"]}, {"id": "cpu"}, {"id": "mac", "systems": ["macos"]}]}}
    monkeypatch.setattr(SI, "_system", lambda: "linux")
    monkeypatch.setattr(SI, "_nvidia", lambda: True)
    assert [v["id"] for v in SI.variants(r)] == ["gpu", "cpu"]
    monkeypatch.setattr(SI, "_nvidia", lambda: False)
    assert [v["id"] for v in SI.variants(r)] == ["cpu"]
    monkeypatch.setattr(SI, "_system", lambda: "macos")
    assert [v["id"] for v in SI.variants(r)] == ["cpu", "mac"]


def test_une_installation_inachevee_ne_compte_pas(tmp_path, monkeypatch):
    r = _recipe(tmp_path, monkeypatch)
    venv = tmp_path / "programs" / "t" / "venv"
    exe = venv / ("Scripts/sep-tool.exe" if os.name == "nt" else "bin/sep-tool")
    _fake_tool(exe, "")
    assert SI.managed_path(r) is None
    (tmp_path / "programs" / "t" / "complete").write_text("{}")
    assert SI.managed_path(r) == str(exe)
    found = S.detect_programs()
    assert found[0]["managed"] is True and found[0]["path"] == str(exe)


def test_un_identifiant_ne_sort_pas_du_dossier():
    with pytest.raises(SI.InstallError):
        SI.home("../x")


@pytest.mark.skipif(os.name == "nt", reason="faux programme en script")
def test_liste_puis_telechargement_par_le_programme(tmp_path, monkeypatch):
    _recipe(tmp_path, monkeypatch, models={"list": ["--list"], "download": ["--get", "{model}", "--dir", "{models_dir}"]})
    tool = _fake_tool(tmp_path / "bin" / "sep-tool", """import json, os, sys
a = sys.argv[1:]
if a == ["--list"]:
    print("log line"); print(json.dumps({"G": {"Nice one": {"filename": "m.bin"}}}))
elif a[0] == "--get":
    open(os.path.join(a[3], a[1]), "w").write("w")
""")
    monkeypatch.setattr(S, "WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setattr(SI, "INSTALL_LOG", str(tmp_path / "work" / "install.log"))
    monkeypatch.setattr(S, "_busy", lambda idle: None)
    mdir = str(tmp_path / "models")
    cat = SI.catalogue("t", program=tool, mdir=mdir)
    assert [(m["name"], m["installed"]) for m in cat["models"]] == [("Nice one", False)]
    with pytest.raises(SI.InstallError):
        SI.download("t", "not-listed.bin", program=tool, mdir=mdir)
    SI.download("t", "m.bin", program=tool, mdir=mdir)
    import time
    for _ in range(100):
        if SI._JOB["phase"] not in ("starting", "download"):
            break
        time.sleep(0.05)
    assert SI._JOB["phase"] == "done"
    assert SI.catalogue("t", program=tool, mdir=mdir)["models"][0]["installed"] is True
    SI.remove_model("t", "m.bin", program=tool, mdir=mdir)
    assert not os.path.exists(os.path.join(mdir, "m.bin"))
