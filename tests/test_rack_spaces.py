# SPDX-License-Identifier: GPL-3.0-or-later
"""Un rack partagé (docs/shared-rack.md §5.2) : le rack REVÉRIFIE ce que golem.fm a mis en file — un groupe rattaché ne
touche jamais aux prises, chansons, setlists ou presets d'un autre, et rien ne change sur le rack d'un seul compte."""
import pytest

from bridge import rack_spaces as RS

OWNER_BAND, KIDS = "b_owner", "b_kids"
DOC = {"band": {"id": OWNER_BAND}, "bands": [
    {"id": "u_me", "kind": "personal", "people": [{"id": "me"}]},
    {"id": OWNER_BAND, "kind": "band", "people": [{"id": "me"}, {"id": "bass"}]},
    {"id": KIDS, "kind": "band", "attached": True, "attached_by": "Bass", "people": [{"id": "kid1"}, {"id": "kid2"}]}]}
TAKES = {"t-owner": OWNER_BAND, "t-none": None, "t-kids": KIDS, "t-kids2": KIDS}


@pytest.fixture(autouse=True)
def world(monkeypatch):
    monkeypatch.setattr(RS, "take_bands", lambda: dict(TAKES))
    songs = {"rs:owner": OWNER_BAND, "rs:kids": KIDS}
    monkeypatch.setattr(RS, "song_exists", lambda sid: sid in songs)
    monkeypatch.setattr(RS, "song_band", lambda sid: songs.get(sid))
    monkeypatch.setattr(RS, "setlist_band", lambda sid: {"covers": (True, None), "kids-set": (True, KIDS)}.get(sid, (False, None)))
    monkeypatch.setattr(RS, "preset_band", lambda pid: {"kidsound": KIDS}.get(pid))
    monkeypatch.setattr(RS, "patch_band", lambda pid: None)


def gate(action, doc=DOC, **kw):
    return RS.gate({"id": 1, "action": action, **kw}, doc=doc)


def refused(action, doc=DOC, **kw):
    with pytest.raises(RS.Refused) as e:
        gate(action, doc=doc, **kw)
    return str(e.value)


def test_un_rack_d_un_seul_compte_ne_change_pas():
    solo = {"band": {"id": OWNER_BAND}, "bands": [{"id": OWNER_BAND, "people": []}]}
    j = gate("take-upload", doc=solo)
    assert "takes" not in j                                   # « tout ce qui est tagué », comme avant
    assert gate("preset-delete", doc=solo, by_owner=True)
    assert gate("take-tag", doc=solo, takes=[{"uid": "t-kids", "band": OWNER_BAND}])


def test_un_espace_inconnu_du_rack_est_refuse():
    assert "not served" in refused("take-upload", space="b_stranger")


def test_ce_qui_touche_tout_le_rack_est_au_proprietaire_seul():
    for a in ("recorder-set", "factory-reset", "preset-delete", "fetch-backup", "rig-status", "kit-pad-set"):
        assert "only its owner" in refused(a, space=KIDS, by_owner=False), a
        assert "only its owner" in refused(a, by_owner=False), a
    assert gate("recorder-set", by_owner=True)


def test_monter_tout_ne_monte_que_les_prises_de_l_espace():
    assert gate("take-upload", space=KIDS)["takes"] == ["t-kids", "t-kids2"]
    assert gate("take-upload")["takes"] == ["t-owner"]        # le propriétaire : jamais celles des enfants
    assert gate("take-cut", space=KIDS)["takes"] == ["t-kids", "t-kids2"]


def test_une_prise_nommee_d_un_autre_groupe_est_refusee():
    assert "does not belong" in refused("take-upload", space=KIDS, takes=["t-owner"])
    assert "does not belong" in refused("take-upload", space=KIDS, takes=["t-none"])    # sans groupe = au propriétaire
    assert "does not belong" in refused("take-source-release", takes=["t-kids"])
    assert "does not belong" in refused("upload-di", space=KIDS, uid="t-owner")
    assert "does not belong" in refused("take-recut", parent="t-kids")
    assert gate("upload-di", space=KIDS, uid="t-kids")
    assert "cannot send a DI" in refused("upload-di", space=KIDS, uid="t-kids", band=OWNER_BAND)


def test_retaguer_ne_tire_jamais_une_prise_d_un_groupe_vers_l_autre():
    assert gate("take-tag", space=KIDS, takes=[{"uid": "t-none", "band": KIDS}])          # une prise sans groupe
    assert "does not belong" in refused("take-tag", space=KIDS, takes=[{"uid": "t-owner", "band": KIDS}])
    assert "cannot move" in refused("take-tag", takes=[{"uid": "t-owner", "band": KIDS}])
    assert "does not belong" in refused("take-tag", takes=[{"uid": "t-kids", "band": OWNER_BAND}])
    assert "untag" in refused("take-tag", space=KIDS, takes=[{"uid": "t-kids", "band": None}])


