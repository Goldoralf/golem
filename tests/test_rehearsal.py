# SPDX-License-Identifier: GPL-3.0-or-later
"""La répète (docs/rehearsal.md) : un patch par joueur, cloisonnés ; puis une chanson. Ce que ces tests gardent :
chaque patch sonne dans l'assemblage EXACTEMENT comme seul, scène par scène ; un geste n'atteint jamais un autre joueur ;
changer de scène ne change pas la forme du rig (aucune reconstruction) ; 8 scènes au plus ; un Gig ne joue pas une répète."""
import json
import os
import re

import pytest

from bridge import config as C, modes, patches as P, recall as R, rehearsal as RH, scene_bake, store
from bridge.state import state

IMAP = {"card": "hw:XR18", "inputs": [
    {"ch": "1", "role": "guitar", "nth": 1, "name": "Guitar 1", "person": "ana"},
    {"ch": "2", "role": "guitar", "nth": 2, "name": "Guitar 2", "person": "bob"},
    {"ch": "3", "role": "bass", "nth": 1, "name": "Bass 1"}, {"ch": "4", "role": "voice", "nth": 1, "name": "Voice 1"}],
    "usb": [{"ch": "usb1", "port": 1, "bound": True, "role": "keys", "nth": 1, "name": "Keys 1"}]}
FACTORY = os.path.join(C.ROOT, "library", "factory", "patches")


@pytest.fixture
def rack(tmp_path, monkeypatch):
    (tmp_path / "presets").mkdir()
    (tmp_path / "patches").mkdir()
    monkeypatch.setattr(C, "PRESETS_DIR", str(tmp_path / "presets"))
    monkeypatch.setattr(P, "PATCHES_DIR", str(tmp_path / "patches"))
    for f in os.listdir(FACTORY):
        (tmp_path / "patches" / f).write_bytes(open(os.path.join(FACTORY, f), "rb").read())
    from bridge import compile_rig, inputmap
    monkeypatch.setattr(inputmap, "current", lambda device=None: IMAP)
    monkeypatch.setattr(scene_bake, "_card_outputs", lambda: None)
    for k, v in {"inputmap": IMAP, "preset_id": None, "scene_id": None, "stomps": {}, "mode": {"id": "rehearsal"}, "song": None}.items():
        monkeypatch.setattr(state, k, v, raising=False)
    monkeypatch.setattr(compile_rig, "compile_preset", lambda baked: None)
    sent = []
    monkeypatch.setattr(R, "write_command", sent.append)
    monkeypatch.setattr("bridge.commands.write_command", sent.append)
    monkeypatch.setattr("bridge.app.write_command", sent.append)
    monkeypatch.setattr(R, "rig_is_live", lambda pid: True)
    monkeypatch.setattr(state, "reaper_running", True, raising=False)
    monkeypatch.setattr(R, "_later", lambda *a: None)
    R.invalidate_shape()
    RH._cache.update(key=None, preset=None)
    return sent


def _bare(x, key):
    """Le même baké sans les préfixes de joueur, sans les noms ni l'entrée ni le switch."""
    t = json.dumps(x, sort_keys=True).replace(f'"{key}.', '"')
    drop = ("foot", "name", "input", "out", "in_sel", "_lane_name")       # `out` = le rang de la lane ; la vraie sortie est out_sel

    def walk(v):
        if isinstance(v, dict):
            return {k: walk(y) for k, y in v.items() if k not in drop and not (k == "bypass" and y is False)}
        return [walk(y) for y in v] if isinstance(v, list) else v
    return walk(json.loads(t))


def _flat(v, at=""):
    if isinstance(v, dict):
        return {k2: x2 for k, x in v.items() for k2, x2 in _flat(x, f"{at}/{k}").items()}
    if isinstance(v, list):
        return {k2: x2 for i, x in enumerate(v) for k2, x2 in _flat(x, f"{at}/{i}").items()}
    return {at: v}


