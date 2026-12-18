# SPDX-License-Identifier: GPL-3.0-or-later
"""LE TEMPO PAR SECTION (docs/bars-format.md §6, décision du mainteneur du 2026-12-09) : la carte des mesures donne un tempo
par section, le projet REAPER le suit par des marqueurs posés au chargement de la backing, le décompte prend le tempo
de la première section, un rappel ou une scène ne l'écrase pas, et rien de ce qui est calé en temps ne bouge."""
import json
import re
from pathlib import Path

import pytest

from bridge import arrangement as A
from bridge import bars as B

ROOT = Path(__file__).resolve().parents[1]
BACKING_LUA = (ROOT / "reaper/Scripts/golem_backing.lua").read_text(encoding="utf-8")
PERFREC_LUA = (ROOT / "reaper/Scripts/golem_perfrec.lua").read_text(encoding="utf-8")


def _map(tempos, sections=True, num=4, den=4):
    """Une carte bâtie comme golem.fm la bâtit (source `manual`) : [(mesures, bpm)] par partie, levée exclue."""
    bars, sec, t, n = [], [], 0.0, 1
    for k, (count, bpm) in enumerate(tempos):
        if sections:
            sec.append({"bar": n, "label": f"part {k + 1}"})
        one = num * (4.0 / den) * 60.0 / bpm * 1000.0
        for _ in range(count):
            bars.append({"bar": n, "ms": round(t, 3), "num": num, "den": den, "confirmed": True})
            t += one
            n += 1
    d = {"version": 1, "slug": "s", "rev": "r", "source": "manual", "end_ms": round(t, 3), "bars": bars}
    if sections:
        d["sections"] = sec
    return d


# ── les segments ───────────────────────────────────────────────────────────────────────────────────────────
def test_un_tempo_par_section_et_le_premier_a_zero():
    segs = B.tempo_segments(_map([(4, 90), (8, 120), (4, 90)]))
    assert [s[1] for s in segs] == [90.0, 120.0, 90.0]
    assert segs[0][0] == 0.0
    assert segs[1][0] == pytest.approx(4 * 4 * 60 / 90, abs=1e-3)            # 4 mesures de 4/4 à 90
    assert segs[2][0] == pytest.approx(segs[1][0] + 8 * 4 * 60 / 120, abs=1e-3)


def test_deux_sections_au_meme_tempo_n_en_font_qu_une():
    segs = B.tempo_segments(_map([(4, 100), (4, 100), (4, 140)]))
    assert [s[1] for s in segs] == [100.0, 140.0]


def test_sans_sections_un_seul_tempo_la_moyenne_de_la_chanson():
    segs = B.tempo_segments(_map([(4, 90), (4, 120)], sections=False))
    assert len(segs) == 1 and segs[0][0] == 0.0
    assert 90 < segs[0][1] < 120


def test_le_tempo_compte_en_noires_une_mesure_de_7_8_en_vaut_3_5():
    segs = B.tempo_segments(_map([(4, 140)], num=7, den=8))
    assert segs == [(0.0, 140.0)]


def test_sans_carte_aucun_segment():
    assert B.tempo_segments(None) == [] and B.tempo_segments({"bars": []}) == []


