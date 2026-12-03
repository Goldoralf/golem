# SPDX-License-Identifier: GPL-3.0-or-later
"""Les bibliothèques du store sur le rack (docs/store-libraries.md, lots 2 à 6). Ce que ces tests gardent : les couches
d'une pièce se rangent par niveau MESURÉ et pas par le numéro du nom ; un kit fait de fichiers sort en General MIDI, une
pièce inconnue sur une note libre et dite ; grooves et samples arrivent sans jamais écraser ceux de l'utilisateur ; une
réinstallation repart de zéro ; la corbeille n'efface que sur un `trashed` explicite ; rien ne remonte par la synchro ni
par un preset partagé ; la prise nomme la licence."""
import json
import os
import struct

import pytest

from bridge import config as C
from bridge import grooves, kits, routes_content, store_lib


def _wav(path, n=64):
    data = b"\x01\x00" * n
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
                + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)


def _smf():
    trk = bytes([0x00, 0x99, 36, 100, 0x60, 0x89, 36, 0, 0x00, 0xFF, 0x2F, 0x00])
    return b"MThd" + struct.pack(">IHHH", 6, 0, 1, 96) + b"MTrk" + struct.pack(">I", len(trk)) + trk


@pytest.fixture
def rack(tmp_path, monkeypatch):
    r = tmp_path / "rack"
    for d in ("library/kits", "library/grooves", "library/sfz", "library/sample-sets", "assets/samples"):
        (r / d).mkdir(parents=True)
    monkeypatch.setattr(C, "ROOT", str(r))
    monkeypatch.setattr(kits, "KITS_DIR", str(r / "library/kits"))
    monkeypatch.setattr(kits, "SAMPLES_DIR", str(r / "assets/samples"))
    monkeypatch.setattr(grooves, "GROOVES_DIR", str(r / "library/grooves"))
    monkeypatch.setattr(grooves, "_META", str(r / "library/grooves/index.json"))
    monkeypatch.setattr(grooves, "ORIG_DIR", str(r / "library/grooves/.orig"))
    monkeypatch.setattr(routes_content, "_SS_DIR", str(r / "library/sample-sets"))
    monkeypatch.setattr(store_lib, "REG", str(r / "library/.store.json"))
    monkeypatch.setattr(store_lib, "SFZ_ROOT", str(r / "library/sfz"))
    monkeypatch.setattr(kits, "_sync_soon", lambda *a, **k: None)
    monkeypatch.setattr(grooves, "_sync_soon", lambda *a, **k: None)
    return r


# ── les noms ─────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name, want", [
    ("Snare_Rim_v3_rr2.wav", ("snare rim", 3, 2)),
    ("Kick_v1.wav", ("kick", 1, None)),
    ("HiHat Open_pp.wav", ("hihat open", 2, None)),
    ("Snare_03.wav", ("snare", None, 3)),
    ("Tom 2.wav", ("tom 2", None, None)),             # le chiffre NOMME le tom : pas un round robin
    ("Crash_1_hard.wav", ("crash 1", 7, None)),
])
def test_un_nom_dit_sa_piece_sa_couche_et_son_round_robin(name, want):
    assert store_lib.parse_name(name) == want


def test_les_couches_se_rangent_par_niveau_mesure_pas_par_le_numero(monkeypatch, tmp_path):
    # ce pack-là met la couche la plus FORTE en v1
    peaks = {"Kick_v1.wav": -1.0, "Kick_v2.wav": -9.0, "Kick_v3.wav": -20.0}
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: peaks.get(os.path.basename(p)))
    plan = store_lib.plan_kit([{"path": str(tmp_path / n), "name": n} for n in peaks])
    [g] = plan["groups"]
    assert g["element"] == "kick"
    assert [os.path.basename(ps[0]) for ps in g["layers"]] == ["Kick_v3.wav", "Kick_v2.wav", "Kick_v1.wav"]


def test_sans_mesure_l_ordre_du_nom_et_le_creat_eur_gagne_sur_la_devinette(monkeypatch, tmp_path):
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: None)
    files = [{"path": str(tmp_path / n), "name": n} for n in ("Boom_v2.wav", "Boom_v1.wav")]
    files += [{"path": str(tmp_path / "Thing.wav"), "name": "Thing.wav", "piece": "snare"}]
    plan = store_lib.plan_kit(files)
    boom = next(g for g in plan["groups"] if g["base"] == "boom")
    assert boom["element"] is None and plan["unknown"] == ["boom"]                 # jamais deviné
    assert [os.path.basename(ps[0]) for ps in boom["layers"]] == ["Boom_v1.wav", "Boom_v2.wav"]
    assert next(g for g in plan["groups"] if g["base"] == "thing")["element"] == "snare"