ROLE_KEY = {"guitar": "guitar-2", "bass": "bass-1", "voice": "voice-1", "keys": "keys-1", "keys-pads": "keys-1"}


@pytest.mark.parametrize("fn", sorted(f for f in os.listdir(FACTORY) if re.search(r"-(guitar|bass|voice|keys)-", f)))
def test_un_patch_sonne_dans_l_assemblage_comme_seul(rack, fn):
    pid = fn[:-5]
    alone = P.as_preset(P.get_patch(pid), imap=IMAP)
    key = ROLE_KEY[alone["__patch"]["role"]]
    other = {"guitar-1": "factory-guitar-funk-drive"}
    for sc in alone["scenes"]:
        spec = [{"id": "A", "name": "x", "cells": {key: {"scene": sc["id"]}, "guitar-1": {"scene": "A"}}}]
        both = RH.compose({**other, key: pid}, spec, "x", "x", "guitar-1", imap=IMAP)
        want = scene_bake.to_paths_preset(alone, sc["id"], union=True)["paths"]
        got = [p for p in scene_bake.to_paths_preset(both, "A", union=True)["paths"] if str(p["id"]).startswith(key)]
        assert len(got) == len(want)
        for a, b in zip(want, got):
            a, b = _bare(a, key), _bare(b, key)
            a.pop("id"), b.pop("id")
            # un potard au défaut du catalogue peut être écrit en clair dans l'assemblage : même valeur, jamais une autre
            assert _flat(b) == _flat(a), sc["id"]


def _scenes_of(key):
    p = store.load_preset(store.REHEARSAL_ID)
    sc = next(s for s in p["scenes"] if s["id"] == state.scene_id)
    return {k: v for k, v in sc["blocks"].items() if k.startswith(key + ".")}


def _open(*rows):
    RH.start()
    for k, p in rows:
        RH.set_patch(k, p)