def test_write_tempo_ecrit_une_ligne_par_tempo(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_dir", lambda slug: str(tmp_path))
    monkeypatch.setattr(B, "load", lambda slug: _map([(2, 90), (2, 120)]))
    p = B.write_tempo("s")
    lines = Path(p).read_text().splitlines()
    assert p.endswith(B.TEMPO_FILE) and lines[0] == "0.0000 90.00" and lines[1].endswith(" 120.00")
    monkeypatch.setattr(B, "load", lambda slug: None)
    assert B.write_tempo("s") is None


# ── le décompte ────────────────────────────────────────────────────────────────────────────────────────────
def _preset(count_in=2, bpm=120):
    return {"id": "p", "bpm": bpm, "config": {"arr": {"blocks": [
        {"type": "arrangement", "id": "arr", "params": {"count_in": count_in, "sections": [{"name": "Intro", "bars": 4}]}}]}}}


def test_le_decompte_prend_le_tempo_de_la_premiere_section():
    doc = _map([(4, 90), (8, 120)])
    assert A.count_in_seconds(_preset(), doc) == pytest.approx(2 * 4 * 60 / 90)
    assert A.count_in_seconds(_preset()) == pytest.approx(2 * 4 * 60 / 120)    # sans carte : la fiche


def test_le_moteur_passe_la_carte_au_decompte():
    src = (ROOT / "bridge/arrangement.py").read_text(encoding="utf-8")
    assert "count_in_seconds(preset, self._bars)" in src


# ── le chargement de la backing ────────────────────────────────────────────────────────────────────────────
def test_la_backing_envoie_la_carte_de_tempo(monkeypatch, tmp_path):
    from bridge import backing as BK
    sent = []
    monkeypatch.setattr(BK, "write_command", lambda c: sent.append(c))
    monkeypatch.setattr(BK.golemfm, "is_cached", lambda s: True)
    monkeypatch.setattr(BK.golemfm, "read_meta", lambda s: {})
    monkeypatch.setattr(BK.golemfm, "song_dir", lambda s: str(tmp_path))
    monkeypatch.setattr(BK.golemfm, "local_files", lambda s: None)
    monkeypatch.setattr(BK.golemfm, "stems_of", lambda s: ["drums"])
    monkeypatch.setattr(B, "write_ticks", lambda s: None)
    monkeypatch.setattr(B, "write_tempo", lambda s: str(tmp_path / B.TEMPO_FILE))
    ctl = BK.BackingControl.__new__(BK.BackingControl)
    import threading
    ctl._lock, ctl._slug, ctl._on_change, ctl._mute = threading.Lock(), None, lambda: None, {}
    assert ctl.load("s")["ok"]
    assert sent[-1]["tempo"].endswith(B.TEMPO_FILE)
    monkeypatch.setattr(B, "write_tempo", lambda s: None)
    ctl.load("s")
    assert "tempo" not in sent[-1]                      # sans carte : golem_backing retire celle d'avant


# ── REAPER : ce que les scripts doivent faire (le banc lupa ne joue pas golem_backing) ──────────────────────────
def test_les_stems_sont_en_base_de_temps_temps():
    body = BACKING_LUA.split("local function load_stem", 1)[1].split("\nend", 1)[0]
    assert 'SetMediaItemInfo_Value(item, "C_BEATATTACHMODE", 0)' in body


def test_le_click_du_morceau_ne_depend_plus_du_tempo_projet():
    body = BACKING_LUA.split("local function load_songclick", 1)[1].split("\nend", 1)[0]
    code = "\n".join(l.split("--", 1)[0] for l in body.splitlines())        # sans les commentaires
    assert "MIDI_GetPPQPosFromProjTime" not in code
    # figée au tempo MOYEN de sa création : la source dure alors exactement `last` secondes (relecture 2026-12-09)
    assert "TimeMap2_timeToQN(0, last)" in body and "local k = T / 60.0 * ppqn" in body


def test_la_carte_est_posee_au_chargement_et_retiree_au_dechargement():
    load = BACKING_LUA.split("local function op_load", 1)[1].split("\nend", 1)[0]
    unload = BACKING_LUA.split("local function op_unload", 1)[1].split("\nend", 1)[0]
    assert "load_tempomap(body:match('\"tempo\"" in load
    assert 'clear_tempomap("déchargement")' in unload
    lay = BACKING_LUA.split("local function load_tempomap", 1)[1].split("\nend", 1)[0]
    assert "SetTempoTimeSigMarker(0, -1, sg.t, -1, -1, sg.bpm, 0, 0, false)" in lay
    assert 'SetProjExtState(0, "golem", "tempomap", "1")' in lay
    clear = BACKING_LUA.split("local function clear_tempomap", 1)[1].split("\nend", 1)[0]
    assert '"want_bpm"' in clear and "SetCurrentBPM" in clear      # le tempo du rappel revient


def test_le_midi_d_une_prise_porte_les_changements_de_tempo():
    body = PERFREC_LUA.split("local function write_midi_file", 1)[1].split("\nend\n", 1)[0]
    assert "local snap = rec_tempo" in body and "tempo_meta(tempos[ti].bpm)" in body
    assert "rec_tempo = tempo_snapshot()" in PERFREC_LUA.split("local function op_start", 1)[1].split("\nend", 1)[0]


# ── golem_rig : un rappel ou une scène n'écrase pas la carte ────────────────────────────────────────────────
lupa = pytest.importorskip("lupa")


@pytest.fixture
def lab(tmp_path):
    from tests.test_rig_lua import Lab, PATCH
    lab = Lab(tmp_path)
    lab.compile(PATCH)
    return lab


def _ext(lab, key):
    return lab.L.eval(f'select(2, reaper.GetProjExtState(0, "golem", "{key}"))')


def test_sans_carte_le_rappel_pose_le_tempo(lab):
    lab.run(action="rig_recall", preset="ci-engine", scene="A", bpm=97)
    assert float(lab.F.bpm) == 97 and float(_ext(lab, "want_bpm")) == 97


def test_avec_la_carte_le_rappel_et_la_scene_notent_le_tempo_sans_le_poser(lab):
    lab.run(action="rig_recall", preset="ci-engine", scene="A", bpm=97)
    lab.L.execute('reaper.SetProjExtState(0, "golem", "tempomap", "1"); reaper.SetCurrentBPM(0, 90, false)')
    lab.run(action="scene_apply", preset="ci-engine", scene="A", bpm=133)
    assert float(lab.F.bpm) == 90                         # la carte joue toujours
    assert float(_ext(lab, "want_bpm")) == 133            # rendu au projet quand la carte part
    assert "noté, pas posé" in lab.log()


# ── le looper coupé au changement de tempo (décision du mainteneur, 2026-12-09) ───────────────────────────────────
def test_le_veilleur_coupe_quand_la_lecture_entre_dans_un_autre_tempo():
    from bridge.tempo_watch import TempoWatch
    cuts = []
    tw = TempoWatch(cut=cuts.append, segments_of=lambda s: [(0.0, 90.0), (20.0, 120.0)], clock=lambda: 0)
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 5.0})
    assert cuts == []
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 21.0})      # franchie entre deux lectures
    assert len(cuts) == 1 and "120.0" in cuts[0]
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 22.0})
    assert len(cuts) == 1                                                       # une seule fois par frontière


