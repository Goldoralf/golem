# SPDX-License-Identifier: GPL-3.0-or-later
"""L'étage de sortie sous REAPER (docs/output-stage.md §12-13), joué sous lupa sur le REAPER factice : le bus de la
paire est ARMÉ et porte le send matériel ; le trim d'une source atterrit sur son send VERS LE BUS ; les retours AUX
sont mouillés, armés, et le clic n'y envoie jamais ; une piste de service neuve est reprise au tick ; le limiteur est
toujours actif, la prise a le sien. Ce que ces tests ne prouvent pas : le son, la latence, la charge CPU (§13, au rig)."""
import json

import pytest

from bridge import mixer, outstage
from bridge.state import state
from tests.test_rig_lua import Lab, PATCH, lupa  # noqa: F401  (lupa : importorskip)

KEY = "2b5a:0023:1-2"
DEST = {"pair": "1-2", "key": KEY, "label": "OUT 1-2", "role": "Monitors", "console": False}
GFX = ("gfx-eq", "gfx-comp", "gfx-limiter", "gfx-reverb", "gfx-delay")


@pytest.fixture
def stage(monkeypatch, tmp_path):
    """La charge que le bridge écrirait, réglable : le rack et les niveaux passent par le VRAI outstage."""
    monkeypatch.setattr(mixer, "MIXER_FILE", str(tmp_path / "mixer.json"))
    monkeypatch.setitem(mixer._cache, "mtime", None)
    monkeypatch.setattr(state, "tuner", {"on": False})
    monkeypatch.setattr(outstage, "destinations", lambda: [dict(DEST)])
    monkeypatch.setattr(outstage, "is_console", lambda card=None: DEST["console"])
    sent = []
    monkeypatch.setattr(mixer.commands, "write_command", lambda cmd: sent.append(cmd))
    return sent


def _lab(tmp_path, with_gfx=True):
    lab = Lab(tmp_path / "lab")
    if with_gfx:
        man = outstage._manifest()
        for crate in GFX:
            p = man[crate]
            lab.F.installed[p["reaper"]] = True
            lab.F.specs[p["reaper"]] = lab.L.table_from(
                [lab.L.table_from({"name": k, "min": 0, "max": 1, "def": 0}) for k in p["params"]])
    shutil_copy(lab)
    return lab


def shutil_copy(lab):
    from pathlib import Path
    import shutil
    src = Path(__file__).resolve().parents[1] / "reaper/Scripts/golem_outstage.lua"
    shutil.copy2(src, lab.root / "reaper/Scripts/golem_outstage.lua")


def _write_stage(lab, sent):
    mixer.push()
    cmd = sent[-1]
    (lab.root / "presets/.output-stage.json").write_text(json.dumps({**cmd["outstage"], "levels": cmd["levels"]}))
    return cmd


def _track(lab, name):
    return lab.L.eval('(function(n) for _, t in ipairs(FAKE.tracks) do if t.name == n then return t end end end)')(name)


def _src(lab):
    """La source mixer de la lane du banc (« in<N> ») : l'entrée que le compilateur lui a donnée. Elle vient de la carte
    d'entrées LOCALE (config/inputmaps) — l'entrée 2 sur le rack de dev, l'entrée 1 en CI : un « in2 » écrit en dur
    passait ici et cassait la CI (2026-11-28)."""
    import re
    txt = (lab.root / "reaper/FXChains/ci-engine.rig.json").read_text()
    return "in" + re.search(r'"input":\s*(\d+)', txt).group(1)


def _sends(t):
    return [t.sends[i] for i in range(1, len(t.sends) + 1)]


def _fx(t):
    return [t.fx[i] for i in range(1, len(t.fx) + 1)]


def _service(lab, name):
    lab.L.execute('''
      local idx = reaper.CountTracks(0)
      reaper.InsertTrackAtIndex(idx, false)
      local tr = reaper.GetTrack(0, idx)
      reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "%s", true)
      local hw = reaper.CreateTrackSend(tr, nil)
      reaper.SetTrackSendInfo_Value(tr, 1, hw, "I_DSTCHAN", 0)
    ''' % name)