def test_changer_ma_scene_ne_touche_personne_et_ne_reconstruit_rien(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"), ("guitar-2", "factory-guitar-pop-chorus"), ("bass-1", "factory-bass-lab"))
    assert state.preset_id == store.REHEARSAL_ID and RH.read()["foot"] == "guitar-1"
    g1, bass = _scenes_of("guitar-1"), _scenes_of("bass-1")
    rack.clear()
    sid = [s["id"] for s in P.as_preset(P.get_patch("factory-guitar-pop-chorus"), IMAP)["scenes"]][1]
    RH.set_scene("guitar-2", sid)
    assert rack[-1]["action"] == "scene_apply"
    assert _scenes_of("guitar-1") == g1 and _scenes_of("bass-1") == bass
    assert RH.read()["players"]["guitar-2"]["scene"] == sid


def test_le_pied_ne_change_que_son_joueur(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"), ("bass-1", "factory-bass-lab"))
    b = RH.board(RH._patch_preset("factory-bass-lab", IMAP), "A")[0]
    RH.set_stomp("bass-1", b["id"], not b["on"])
    bass = _scenes_of("bass-1")
    assert bass["bass-1." + b["id"]] is (not b["on"])
    sid = store.load_preset(store.REHEARSAL_ID)["scenes"][1]["id"]
    assert R.do_recall(None, sid)                       # ce que fait le pédalier
    assert state.scene_id == sid and RH.read()["players"]["guitar-1"]["scene"] == sid
    assert _scenes_of("bass-1") == bass


def test_le_stomp_du_pied_survit_au_geste_d_un_autre(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"), ("bass-1", "factory-bass-lab"))
    from bridge import app
    sw = next(x["sw"] for x in store._foot_summary(store.load_preset(store.REHEARSAL_ID))["switches"] if x["sw"] in range(6, 11) and x["blocks"])
    before = state.stomps.get(sw)
    app._do_stomp(sw, not before)
    RH.set_scene("bass-1", RH._patch_preset("factory-bass-lab", IMAP)["scenes"][-1]["id"])
    live = RH.live_preset(overlay=True)
    bid = next(b["id"] for b in store.all_blocks(live) for b in [b[0]] if b.get("foot") == sw)
    sc = next(s for s in live["scenes"] if s["id"] == state.scene_id)
    assert sc["blocks"][bid] is (not before) and state.stomps[sw] is (not before)


def test_seul_le_joueur_au_pedalier_garde_ses_switches(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"), ("guitar-2", "factory-guitar-pop-chorus"))
    p = store.load_preset(store.REHEARSAL_ID)
    feet = {b["id"].split(".")[0] for b, _ in store.all_blocks(p) if b.get("foot") and "." in str(b.get("id"))}
    assert feet == {"guitar-1"}
    RH.set_foot("guitar-2")
    assert RH.read()["foot"] == "guitar-2" and state.preset_id == store.REHEARSAL_ID


def test_refus_dits(rack, monkeypatch):
    _open(("guitar-1", "factory-guitar-funk-drive"))
    with pytest.raises(RH.Refused, match="guitar patch"):
        RH.set_patch("bass-1", "factory-guitar-pop-chorus")
    before = RH.read()["players"]
    monkeypatch.setattr(R, "emit_sandbox_preset", lambda *a, **k: "capture missing")
    with pytest.raises(RH.Refused, match="capture missing"):
        RH.set_patch("bass-1", "factory-bass-lab")
    assert RH.read()["players"] == before               # le patch refusé ne reste pas
    monkeypatch.setattr(state, "mode", {"id": "gig"})
    assert not modes.players_lead(state.mode) and modes.players_lead({"id": "rehearsal"})
    with pytest.raises(RH.Refused, match="plays a preset"):
        RH.start()


def test_une_chanson_une_scene_par_combinaison(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"), ("bass-1", "factory-bass-lab"))
    RH.edit_section({"op": "add", "name": "Verse", "bars": 8})
    sid = store.load_preset(store.REHEARSAL_ID)["scenes"][1]["id"]
    RH.set_scene("guitar-1", sid)
    RH.edit_section({"op": "add", "name": "Chorus", "bars": 4})
    first = RH.read()["sections"][0]["id"]
    RH.edit_section({"op": "copy", "id": first})
    RH.edit_section({"op": "move", "id": RH.read()["sections"][1]["id"], "by": 1})
    p, secs = RH.song_preset(RH.read(), "Song", "song")
    assert [(s["name"], s["bars"], s["scene"]) for s in secs] == [("Verse", 8, "A"), ("Chorus", 4, "B"), ("Verse", 8, "A")]
    assert [s["id"] for s in p["scenes"]] == ["A", "B"] and not store.duplicate_block_ids(store.migrate_config(p))
    RH.edit_section({"op": "cell", "id": first, "player": "bass-1", "mute": True})
    p, secs = RH.song_preset(RH.read(), "Song", "song")
    assert [s["scene"] for s in secs] == ["A", "B", "C"] and p["scenes"][0]["lanes"]["bass-1"]["mute"] is True
    RH.edit_section({"op": "undo"})
    assert len(RH.combos(RH.read())[0]) == 2


def test_plus_de_huit_sons_refuse(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"))
    src = RH._patch_preset("factory-guitar-funk-drive", IMAP)
    bl = [b["id"] for b in RH.board(src, "A")][:4]
    for i in range(9):
        RH.edit_section({"op": "add", "name": f"S{i}"})
        sid = RH.read()["sections"][-1]["id"]
        for k, b in enumerate(bl):
            RH.edit_section({"op": "cell", "id": sid, "player": "guitar-1", "stomp": b, "on": bool(i >> k & 1)})
    with pytest.raises(RH.Refused, match="a preset holds 8"):
        RH.song_preset(RH.read(), "S", "s")


def test_un_patch_change_apres_coup_marque_la_case(rack):
    _open(("guitar-1", "factory-guitar-funk-drive"))
    RH.edit_section({"op": "add", "name": "Verse"})
    RH.set_patch("guitar-1", "factory-guitar-pop-chorus")
    assert RH.view()["sections"][0]["cells"]["guitar-1"]["check"] is True


def test_un_telephone_ne_touche_que_le_sien(rack):
    k = lambda **d: RH.keys_of_device({"kind": "Phone", **d}, IMAP)
    assert k(person="bob", role="Guitar") == {"guitar-2"} and k(role="Bass") == {"bass-1"}
    assert k(role="Guitar") == set()                    # deux guitaristes nommés : on ne devine pas
    assert k(conductor=True) is None and RH.keys_of_device(None) is None
    assert RH.keys_of_device({"kind": "Tablet"}) is None


@pytest.fixture
def client(rack, monkeypatch):
    from fastapi.testclient import TestClient
    from bridge import app, auth, routes_content
    monkeypatch.setattr(routes_content, "_push_songs_soon", lambda: None)
    monkeypatch.setattr("bridge.golemfm.push_song_links", lambda *a, **k: None, raising=False)
    monkeypatch.setattr("bridge.tones_sync.publish_soon", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(routes_content, "_song_spaces", lambda: {"default_space": None, "spaces": []})
    monkeypatch.setattr(auth, "allowed_http", lambda r: True)
    return TestClient(app.app)


def test_make_it_a_song_cree_le_preset_et_la_chanson(rack, client):
    from bridge import songs
    _open(("guitar-1", "factory-guitar-funk-drive"), ("bass-1", "factory-bass-lab"))
    RH.edit_section({"op": "add", "name": "Verse", "bars": 8})
    RH.set_scene("guitar-1", "B")
    RH.edit_section({"op": "add", "name": "Chorus", "bars": 4})
    assert client.post("/api/rehearsal/song", json={"title": "Night"}).status_code == 400      # cover ou original
    a = client.post("/api/rehearsal/song", json={"title": "Night", "kind": "original"}).json()
    b = client.post("/api/rehearsal/song", json={"title": "Night", "kind": "original"}).json()
    assert a["ok"] and a["preset"] != b["preset"]                                              # jamais remplacé
    p = store.load_preset(a["preset"])
    assert [s["id"] for s in p["scenes"]] == ["A", "B"] and [s["name"] for s in p["scenes"]] == ["Verse", "Chorus"]
    secs = songs.load(a["song"])["sheet"]["arrangement"]["params"]["sections"]
    assert [(s["name"], s["bars"], s["scene"]) for s in secs] == [("Verse", 8, "A"), ("Chorus", 4, "B")]
    assert R.check_preset(p, "B") is None


def test_gig_refuse_une_repete_et_le_telephone_d_un_autre(rack, client, monkeypatch):
    _open(("guitar-1", "factory-guitar-funk-drive"), ("bass-1", "factory-bass-lab"))
    r = client.post("/api/mode", json={"id": "gig"})
    assert r.status_code == 409 and "make this rehearsal a song first" in r.json()["error"]
    from bridge import auth
    monkeypatch.setattr(auth, "device_of", lambda r: {"kind": "Phone", "role": "Bass"})
    assert client.post("/api/rehearsal/player/guitar-1", json={"scene": "B"}).status_code == 403
    assert client.post("/api/rehearsal/section", json={"op": "add", "name": "X"}).status_code == 403
    assert client.post("/api/rehearsal/player/bass-1", json={"scene": "A"}).status_code == 200


# ── §9 : le patch d'UN joueur change, le moteur garde les pistes des autres ───────────────────
def _sigs():
    """Les signatures des pistes de la session, par le vrai compilateur et le vrai plan du Golem Engine."""
    from bridge import compile_rig
    from bridge.engine import ardour, ardour_plan
    p = store.migrate_config(RH.live_preset(overlay=True))
    store.ensure_volume(p)
    plan = ardour_plan.build(compile_rig.plan_preset(scene_bake.to_paths_preset(p, state.scene_id or p["scenes"][0]["id"], union=True)))
    ardour.sign_tracks(plan)
    return {t["name"]: t["sig"] for t in plan["tracks"]}


def test_swapping_one_player_keeps_every_other_track(rack):
    RH.start()
    for key, pid in {"guitar-1": "factory-guitar-jazz-box", "guitar-2": "factory-guitar-funk-drive", "bass-1": "factory-bass-fingers-pocket",
                     "voice-1": "factory-voice-clean-lead"}.items():
        if not P.get_patch(pid):
            role = key.split("-")[0]
            pid = next(x["id"] for x in P.list_patches() if x.get("role") == role)
        RH.set_patch(key, pid)
    foot = RH.read()["foot"]
    mine = lambda k, n: k in n
    a = _sigs()
    assert len(a) >= 4
    for key in ("guitar-2", "bass-1", foot):
        role = key.split("-")[0]
        now = RH.read()["players"][key]["patch"]
        other = next(x["id"] for x in P.list_patches() if x.get("role") == role and x["id"] != now)
        RH.set_patch(key, other)
        b = _sigs()
        assert {n: s for n, s in a.items() if not mine(key, n)} == {n: s for n, s in b.items() if not mine(key, n)}, key
        assert {n: s for n, s in a.items() if mine(key, n)} != {n: s for n, s in b.items() if mine(key, n)}, key
        a = b


def test_scene_and_stomp_never_change_a_signature(rack):
    RH.start()
    RH.set_patch("guitar-1", "factory-guitar-jazz-box")
    RH.set_patch("guitar-2", "factory-guitar-funk-drive")
    a = _sigs()
    v = next(r for r in RH.view()["players"] if r["key"] == "guitar-2")
    for sc in v["scenes"]:
        RH.set_scene("guitar-2", sc["id"])
        assert _sigs() == a, sc
    for b in v["blocks"]:
        RH.set_stomp("guitar-2", b["id"])
        assert _sigs() == a, b["id"]


def test_recall_of_the_rehearsal_asks_for_a_swap_and_others_do_not(rack):
    RH.start()
    RH.set_patch("guitar-1", "factory-guitar-jazz-box")
    RH.set_patch("guitar-2", "factory-guitar-funk-drive")
    assert [c.get("swap") for c in rack if c.get("action") == "rig_recall"] == [True, True]
    rack.clear()
    R.emit_sandbox_preset(store.migrate_config(P.as_preset(P.get_patch("factory-guitar-jazz-box"), imap=IMAP)), "A")
    assert [c.get("swap") for c in rack if c.get("action") == "rig_recall"] == [None]


@pytest.fixture
def swapping(rack, monkeypatch):
    """Deux guitaristes posés, et un moteur qui numérote ses commandes."""
    n = [0]

    def send(cmd):
        rack.append(cmd)
        n[0] += 1
        return n[0]
    monkeypatch.setattr(R, "write_command", send)
    monkeypatch.setitem(R._LAST_EMIT, "swap_seq", 0)
    RH._undo.clear()
    RH.start()
    RH.set_patch("guitar-1", "factory-guitar-jazz-box")
    RH.set_patch("guitar-2", "factory-guitar-funk-drive")
    RH.swap_done(RH._swap_seq())
    yield rack
    RH._undo.clear()


def _patch(key):
    return (RH.read()["players"].get(key) or {}).get("patch")


HERO = next(f[:-5] for f in sorted(os.listdir(FACTORY)) if f.startswith("factory-guitar-") and "hero" in f)


def test_a_patch_the_engine_could_not_load_gives_the_old_one_back(swapping):
    RH.set_patch("guitar-2", HERO)
    why = RH.swap_failed(RH._swap_seq(), "no plugin")
    assert "previous sound is kept" in why and "Guitar 2" in why and RH.view()["error"] == why
    assert _patch("guitar-2") == "factory-guitar-funk-drive" and _patch("guitar-1") == "factory-guitar-jazz-box"


def test_an_unrelated_failure_reverts_nobody(swapping):
    RH.set_patch("guitar-2", HERO)
    RH.swap_done(RH._swap_seq())                               # confirmé : plus rien à défaire
    why = RH.swap_failed(RH._swap_seq() + 5, "sound card gone")
    assert "The last change could not be loaded" in why and _patch("guitar-2") == HERO


def test_two_players_change_and_the_first_fails(swapping):
    RH.set_patch("guitar-1", HERO)
    first = RH._swap_seq()
    RH.set_patch("guitar-2", "factory-guitar-jazz-box")
    second = RH._swap_seq()
    assert "Guitar 1" in RH.swap_failed(first, "boom")
    assert _patch("guitar-1") == "factory-guitar-jazz-box" and _patch("guitar-2") == "factory-guitar-jazz-box"
    RH.swap_failed(second, "boom")                             # son plan portait le patch fautif : il repart dans la reprise
    assert _patch("guitar-2") == "factory-guitar-jazz-box"


def test_one_player_changes_twice_and_both_fail(swapping):
    """Retour au son d'AVANT les deux, pas au premier patch déjà connu pour ne pas se monter."""
    RH.set_patch("guitar-2", HERO)
    first = RH._swap_seq()
    RH.set_patch("guitar-2", "factory-guitar-jazz-box")
    second = RH._swap_seq()
    RH.swap_failed(first, "boom")
    assert _patch("guitar-2") == "factory-guitar-jazz-box"
    RH.swap_failed(second, "boom")
    assert _patch("guitar-2") == "factory-guitar-funk-drive"


def test_only_the_last_failure_is_seen(swapping):
    """Le témoin est un seul fichier : l'échec du premier peut être écrasé par celui du second. Les deux reviennent."""
    RH.set_patch("guitar-1", HERO)
    RH.set_patch("guitar-2", "factory-guitar-jazz-box")
    RH.swap_failed(RH._swap_seq(), "boom")
    assert _patch("guitar-1") == "factory-guitar-jazz-box" and _patch("guitar-2") == "factory-guitar-funk-drive"


def test_the_engine_witness_is_read_once(rack, monkeypatch):
    from bridge import monitors
    f, seen, done = os.path.join(C.PRESETS_DIR, ".swap.json"), [], []
    monkeypatch.setitem(monitors._SWAP, "seq", None)
    monkeypatch.setattr(RH, "swap_failed", lambda seq, why, silent=False: seen.append((seq, why)) or "said")
    monkeypatch.setattr(RH, "swap_done", done.append)

    def write(**d):
        with open(f, "w", encoding="utf-8") as h:
            json.dump(d, h)
    write(seq=4, ok=False, error="old")
    assert monitors._swap_tick() is False and not seen         # celui d'avant le démarrage
    write(seq=5, ok=False, error="boom")
    assert monitors._swap_tick() is True and monitors._swap_tick() is False and seen == [(5, "boom")]
    write(seq=6, ok=True, added=1, kept=3, ms=400, skipped=0)
    assert monitors._swap_tick() is False and done == [6]


def test_knobs_wait_while_strips_are_renumbered(rack, monkeypatch):
    import time
    from bridge.engine.ardour import ArdourEngine
    a, sent = ArdourEngine(), []
    link = type("L", (), {"send": staticmethod(lambda p, v: sent.append((p, v)) or True)})()
    monkeypatch.setattr(ArdourEngine, "link", link)
    f = os.path.join(C.PRESETS_DIR, ".livemap.json")
    with open(f, "w", encoding="utf-8") as h:
        json.dump({"blocks": {}, "hold_ms": 250, "hold_from": 3}, h)
    a.set_track_mute(2, True)                                  # devant les pistes retirées (le looper) : tout de suite
    assert sent.pop() == ("/strip/mute", [2, 1])
    a.set_track_volume(3, 0.2)
    a.set_track_volume(3, 0.6)
    a.set_track_mute(4, True)
    assert sent == []
    time.sleep(0.4)
    assert sent == [("/strip/fader", [3, 0.2]), ("/strip/fader", [3, 0.6]), ("/strip/mute", [4, 1])]
    a.set_track_volume(3, 0.7)
    assert sent[-1] == ("/strip/fader", [3, 0.7])