def test_le_veilleur_s_arme_juste_avant_la_frontiere():
    import time as _t
    from bridge.tempo_watch import TempoWatch
    cuts = []
    tw = TempoWatch(cut=cuts.append, segments_of=lambda s: [(0.0, 90.0), (20.0, 120.0)], clock=lambda: 0)
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 19.9})      # 0,1 s avant
    _t.sleep(0.3)
    assert len(cuts) == 1
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 20.2})
    assert len(cuts) == 1                                                       # le minuteur l'a déjà fait


def test_un_seul_tempo_ou_a_l_arret_rien_n_est_coupe():
    from bridge.tempo_watch import TempoWatch
    cuts = []
    tw = TempoWatch(cut=cuts.append, segments_of=lambda s: [(0.0, 90.0)], clock=lambda: 0)
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 5.0})
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 50.0})
    tw2 = TempoWatch(cut=cuts.append, segments_of=lambda s: [(0.0, 90.0), (20.0, 120.0)], clock=lambda: 0)
    tw2.feed({"present": True, "slug": "s", "playing": False, "pos": 5.0})
    tw2.feed({"present": True, "slug": "s", "playing": False, "pos": 25.0})
    assert cuts == []


def test_cut_playing_arrete_ce_qui_joue_et_efface_une_prise_en_cours():
    from bridge import looper as L
    sent = []
    lc = L.LooperControl(None)
    lc.dispatch = lambda n: sent.append(n) or True
    lc._fb = {0: "play", 1: "dub", 2: "rec", 3: "empty"}
    hit = lc.cut_playing("test")
    assert hit == [0, 1, 2]
    p0, p1, c2 = L.NOTES[0][1], L.NOTES[1][1], L.NOTES[2][2]
    assert sent == [p0, p1, p1, c2]
    assert [lc.slot_state(s) for s in range(4)] == ["stop", "stop", "empty", "empty"]