# ── l'installation ───────────────────────────────────────────────────────────────────────────────────────────
def _pack(tmp_path, extra_assets=()):
    src = tmp_path / "blobs"
    src.mkdir(exist_ok=True)
    files = {"k1": "Kick_v1.wav", "k2": "Kick_v2.wav", "s1": "Snare_rr1.wav", "s2": "Snare_rr2.wav", "w": "Weird.wav"}
    for sha, fn in files.items():
        _wav(src / sha)
    (src / "g1").write_bytes(_smf())
    _wav(src / "o1")
    (src / "d1").write_bytes(b"x")
    assets = [{"sha256": sha, "filename": fn, "path": f"Dusty Kit/{fn}", "nature": "kit"} for sha, fn in files.items()]
    assets += [{"sha256": "g1", "filename": "Groove 1.mid", "path": "Grooves/Groove 1.mid", "nature": "groove",
                "use": "loop", "bpm": 92, "bars": 2},
               {"sha256": "o1", "filename": "Hit.wav", "path": "One shots/Hit.wav", "nature": "oneshot"},
               {"sha256": "d1", "filename": "Demo.mp3", "nature": "demo"},
               {"sha256": "m1", "filename": "Keys.mid", "nature": "midi"}, *extra_assets]
    pack = {"uid": "local:store-lib-dusty", "kind": "sampleset", "title": "Dusty", "creator": "maker",
            "extra": {"store": {"license": "play-record", "kit_hint": "Dusty Kit"}}, "assets": assets}

    def download(sha, dest):
        with open(src / sha, "rb") as f, open(dest, "wb") as g:
            g.write(f.read())
    return pack, download


def test_un_pack_devient_un_kit_gm_un_groove_et_des_samples(rack, tmp_path, monkeypatch):
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: {"Kick_v1.wav": -3.0, "Kick_v2.wav": -12.0}.get(os.path.basename(p), -6.0))
    pack, dl = _pack(tmp_path)
    ack = store_lib.install(pack["uid"], pack, dl)

    [k] = ack["kits"]
    assert k["id"] == "drums-store-dusty-dusty-kit" and k["layers"] == 2 and k["unrecognised"] == ["weird"]
    kit = json.loads((rack / "library/kits/drums-store-dusty-dusty-kit.json").read_text())
    assert kit["engine"] == "sfz" and kit["sfz"] == "library/sfz/store-dusty-dusty-kit/kit.sfz"
    assert kit["notes"]["kick"] == 36 and kit["notes"]["snare"] == 38 and kit["store"]["license"] == "play-record"
    assert kit["imported"]["from"] == "store:local:store-lib-dusty" and "weird" in kit["notes_note"]
    sfz = (rack / "library/sfz/store-dusty-dusty-kit/kit.sfz").read_text()
    # le kick tient ses deux cases GM ; la couche douce (v2, mesurée -12 dB) en bas des vélocités
    assert "<group> key=36 lovel=1 hivel=63\n<region> sample=Kick_v2.wav" in sfz
    assert "<group> key=35 lovel=64 hivel=127\n<region> sample=Kick_v1.wav" in sfz
    assert "seq_length=2" in sfz and "seq_position=2" in sfz
    assert kits.is_imported(kit) and not kits.is_factory(kit)

    [g] = ack["grooves"]
    assert g["id"] == "dusty-groove-1"
    meta = json.loads((rack / "library/grooves/index.json").read_text())["dusty-groove-1"]
    assert meta["use"] == "loop" and meta["kit"] == "drums-store-dusty-dusty-kit" and meta["tempo"] == 92

    assert ack["samples"] == 1 and (rack / "assets/samples/store/dusty/Hit.wav").is_file()
    ss = json.loads((rack / "library/sample-sets/store-dusty.json").read_text())
    assert ss["origin"] == "store" and ss["samples"] == [{"file": "assets/samples/store/dusty/Hit.wav", "name": "Hit"}]
    assert {s["file"] for s in ack["skipped"]} == {"Demo.mp3", "Keys.mid"}

    reg = store_lib.installed()["local:store-lib-dusty"]
    assert reg["kits"] == ["drums-store-dusty-dusty-kit"] and reg["grooves"] == ["dusty-groove-1"]
    assert not (rack / "library/.import/store-dusty").exists()                    # le dossier de passage est parti


def test_reinstaller_repart_de_zero_et_la_corbeille_efface_tout(rack, tmp_path, monkeypatch):
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    pack, dl = _pack(tmp_path)
    store_lib.install(pack["uid"], pack, dl)
    ack = store_lib.install(pack["uid"], pack, dl)                                 # même ids, rien en double
    assert [k["id"] for k in ack["kits"]] == ["drums-store-dusty-dusty-kit"] and ack["grooves"][0]["id"] == "dusty-groove-1"

    # un pack ABSENT du manifeste ne touche à rien ; seul `trashed` efface
    assert store_lib.reconcile({"packs": []}) == []
    assert store_lib.reconcile({"packs": [{"uid": pack["uid"], "trashed": False}]}) == []
    assert (rack / "library/kits/drums-store-dusty-dusty-kit.json").is_file()
    assert store_lib.reconcile({"packs": [{"uid": pack["uid"], "trashed": True}]}) == [pack["uid"]]
    assert not (rack / "library/kits/drums-store-dusty-dusty-kit.json").exists()
    assert not (rack / "library/sfz/store-dusty-dusty-kit").exists()
    assert not (rack / "library/grooves/dusty-groove-1.mid").exists()
    assert not (rack / "assets/samples/store/dusty").exists()
    assert not (rack / "library/sample-sets/store-dusty.json").exists()
    assert store_lib.installed() == {}


