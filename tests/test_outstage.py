# SPDX-License-Identifier: GPL-3.0-or-later
"""L'étage de sortie côté bridge (docs/output-stage.md) : le rack par carte et paire, les presets d'usine et les tiens,
les envois post-trim (le clic jamais), le limiteur toujours là, la classe 3, et la charge que le moteur pose — des
paramètres golem-fx déjà normalisés. Aucun moteur, aucun fichier de la machine."""
import json

import pytest

from bridge import mixer, outstage
from bridge.state import state

KEY = "2b5a:0023:1-2"
DEST = {"pair": "1-2", "key": KEY, "label": "OUT 1-2", "role": "Monitors", "console": False}


@pytest.fixture
def sent(monkeypatch, tmp_path):
    monkeypatch.setattr(mixer, "MIXER_FILE", str(tmp_path / "mixer.json"))
    monkeypatch.setitem(mixer._cache, "mtime", None)
    monkeypatch.setattr(state, "tuner", {"on": False})
    monkeypatch.setattr(outstage, "destinations", lambda: [dict(DEST)])
    monkeypatch.setattr(outstage, "is_console", lambda card=None: DEST["console"])
    out = []
    monkeypatch.setattr(mixer.commands, "write_command", lambda cmd: out.append(cmd))
    return out


def _unit(pl, unit, pair="1-2"):
    d = next(d for d in pl["dests"] if d["pair"] == pair)
    return next((u for u in d["inserts"] + d["aux"] if u["unit"] == unit), None)


def test_un_rack_neuf_limiteur_allume_le_reste_eteint(sent):
    r = outstage.rack(KEY)
    assert r["lim"]["on"] and r["lim"]["locked"] and r["lim"]["preset"] == "standard"
    assert not any(r[u]["on"] for u in ("eq", "comp", "reverb", "delay"))
    assert r["eq"]["preset"] == "flat" and not r["eq"]["modified"]


def test_le_limiteur_ne_s_eteint_pas_et_n_a_pas_de_presets_a_soi(sent):
    with pytest.raises(ValueError):
        outstage.set_unit(KEY, "lim", on=False)
    with pytest.raises(ValueError):
        outstage.save_preset("lim", "Mine", {"ceiling": -1})
    assert outstage.my_presets("lim") == []


def test_un_preset_pose_les_valeurs_et_une_retouche_dit_modifie(sent):
    st = outstage.set_unit(KEY, "eq", on=True, preset="small-room")
    assert st["on"] and st["v"]["low_cut"] == "80" and not st["modified"]
    st = outstage.set_unit(KEY, "eq", values={"tilt": 1.3})
    assert st["v"]["tilt"] == 1.5 and st["modified"] and st["preset"] == "small-room"   # arrondi au pas
    # persisté par carte et paire, jamais par morceau
    data = json.load(open(mixer.MIXER_FILE))
    assert data["racks"][KEY]["eq"]["on"] is True


def test_une_valeur_hors_domaine_est_refusee_ou_bornee(sent):
    with pytest.raises(ValueError):
        outstage.set_unit(KEY, "eq", values={"low_cut": "90"})
    with pytest.raises(KeyError):
        outstage.set_unit(KEY, "eq", values={"gain": 3})
    assert outstage.set_unit(KEY, "eq", values={"boom": -30})["v"]["boom"] == -9


def test_tes_presets_se_sauvent_se_renomment_s_effacent(sent):
    p = outstage.save_preset("reverb", "Rehearsal room", {"character": "hall", "decay": 2})
    assert p["id"].startswith("mine:") and outstage.find_preset("reverb", p["id"])["v"]["decay"] == 2
    st = outstage.set_unit(KEY, "reverb", preset=p["id"])
    assert st["preset_name"] == "Rehearsal room" and st["v"]["character"] == "hall"
    outstage.rename_preset("reverb", p["id"], "Cellar")
    assert outstage.my_presets("reverb")[0]["name"] == "Cellar"
    outstage.delete_preset("reverb", p["id"])
    assert outstage.my_presets("reverb") == []
    assert outstage.rack(KEY)["reverb"]["preset"] is None          # l'unité garde ses valeurs, plus de nom


def test_les_envois_le_clic_reste_sec_le_backing_sec_par_defaut(sent):
    assert outstage.sends_of("in1") == {"reverb": -12.0, "delay": -18.0}
    assert outstage.sends_of("backing") == {"reverb": -60.0, "delay": -60.0}
    assert outstage.sends_of("click") == {}
    with pytest.raises(ValueError):
        outstage.set_send("click", "reverb", -10)
    outstage.set_send("backing", "reverb", -15)
    assert outstage.sends_of("backing")["reverb"] == -15.0
    # un trim posé après garde l'envoi, et l'envoi n'est pas dans les niveaux appliqués
    mixer.set_level("backing", db=-4)
    assert mixer.levels()["backing"]["sends"]["reverb"] == -15.0
    assert "sends" not in sent[-1]["levels"]["backing"]
    assert sent[-1]["outstage"]["sends"]["backing"]["reverb"] == -15.0
    assert "click" not in sent[-1]["outstage"]["sends"]