def test_le_looper_cale_sa_boucle_sur_le_tempo_de_la_section():
    from bridge.tempo_watch import TempoWatch
    tw = TempoWatch(cut=lambda w: None, segments_of=lambda s: [(0.0, 90.0), (20.0, 120.0)], clock=lambda: 0)
    assert tw.bpm_now() is None
    tw.feed({"present": True, "slug": "s", "playing": True, "pos": 25.0})
    assert tw.bpm_now() == 120.0
    one = TempoWatch(cut=lambda w: None, segments_of=lambda s: [(0.0, 90.0)], clock=lambda: 0)
    one.feed({"present": True, "slug": "s", "playing": True, "pos": 5.0})
    assert one.bpm_now() is None                  # un seul tempo : celui du preset reste la règle


# ── le MIDI des prises sous Golem Engine suit la carte (bridge/engine/take_finalize.py) ──────────────────────────
def _smf(events, division=960):
    def vlq(v):
        out = [v & 0x7F]
        while v > 0x7F:
            v >>= 7
            out.append((v & 0x7F) | 0x80)
        return bytes(reversed(out))
    body, last = b"", 0
    for tick, msg in events:
        body += vlq(tick - last) + msg
        last = tick
    body += b"\x00\xff\x2f\x00"
    return (b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big")
            + division.to_bytes(2, "big") + b"MTrk" + len(body).to_bytes(4, "big") + body)


def _tempos(data):
    """Les événements de tempo d'un SMF format 0 : [(tick, µs par noire)] (read_smf saute les méta)."""
    i = 14 + 8
    out, tick, status = [], 0, 0
    def vlq(j):
        v = 0
        while True:
            b = data[j]; j += 1
            v = (v << 7) | (b & 0x7F)
            if not b & 0x80:
                return v, j
    while i < len(data):
        d, i = vlq(i)
        tick += d
        b = data[i]
        if b == 0xFF:
            typ = data[i + 1]
            n, k = vlq(i + 2)
            if typ == 0x51:
                out.append((tick, int.from_bytes(data[k:k + 3], "big")))
            i = k + n
        else:
            if b & 0x80:
                status, i = b, i + 1
            i += 1 if (status & 0xF0) in (0xC0, 0xD0) else 2
    return out


def test_le_midi_d_une_prise_ardour_porte_les_tempos_de_la_chanson(tmp_path):
    from bridge.engine import take_finalize as tf
    seg = tmp_path / "seg.mid"
    # session à 90 BPM (fixe) : une note à 0 et une à 30 s (= 45 noires)
    seg.write_bytes(_smf([(0, b"\x90\x3c\x64"), (100, b"\x80\x3c\x00"), (43200, b"\x90\x3e\x64"), (43300, b"\x80\x3e\x00")]))
    out = tmp_path / "k.mid"
    n = tf.write_midi([{"files": [str(seg)], "pos": 0, "len": 48000 * 40}], 0, 48000, 90.0, str(out),
                      tempo=[[0, 90.0], [48000 * 20, 120.0]])
    assert n == 2
    division, evs = tf.read_smf(out.read_bytes())
    tempos = _tempos(out.read_bytes())
    notes = [t for t, m in evs if (m[0] & 0xF0) == 0x90]
    assert tempos == [(0, 666667), (28800, 500000)]            # 90 puis 120 à la 30e noire (20 s à 90)
    assert notes == [0, 48000]                                  # 30 s = 30 + 20 noires


def test_sans_carte_le_midi_d_une_prise_garde_un_tempo(tmp_path):
    from bridge.engine import take_finalize as tf
    seg = tmp_path / "seg.mid"
    seg.write_bytes(_smf([(0, b"\x90\x3c\x64"), (960, b"\x80\x3c\x00")]))
    out = tmp_path / "k.mid"
    assert tf.write_midi([{"files": [str(seg)], "pos": 0, "len": 48000}], 0, 48000, 100.0, str(out)) == 1
    assert _tempos(out.read_bytes()) == [(0, 600000)]