def test_la_corbeille_attend_la_fin_de_la_prise(rack, tmp_path, monkeypatch):
    from bridge.state import state
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    pack, dl = _pack(tmp_path)
    store_lib.install(pack["uid"], pack, dl)
    monkeypatch.setattr(state, "perf", {"recording": True}, raising=False)
    assert store_lib.remove(pack["uid"]) == {"ok": False, "reason": "rec"}
    assert (rack / "library/kits/drums-store-dusty-dusty-kit.json").is_file()


def test_un_groove_de_l_utilisateur_n_est_jamais_ecrase(rack, tmp_path, monkeypatch):
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    mine = rack / "library/grooves/dusty-groove-1.mid"
    mine.write_bytes(b"MThd mine")
    pack, dl = _pack(tmp_path)
    ack = store_lib.install(pack["uid"], pack, dl)
    assert ack["grooves"] == [] and mine.read_bytes() == b"MThd mine"
    assert any("already exists" in s["reason"] for s in ack["skipped"])


def test_un_chemin_qui_sort_du_pack_reste_dedans(rack, tmp_path, monkeypatch):
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    pack, dl = _pack(tmp_path, extra_assets=[{"sha256": "o1", "filename": "../../evil.wav",
                                              "path": "../../../evil.wav", "nature": "oneshot"}])
    store_lib.install(pack["uid"], pack, dl)
    assert not (tmp_path / "evil.wav").exists() and not (rack.parent / "evil.wav").exists()
    assert (rack / "assets/samples/store/dusty/evil.wav").is_file()


def test_le_job_install_construit_et_refuse_pendant_une_prise(rack, tmp_path, monkeypatch):
    from bridge import tones_jobs
    from bridge.state import state
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    pack, dl = _pack(tmp_path)
    monkeypatch.setattr(tones_jobs, "_req", lambda *a, **k: (200, {"packs": [pack]}))
    monkeypatch.setattr(tones_jobs, "_download_raw", dl)
    monkeypatch.setattr(state, "perf", {"recording": True}, raising=False)
    with pytest.raises(RuntimeError, match="take is recording"):
        tones_jobs._install(pack["uid"])
    monkeypatch.setattr(state, "perf", {}, raising=False)
    r = tones_jobs._install(pack["uid"])
    assert r["kits"][0]["id"] == "drums-store-dusty-dusty-kit" and "store library" in r["_log"]


# ── ce qui remonte, ce qui se partage, ce que la prise dit ─────────────────────────────────────────────────────
def test_rien_du_store_ne_remonte_et_le_rig_manifest_nomme_le_pack(rack, tmp_path, monkeypatch):
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    pack, dl = _pack(tmp_path)
    store_lib.install(pack["uid"], pack, dl)
    packs = [{"uid": "local:kit-drums-store-dusty-dusty-kit", "assets": [{"sha256": "a"}]},
             {"uid": "local:groove-dusty-groove-1", "assets": [{"sha256": "b"}]},
             {"uid": "local:kit-pads-house", "assets": [{"sha256": "c"}]}]
    blobs = {"a": 1, "b": 2, "c": 3}
    out, n = store_lib.filter_packs(packs, blobs)
    assert [p["uid"] for p in out] == ["local:kit-pads-house"] and n == 2 and blobs == {"c": 3}
    assert store_lib.rig_entries() == [{"pack": pack["uid"], "kits": ["drums-store-dusty-dusty-kit"],
                                        "grooves": ["dusty-groove-1"], "samples": 1}]


def test_la_prise_nomme_les_sons_du_store_du_preset(rack, tmp_path, monkeypatch):
    from bridge import store
    monkeypatch.setattr(store_lib, "_peak_db", lambda p: -6.0)
    pack, dl = _pack(tmp_path)
    store_lib.install(pack["uid"], pack, dl)
    presets = {"p1": {"lanes": [{"blocks": [{"type": "drumkit", "params": {"kit": "drums-black-pearl"}}]}],
                      "scenes": [{"params": {"b1": {"kit": "drums-store-dusty-dusty-kit"}}}]},
               "p2": {"blocks": [{"type": "drums", "params": {"patterns": ["library/grooves/dusty-groove-1.mid"]}}]}}
    monkeypatch.setattr(store, "load_preset", lambda pid: presets.get(pid))
    tag = {"pack": pack["uid"], "license": "play-record"}
    assert store_lib.take_content(["p1", "p2", None]) == [
        {"kind": "groove", "id": "dusty-groove-1", "store": tag},
        {"kind": "kit", "id": "drums-store-dusty-dusty-kit", "store": tag}]
    assert store_lib.take_content(["nothing"]) == []