def test_le_rappel_fait_passer_les_sources_par_le_bus_arme(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    mixer.set_levels({_src(lab): {"db": -6}})
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    bus = _track(lab, "golem Out 1-2")
    assert bus is not None, lab.log()
    assert bus.info.I_RECARM == 1 and bus.info.I_RECMODE == 2 and bus.info.B_MAINSEND == 0
    assert len(bus.hw) == 1 and bus.hw[1].I_DSTCHAN == 0
    tags = [f.cfg.renamed_name for f in _fx(bus)]
    assert tags == ["golem:__os_eq", "golem:__os_comp", "golem:__os_pre", "golem:__os_lim", "golem:__os_post"], tags
    on = {f.cfg.renamed_name: f.enabled for f in _fx(bus)}
    assert on["golem:__os_lim"] is True and on["golem:__os_eq"] is False and on["golem:__os_comp"] is False
    # la lane ne va plus droit à la carte : un send vers le bus, qui porte le trim
    merge = next(t for t in lab.F.tracks.values() if t.name.endswith("#merge"))
    assert len(merge.hw) == 0, lab.log()
    to_bus = [s for s in _sends(merge) if s.dest.name == "golem Out 1-2"]
    assert len(to_bus) == 1 and to_bus[0].D_VOL == pytest.approx(10 ** (-6 / 20)) and to_bus[0].I_MIDIFLAGS == 31
    # les retours AUX existent, armés, éteints par défaut (muets) ; la lane y envoie trim × envoi
    rev = _track(lab, "golem Reverb 1-2")
    assert rev.info.I_RECARM == 1 and rev.info.B_MUTE == 1 and len(rev.hw) == 0
    assert [s.dest.name for s in _sends(rev)] == ["golem Out 1-2"]
    kill = [f for f in _fx(rev)][0]
    to_rev = [s for s in _sends(merge) if s.dest.name == "golem Reverb 1-2"]
    assert len(to_rev) == 1 and to_rev[0].D_VOL == pytest.approx(10 ** (-6 / 20) * 10 ** (-12 / 20))
    assert kill.enabled is False


def test_un_rappel_identique_ne_double_rien(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    names = [t["name"] for t in lab.tracks()]
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    assert [t["name"] for t in lab.tracks()] == names
    merge = next(t for t in lab.F.tracks.values() if t.name.endswith("#merge"))
    assert [s.dest.name for s in _sends(merge)].count("golem Out 1-2") == 1
    bus = _track(lab, "golem Out 1-2")
    assert len(bus.fx) == 5 and len(bus.hw) == 1


def test_mixer_apply_pose_le_trim_sur_le_send_vers_le_bus(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    mixer.set_levels({_src(lab): {"db": -3, "mute": True}})
    cmd = stage[-1]
    lab.run(**cmd)
    merge = next(t for t in lab.F.tracks.values() if t.name.endswith("#merge"))
    b = next(s for s in _sends(merge) if s.dest.name == "golem Out 1-2")
    assert b.D_VOL == pytest.approx(10 ** (-3 / 20)) and b.B_MUTE == 1, lab.log()
    r = next(s for s in _sends(merge) if s.dest.name == "golem Reverb 1-2")
    assert r.B_MUTE == 1                                          # une source coupée ne réverbère pas


def test_allumer_la_reverbe_ouvre_son_retour(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    outstage.set_unit(KEY, "reverb", on=True, preset="hall")
    lab.run(**stage[-1])
    rev = _track(lab, "golem Reverb 1-2")
    fx = _fx(rev)[0]
    assert rev.info.B_MUTE == 0 and fx.enabled is True, lab.log()
    assert rev.info.D_VOL == pytest.approx(10 ** (-10 / 20))     # le retour du preset Hall
    killdry = next(p for p in [fx.params[i] for i in range(1, len(fx.params) + 1)] if p.name == "Kill Dry")
    assert killdry.val == 1                                       # 100 % mouillé : le sec ne passe pas par elle


def test_le_clic_n_envoie_jamais_vers_les_aux_et_une_piste_neuve_est_reprise(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    mixer.set_levels({"click": {"db": 4}})
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    _service(lab, "Click")                                        # le métronome demandé APRÈS le build
    lab.L.execute('OS_T = dofile("%s/reaper/Scripts/golem_outstage.lua")' % str(lab.root).replace("\\", "/"))
    lab.L.execute('OS_T.tick("%s", function() end)' % str(lab.root).replace("\\", "/"))
    click = _track(lab, "Click")
    assert len(click.hw) == 0
    names = [s.dest.name for s in _sends(click)]
    assert names == ["golem Out 1-2"], names
    assert _sends(click)[0].D_VOL == pytest.approx(10 ** (4 / 20))   # son trim, posé par le tick


def test_le_limiteur_ne_s_eteint_pas_et_la_prise_a_le_sien(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _service(lab, "Recording")
    lab.L.execute('''for _, t in ipairs(FAKE.tracks) do if t.name == "Recording" then t.hw = {} end end''')
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    rec = _track(lab, "Recording")
    tags = [f.cfg.renamed_name for f in _fx(rec)]
    assert tags[-1] == "golem:__os_reclim" and _fx(rec)[-1].enabled is True, (tags, lab.log())
    assert not any(s.dest.name.startswith("golem ") for s in _sends(rec))    # Recording n'est pas une source


def test_sans_golem_fx_le_limiteur_retombe_sur_golem_safety(tmp_path, stage):
    lab = _lab(tmp_path, with_gfx=False)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    bus = _track(lab, "golem Out 1-2")
    lim = next(f for f in _fx(bus) if f.cfg.renamed_name == "golem:__os_lim")
    assert "golem_safety" in lim.name and lim.enabled is True, lab.log()
    # le repli d'un BUS ne suit jamais le fondu de rebuild (il couperait clic et backing à chaque rappel), 80 ms
    assert lim.params[3].val == 1 and lim.params[2].val == 80, lab.log()
    assert "repli golem_safety" in lab.log()


def test_une_table_classe_3_ne_garde_que_le_garde_fou(tmp_path, stage, monkeypatch):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    monkeypatch.setitem(DEST, "console", True)
    lab.run(**_write_stage(lab, stage))
    # un geste de mixer n'efface rien (la carte vivante garde des numéros de piste) : l'AUX se tait
    assert _track(lab, "golem Reverb 1-2").info.B_MUTE == 1 and lab.calls("DeleteTrack") == 0
    lab.run(action="rig_recall", preset="ci-engine", scene="A")      # le rebuild, lui, range
    bus = _track(lab, "golem Out 1-2")
    assert [f.cfg.renamed_name for f in _fx(bus)] == ["golem:__os_pre", "golem:__os_lim", "golem:__os_post"], lab.log()
    assert _track(lab, "golem Reverb 1-2") is None and _track(lab, "golem Delay 1-2") is None
    merge = next(t for t in lab.F.tracks.values() if t.name.endswith("#merge"))
    assert [s.dest.name for s in _sends(merge)] == ["golem Out 1-2"]


def test_le_dim_baisse_le_bus_apres_le_limiteur_et_le_mono_passe_au_jsfx(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    outstage.set_live(dim=True, mono=True)
    mixer.push()
    lab.run(**stage[-1])
    bus = _track(lab, "golem Out 1-2")
    assert bus.info.D_VOL == pytest.approx(0.1), lab.log()
    pre = next(f for f in _fx(bus) if f.cfg.renamed_name == "golem:__os_pre")
    assert pre.params[3].val == 1                                 # slider3 « Mono »


def test_sans_fichier_d_etage_rien_ne_change(tmp_path):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    assert _track(lab, "golem Out 1-2") is None
    merge = next(t for t in lab.F.tracks.values() if t.name.endswith("#merge"))
    assert len(merge.hw) == 1


def test_un_geste_de_mixer_ne_charge_jamais_de_plugin(tmp_path, stage):
    """Relecture 2026-11-28 : un VST3 instancié en plein morceau gèle le moteur. Hors rebuild, l'étage ne pose que des
    valeurs ; sans rappel, pas de bus du tout — les sources restent sur la carte jusqu'au prochain rebuild."""
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")      # un bridge d'avant : pas d'étage
    mixer.set_levels({_src(lab): {"db": -3}})
    lab.run(**stage[-1])
    assert lab.calls("TrackFX_AddByName") == 0 and lab.calls("InsertTrackAtIndex") == 0, lab.log()
    assert _track(lab, "golem Out 1-2") is None
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    outstage.set_unit(KEY, "eq", on=True, preset="boomy-room")
    lab.run(**stage[-1])
    assert lab.calls("TrackFX_AddByName") == 0 and lab.calls("DeleteTrack") == 0, lab.log()
    eq = next(f for f in _fx(_track(lab, "golem Out 1-2")) if f.cfg.renamed_name == "golem:__os_eq")
    assert eq.enabled is True
    # rien n'a bougé : le second geste identique ne relit même pas les paramètres
    n = lab.calls("TrackFX_SetParamNormalized")
    lab.run(**stage[-1])
    assert lab.calls("TrackFX_SetParamNormalized") == 0 and n > 0


def test_la_mesure_encadre_le_limiteur_seul(tmp_path, stage):
    lab = _lab(tmp_path)
    lab.compile(PATCH)
    _write_stage(lab, stage)
    lab.run(action="rig_recall", preset="ci-engine", scene="A")
    tags = [f.cfg.renamed_name for f in _fx(_track(lab, "golem Out 1-2"))]
    i = tags.index("golem:__os_lim")
    assert tags[i - 1] == "golem:__os_pre" and tags[i + 1] == "golem:__os_post"