def test_chansons_et_setlists_restent_a_leur_groupe():
    assert gate("song-load", space=KIDS, id="rs:kids")
    assert "does not belong" in refused("song-load", space=KIDS, id="rs:owner")
    assert "does not belong" in refused("golem-upload", id="rs:kids")
    assert "cannot push songs" in refused("song-push", space=KIDS, band=OWNER_BAND, songs=[])
    assert "does not belong" in refused("song-push", space=KIDS, songs=[{"id": "rs:owner"}])
    assert gate("setlist-push", space=KIDS, setlist={"id": "kids-set"})
    assert gate("setlist-push", space=KIDS, setlist={"id": "new-one"})                    # neuve : elle sera à eux
    assert "does not belong" in refused("setlist-push", space=KIDS, setlist={"id": "covers"})
    assert "does not belong" in refused("setlist-push", setlist={"id": "kids-set"})


def test_di_record_pour_une_personne_du_groupe_qui_joue():
    kids_now = {**DOC, "band": {"id": KIDS}}
    assert gate("di-record", doc=kids_now, space=KIDS, person="kid1")
    assert "not in this band" in refused("di-record", doc=kids_now, space=KIDS, person="bass")
    assert "for a person" in refused("di-record", doc=kids_now, space=KIDS, in_key="1")
    assert "another band" in refused("di-record", space=KIDS, person="kid1")             # le propriétaire joue
    assert "another band" in refused("di-record", doc=kids_now, in_key="1")              # les enfants jouent


def test_un_mode_et_une_apparence_restent_au_groupe():
    assert "records for that band only" in refused("mode-set", space=KIDS, mode="kids", band=OWNER_BAND)
    assert "from afar" in refused("mode-set", mode="rehearsal", band=KIDS)
    assert "does not belong" in refused("set-appearance", preset="kidsound")
    assert gate("set-appearance", space=KIDS, preset="kidsound")
    assert "another band is playing" in refused("inputmap-set", space=KIDS, card="hw:X")       # le propriétaire joue
    assert "another band is playing" in refused("inputmap-set", doc={**DOC, "band": {"id": KIDS}}, card="hw:X")
    assert gate("inputmap-set", doc={**DOC, "band": {"id": KIDS}}, space=KIDS, card="hw:X")
    assert gate("inputmap-set", card="hw:X")


def test_remplacer_et_graver_le_groupe():
    assert RS.acting_band({"space": KIDS}, DOC) == KIDS
    assert RS.acting_band({"space": OWNER_BAND}, DOC) is None
    assert RS.may_replace(KIDS, {"space": KIDS}, DOC)
    assert not RS.may_replace(None, {"space": KIDS}, DOC)
    assert not RS.may_replace(KIDS, {}, DOC)
    assert RS.may_replace(OWNER_BAND, {}, DOC)
    assert RS.band_for_new({**DOC, "band": {"id": KIDS}}) == KIDS
    assert RS.band_for_new(DOC) is None


# ── §6 un groupe détaché ────────────────────────────────────────────────────────────────────────────────────────
def test_le_groupe_detache_qui_jouait_ne_retombe_pas_chez_le_proprietaire():
    from bridge import roster
    cache = {**DOC, "band": {"id": KIDS}}
    payload = {"bands": [b for b in DOC["bands"] if b["id"] != KIDS], "default": OWNER_BAND}
    d, rep = roster.reconcile(payload, cache)
    assert d["band"] is None and rep["fallback"] == "detached"
    d, rep = roster.reconcile(payload, {**DOC, "band": {"id": OWNER_BAND}})
    assert d["band"]["id"] == OWNER_BAND                                # le propriétaire jouait : rien ne bouge


def test_un_groupe_rattache_garde_son_drapeau_dans_le_cache():
    from bridge import roster
    d, _ = roster.reconcile({"bands": DOC["bands"]}, {"band": {"id": OWNER_BAND}})
    kids = next(b for b in d["bands"] if b["id"] == KIDS)
    assert kids["attached"] is True and kids["attached_by"] == "Bass"
    assert "attached" not in next(b for b in d["bands"] if b["id"] == OWNER_BAND)