def test_la_charge_porte_des_parametres_golem_fx_normalises(sent):
    outstage.set_unit(KEY, "eq", on=True, preset="small-room")
    pl = sent[-1]["outstage"]
    lim = _unit(pl, "lim")
    assert lim["on"] and lim["plugin"].startswith("VST3: GoleM FX Limiter")
    assert lim["params"]["Lookahead"] == 0.0 and lim["params"]["True Peak"] == 0.0
    assert lim["params"]["Threshold"] == pytest.approx((-1 + 24) / 24)              # −1 dBFS sur −24..0
    eq = _unit(pl, "eq")
    assert eq["params"]["Low Cut"] == pytest.approx((80 - 10) / 490)
    assert eq["params"]["Auto Gain"] == 0.0 and eq["params"]["De-harsh Range"] == 0.0
    assert all(0.0 <= v <= 1.0 for u in pl["dests"][0]["inserts"] + pl["dests"][0]["aux"] for v in u["params"].values())
    rev = _unit(pl, "reverb")
    assert rev["params"]["Kill Dry"] == 1.0 and rev["return_db"] == -8.0
    assert pl["rec_limiter"]["params"]["Threshold"] == pytest.approx(23 / 24)


def test_le_delay_suit_le_tempo_sauf_slap_et_doubler(sent):
    v = outstage.plugin_values("delay", {"time": "1/8.", "pingpong": True})
    assert v["Time"] == 2 and v["Stereo"] == 2 and v["Kill Dry"] is True
    v = outstage.plugin_values("delay", {"time": "slap"})
    assert v["Time"] == 9 and v["Time (free)"] == 95


def test_une_table_classe_3_ne_garde_que_le_garde_fou(sent, monkeypatch):
    monkeypatch.setitem(DEST, "console", True)
    with pytest.raises(ValueError):
        outstage.set_unit(KEY, "reverb", on=True)
    r = outstage.rack(KEY, console=True)
    assert r["lim"]["on"] and not r["eq"]["available"] and not r["reverb"]["on"]
    mixer.push()
    d = sent[-1]["outstage"]["dests"][0]
    assert [u["unit"] for u in d["inserts"]] == ["lim"] and d["aux"] == [] and d["console"]


def test_mute_all_coupe_tout_sans_ecrire_et_dim_baisse_sur_une_table(sent, monkeypatch):
    mixer.set_levels({"click": {"db": -6}})
    outstage.set_live(mute_all=True)
    assert all(v["mute"] for v in mixer.applied_levels().values())
    assert "mute" not in mixer.levels()["click"]
    outstage.set_live(mute_all=False, dim=True)
    assert mixer.applied_levels()["click"]["db"] == -6            # un bus porte le dim : les trims ne bougent pas
    assert sent and True
    mixer.push()
    assert sent[-1]["outstage"]["dests"][0]["dim"] is True
    monkeypatch.setitem(DEST, "console", True)
    assert mixer.applied_levels()["click"]["db"] == -26            # une table : pas de bus, chaque trim baisse
    assert json.load(open(mixer.MIXER_FILE))["levels"]["click"]["db"] == -6.0


def test_la_telemetrie_dit_quand_le_limiteur_travaille_trop(sent, monkeypatch, tmp_path):
    import time
    p = tmp_path / "bus.json"
    monkeypatch.setattr(outstage, "BUS_TELEMETRY", str(p))
    p.write_text(json.dumps({"t": time.time(), "dests": {"1-2": {"gr": 0.4, "gr_max": 1.2, "busy": 0.01}}}))
    assert outstage.telemetry()["1-2"]["warn"] is False
    p.write_text(json.dumps({"t": time.time() + 1, "dests": {"1-2": {"gr": 2, "gr_max": 2.5, "busy": 0.08}}}))
    assert outstage.telemetry()["1-2"]["warn"] is True
    p.write_text(json.dumps({"t": time.time() - 60, "dests": {"1-2": {"gr": 9, "gr_max": 9, "busy": 1}}}))
    assert outstage.telemetry() == {}                                # périmée : le moteur ne l'écrit plus


def test_le_fichier_derive_suit_chaque_push(sent):
    outstage.set_unit(KEY, "delay", on=True, preset="quarter")
    d = json.load(open(outstage.DERIVED_FILE))
    assert _unit(d, "delay")["on"] is True


def test_les_presets_d_usine_sont_valides():
    data = json.load(open(outstage.FACTORY_FILE))
    for unit in outstage.UNITS:
        ids = [p["id"] for p in data[unit]]
        assert len(ids) == len(set(ids)) and outstage.DEFAULT_PRESET[unit] in ids
        for p in data[unit]:
            for k, v in p["v"].items():
                assert outstage.clean_value(unit, k, v) == v, (unit, p["id"], k)
            assert set(p["v"]) == {c["id"] for c in outstage.CONTROLS[unit]}, (unit, p["id"])
            outstage._norm(outstage.CRATES[unit], outstage.plugin_values(unit, p["v"]))


def test_tous_les_parametres_poses_existent_dans_le_manifeste():
    man = outstage._manifest()
    for unit in outstage.UNITS:
        spec = man[outstage.CRATES[unit]]["params"]
        v = outstage._merged_values(unit, {})
        missing = set(outstage.plugin_values(unit, v)) - set(spec)
        assert not missing, (unit, missing)