# ── le veilleur du Golem Engine (golem-engine, golem/engine/golem_watch.lua) : sa carte de tempo, rejouée sous lupa ──
def _engine_watch():
    import os as _os
    p = _os.path.join(_os.environ.get("GOLEM_ENGINE_DIR") or _os.path.expanduser("~/golem-engine"),
                      "golem", "engine", "golem_watch.lua")
    if not _os.path.isfile(p):
        pytest.skip("Golem Engine not built on this machine")
    return open(p, encoding="utf-8").read()


def _songtempo_lua(tmp_path):
    lupa = pytest.importorskip("lupa")
    src = _engine_watch()
    a = src.index("SONGTEMPO = {")
    b = src.index("\nend\n", src.index("local function set_tempo (bpm, song)")) + 5
    c = src.index("SONGTEMPO.push = function")
    d = src.index("local function write_livemap ()")
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
      LOG, MAP, PUSHED, ARP = {}, 120, {}, {}
      function log(s) LOG[#LOG + 1] = s end
      local CLICK_TEMPO = function(b) PUSHED[#PUSHED + 1] = "click " .. b end
      local MIDICLOCK = { tempo = function(b) PUSHED[#PUSHED + 1] = "clock " .. b end }
      local DRUMS_TEMPO = function(b) PUSHED[#PUSHED + 1] = "drums " .. b end
      local STD_TEMPO = nil
      local RIG = { blocks = { arp = { spec = { bpm = "BPM" } }, amp = { spec = {} } } }
      local function set_params(b, e) ARP[#ARP + 1] = e[1].value end
      Session = { nominal_sample_rate = function() return 48000 end }
      Temporal = {
        timepos_t = function(x) return x end, Tempo = function(a) return a end,
        TempoMap = { read = function() return { quarters_per_minute_at = function() return MAP end } end,
                     write_copy = function() return { set_tempo = function(_, t) MAP = t end } end,
                     update = function() end } }
    """ + src[a:b] + "\n" + src[c:d] + "\nST = SONGTEMPO; SET_TEMPO = set_tempo")
    return lua


def test_la_carte_du_moteur_fige_la_tempomap_et_pousse_chaque_section(tmp_path):
    lua = _songtempo_lua(tmp_path)
    tp = tmp_path / ".tempo.txt"
    tp.write_text("21.3 120.0\n0.0 90.0\n53.3 90.0\n")      # dans le désordre : trié
    lua.eval("SET_TEMPO")(100)                                 # le rappel d'avant la chanson
    assert lua.eval("MAP") == 100
    lua.eval("ST.load")(str(tp))
    assert lua.eval("MAP") == 90                               # la TempoMap au tempo de la 1re section, AVANT les stems
    lua.eval("SET_TEMPO")(140)                                 # une scène pendant la chanson : notée, pas posée
    assert lua.eval("MAP") == 90 and lua.eval("ST.want") == 140
    lua.execute("PUSHED = {}; ARP = {}")
    lua.eval("ST.follow")(10.0)
    assert list(lua.eval("PUSHED").values()) == []             # même section : rien
    lua.eval("ST.follow")(21.4)
    assert list(lua.eval("PUSHED").values()) == ["click 120.0", "clock 120.0", "drums 120.0"]
    assert list(lua.eval("ARP").values()) == [120.0]           # l'arpégiateur aussi, les autres blocs non
    assert lua.eval("MAP") == 90                               # la TempoMap ne bouge pas en pleine chanson
    samples = lua.eval("ST.samples")()
    assert [list(x.values()) for x in samples.values()] == [[0, 90.0], [1022400, 120.0], [2558400, 90.0]]
    lua.eval("ST.clear")("déchargement")
    assert lua.eval("MAP") == 140 and lua.eval("ST.segs") is None   # le tempo voulu revient
    assert lua.eval("ST.samples")() is None


def test_une_chanson_sans_carte_rend_le_tempo_voulu(tmp_path):
    lua = _songtempo_lua(tmp_path)
    tp = tmp_path / ".tempo.txt"
    tp.write_text("0.0 90.0\n")
    lua.eval("SET_TEMPO")(100)
    lua.eval("ST.load")(str(tp))
    assert lua.eval("MAP") == 90
    lua.eval("ST.load")(None)                                  # la chanson suivante n'a pas de carte
    assert lua.eval("MAP") == 100 and lua.eval("ST.segs") is None


def test_sans_tempo_voulu_la_fin_de_la_chanson_rend_le_tempo_de_la_session(tmp_path):
    lua = _songtempo_lua(tmp_path)
    tp = tmp_path / ".tempo.txt"
    tp.write_text("0.0 90.0\n20.0 120.0\n")
    lua.eval("ST.load")(str(tp))                               # aucun rappel avec un bpm avant : pas de tempo voulu
    lua.eval("ST.follow")(25.0)
    lua.execute("PUSHED = {}")
    lua.eval("ST.clear")("déchargement")
    assert list(lua.eval("PUSHED").values()) == ["click 90.0", "clock 90.0", "drums 90.0"]   # plus rien à 120


def test_le_moteur_pose_les_temps_du_morceau_dans_le_click(tmp_path):
    lupa = pytest.importorskip("lupa")
    src = _engine_watch()
    a = src.index("CLICK.SONG0, CLICK.SONG_MAX")
    b = src.index("\nend\n", src.index("CLICK.song_write = function ()")) + 5
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
      SHM, LOG, APPLIED = {}, {}, 0
      function log(s) LOG[#LOG + 1] = s end
      local CLICK_TEMPO = function() APPLIED = APPLIED + 1 end
      Session = { nominal_sample_rate = function() return 48000 end }
      local shm = { atomic_set_int = function(_, i, v) SHM[i] = v end, atomic_get_int = function(_, i) return SHM[i] or 0 end }
      local lp = { isnil = function() return false end, shmem = function() return shm end }
      NPARAM = 10
      local pl = { to_luaproc = function() return lp end, parameter_count = function() return NPARAM end }
      PROC = { to_insert = function() return { plugin = function() return pl end } end }
      CLICK = { proc = nil, bpm = 120 }
    """ + src[a:b])
    tk = tmp_path / ".ticks.txt"
    tk.write_text("-200 0\n100 0\n500 1\n1000 0\n1500 0\n2000 1\n")
    lua.eval("CLICK.song_load")(str(tk))
    assert lua.eval("CLICK.song_n") == 0                       # pas encore de click : retenus, pas posés
    lua.execute("CLICK.proc = PROC; CLICK.song_write()")
    shm = lua.eval("SHM")
    assert lua.eval("CLICK.song_n") == 5 and shm[3] == 5 and shm[2] == 2
    got = [(shm[8 + 2 * i], shm[9 + 2 * i]) for i in range(5)]
    # la levée négative est sautée ; un temps avant le premier « 1 » = index inconnu (99)
    assert got == [(4800, 99), (24000, 0), (48000, 1), (72000, 2), (96000, 0)]
    assert lua.eval("APPLIED") == 1                            # `Song` suit le nombre de temps posés
    lua.eval("CLICK.song_load")(None)
    assert lua.eval("CLICK.song_n") == 0 and lua.eval("SHM")[3] == 0
    lua.execute("NPARAM = 9; SHM = {}")                         # un click d'avant : sa mémoire n'a pas la place
    lua.eval("CLICK.song_load")(str(tk))
    assert lua.eval("CLICK.song_n") == 0 and len(list(lua.eval("SHM").keys())) == 0


def test_la_backing_du_moteur_branche_la_carte_et_le_click():
    src = _engine_watch()
    load = src[src.index("local function backing_load (c)"):src.index("local function backing_cmd (c)")]
    assert load.index("SONGTEMPO.load") < load.index("place_audio_file")      # la TempoMap AVANT les stems
    assert "CLICK.song_load" in load
    unload = src[src.index('elseif op == "unload" then'):src.index('elseif op == "seek" then')]
    assert "SONGTEMPO.clear" in unload and "CLICK.song_load (nil)" in unload
    tick = src[src.index("local function backing_tick ()"):src.index("BACKING_TAKE = function")]
    assert "SONGTEMPO.follow (pos)" in tick and "songclick = CLICK.song_n" in tick
    assert "tempo = REC.tempo" in src
    assert "parameter_count () < 10" in src                    # un click de session périmé est remplacé