def test_detacher_retire_ses_chansons_setlists_telephones_et_photos(monkeypatch, tmp_path):
    from bridge import auth, roster, setlists, songs, takes
    removed = {"sl": [], "song": [], "dev": []}
    monkeypatch.setattr(setlists, "list_all", lambda: [{"id": "kids-set", "band": KIDS}, {"id": "covers"}])
    monkeypatch.setattr(setlists, "remove", lambda sid: removed["sl"].append(sid) or {"ok": True})
    monkeypatch.setattr(songs, "list_all", lambda: [{"id": "rs:kids", "band": KIDS}, {"id": "rs:owner", "band": OWNER_BAND}])
    monkeypatch.setattr(songs, "delete", lambda sid: removed["song"].append(sid) or True)
    monkeypatch.setattr(auth, "list_devices", lambda: {"devices": [{"id": "d1", "person": "kid1"}, {"id": "d2", "person": "bass"}]})
    monkeypatch.setattr(auth, "remove", lambda did: removed["dev"].append(did) or True)
    av = tmp_path / "kid1.jpg"; av.write_bytes(b"x")
    monkeypatch.setattr(roster, "avatar_file", lambda pid: str(av) if pid == "kid1" else None)
    monkeypatch.setattr(takes, "index", lambda: [{"uid": "t1", "band": KIDS, "upload": {"state": "pending"}},
                                                 {"uid": "t2", "band": KIDS, "upload": {"state": "done"}}])
    after = {"bands": [b for b in DOC["bands"] if b["id"] != KIDS]}
    rep = RS.on_detached({KIDS}, DOC, after)[KIDS]
    assert removed == {"sl": ["kids-set"], "song": ["rs:kids"], "dev": ["d1"]}      # jamais ceux du propriétaire
    assert rep["pending_takes"] == 1 and rep["avatars"] == 1 and not av.exists()
    assert after["detached"][0]["id"] == KIDS and after["detached"][0]["pending_takes"] == 1


# ── §3 ce qui suit le groupe ────────────────────────────────────────────────────────────────────────────────────
def test_basculer_garde_le_drapeau_rattache(monkeypatch, tmp_path):
    """Une bascule réécrit `bands[]` : sans `attached`, le groupe des enfants passait pour celui du propriétaire."""
    import json
    from bridge import inputmap, roster
    f = tmp_path / ".band.json"
    f.write_text(json.dumps(DOC))
    monkeypatch.setattr(roster, "FILE", str(f))
    monkeypatch.setattr(inputmap, "current", lambda device=None: {"card": "hw:X"})
    ok, _ = roster.set_current(KIDS)
    assert ok
    d = json.load(open(f))
    kids = next(b for b in d["bands"] if b["id"] == KIDS)
    assert kids["attached"] is True and kids["attached_by"] == "Bass"
    assert RS.is_attached(KIDS, d)


def test_un_groupe_rattache_a_sa_carte_d_entrees(monkeypatch, tmp_path):
    import json
    from bridge import inputmap
    monkeypatch.setattr(inputmap, "INPUTMAPS_DIR", str(tmp_path))
    monkeypatch.setattr(inputmap, "_card_device", lambda: "hw:V276")
    band = {"now": None}
    monkeypatch.setattr(inputmap, "_attached_band", lambda: band["now"])
    room = {"card": "hw:V276", "inputs": [{"ch": "1", "role": "guitar", "person": "me"}, {"ch": "2", "role": "voice"}]}
    (tmp_path / "hw-V276.json").write_text(json.dumps(room))
    assert inputmap._load()["inputs"][0]["person"] == "me"                       # le propriétaire : la carte de la salle
    band["now"] = KIDS
    kids = inputmap._load()
    assert kids["inputs"][0] == {"ch": "1", "role": "guitar"}                     # les rôles, jamais la personne
    assert (tmp_path / f"hw-V276@{KIDS}.json").exists()
    kids["inputs"][1]["role"] = "bass"
    inputmap._save(kids)
    band["now"] = None
    assert inputmap._load()["inputs"][1]["role"] == "voice"                       # la salle n'a pas bougé


def test_les_ecrans_montrent_le_groupe_qui_joue():
    solo = {"band": {"id": OWNER_BAND}, "bands": [{"id": OWNER_BAND}]}
    assert RS.visible(KIDS, solo) and RS.visible(None, solo)                      # sans rattachement : tout
    assert RS.visible(None, DOC) and RS.visible(OWNER_BAND, DOC) and RS.visible("u_me", DOC)
    assert not RS.visible(KIDS, DOC)
    kids_now = {**DOC, "band": {"id": KIDS}}
    assert RS.visible(KIDS, kids_now) and not RS.visible(None, kids_now) and not RS.visible(OWNER_BAND, kids_now)
    assert not RS.visible(KIDS, {**DOC, "band": None})                            # « aucun » = côté propriétaire
