# SPDX-License-Identifier: GPL-3.0-or-later
"""L'instrument PRÉCIS d'une entrée (2026-12-01, bridge/instruments.py) : un NOM (« Trumpet 1 ») posé sur une
entrée de la carte, pré-rempli depuis le roster de golem.fm, gelé dans la prise. Le rôle de l'entrée et sa clé
(rôle, nth) ne bougent jamais : c'est elle qui lie les lanes. Tout s'écrit dans tmp_path, jamais dans config/."""

import json

import pytest

from bridge import config as C, inputmap, instruments

LIST = {"version": 3, "families": [
    {"id": "brass", "label": "Brass", "role": "line", "instruments": [
        {"id": "trumpet", "label": "Trumpet", "role": "line", "tier": "core"},
        {"id": "flugelhorn", "label": "Flugelhorn", "role": "line", "tier": "long"},
        {"id": "trombone", "label": "Trombone", "role": "line", "tier": "core"}]},
    {"id": "bowed", "label": "Bowed strings", "role": "line", "instruments": [
        {"id": "electric-violin", "label": "Electric violin", "role": "guitar", "tier": "core"},
        {"id": "double-bass", "label": "Double bass", "role": "bass", "tier": "core"}]},
]}


@pytest.fixture
def rack(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(inputmap, "INPUTMAPS_DIR", str(tmp_path / "maps"))
    monkeypatch.setattr(inputmap, "_card_device", lambda: "hw:V276")
    monkeypatch.setattr(inputmap, "usb_ports", lambda: [])
    monkeypatch.setattr(instruments, "REMOTE_FILE", str(tmp_path / "instruments.remote.json"))
    json.dump({"people": [
        {"id": "p_one", "name": "Player One", "roles": ["line"],
         "instruments": [{"id": "electric-violin", "family": "bowed", "role": "guitar"},
                         {"id": "trumpet", "family": "brass", "role": "line"}]},
        {"id": "p_two", "name": "Player Two", "roles": ["voice"]}]}, open(tmp_path / ".band.json", "w"))
    inputmap.set_role("input", "1", "guitar", "hw:V276")
    inputmap.set_role("input", "2", "line", "hw:V276")
    return tmp_path


def _in(ch):
    return next(i for i in inputmap.current()["inputs"] if i["ch"] == ch)


def _served(rack):
    json.dump(LIST, open(rack / "instruments.remote.json", "w"))


def test_la_personne_pre_remplit_l_instrument_de_son_role(rack):
    _served(rack)
    inputmap.set_person("2", "p_one")
    e = _in("2")
    assert e["instrument"] == "trumpet" and e["instrument_label"] == "Trumpet"
    assert e["title"] == "Trumpet 1" and e["name"] == "Line 1"          # la clé de liaison ne bouge pas
    inputmap.set_person("1", "p_one")
    assert _in("1")["title"] == "Electric violin 1"                     # son instrument de rôle guitar


def test_un_pre_remplissage_suit_la_personne_un_choix_a_la_main_reste(rack):
    _served(rack)
    inputmap.set_person("2", "p_one")
    inputmap.set_person("2", "p_two")                                   # rien de rôle line chez elle
    assert "instrument" not in _in("2") and _in("2")["title"] == "Line 1"
    inputmap.set_instrument("2", "trombone")
    inputmap.set_person("2", "p_one")
    assert _in("2")["instrument"] == "trombone"                         # choisi à la main : jamais remplacé


def test_aucun_choisi_a_la_main_n_est_pas_re_pre_rempli(rack):
    _served(rack)
    inputmap.set_person("2", "p_one")
    inputmap.set_instrument("2", None)
    inputmap.set_role("input", "2", "line")                             # même rôle : rien ne revient
    assert "instrument" not in _in("2")


def test_changer_le_role_efface_l_instrument(rack):
    _served(rack)
    inputmap.set_instrument("2", "trumpet")
    inputmap.set_role("input", "2", "voice")
    assert "instrument" not in _in("2") and _in("2")["title"] == "Voice 1"


def test_une_trompette_sur_une_entree_voice_est_permise(rack):
    _served(rack)
    inputmap.set_role("input", "2", "voice")
    inputmap.set_instrument("2", "trumpet")
    assert _in("2")["role"] == "voice" and _in("2")["title"] == "Trumpet 1"


def test_refus(rack):
    _served(rack)
    with pytest.raises(ValueError):
        inputmap.set_instrument("2", "kazoo-9000")                       # pas dans la liste reçue
    with pytest.raises(ValueError):
        inputmap.set_instrument("usb1", "trumpet")
    inputmap.set_role("input", "2", "none")
    with pytest.raises(ValueError):
        inputmap.set_instrument("2", "trumpet")


def test_sans_liste_recue_le_roster_suffit(rack):
    inputmap.set_person("2", "p_one")                                   # aucune liste golem.fm sur ce rack
    assert _in("2")["title"] == "Trumpet 1"                             # libellé tiré de l'id
    assert [c["id"] for c in instruments.for_role("line", {"instruments": [{"id": "trumpet", "role": "line"}]})] == ["trumpet"]


def test_choix_proposes_les_siens_d_abord_puis_core(rack):
    _served(rack)
    person = json.load(open(rack / ".band.json"))["people"][0]
    ids = [c["id"] for c in instruments.for_role("line", person)]
    assert ids == ["trumpet", "trombone", "flugelhorn"]
    assert [c["id"] for c in instruments.for_role("bass")] == ["double-bass"]


def test_le_libelle_de_la_prise_prefere_l_instrument(rack):
    from bridge.routes_content import _labels
    man = {"roles": {"2": "Line"}, "played": {"2": {"id": "trumpet", "label": "Trumpet"}}}
    assert _labels(["DI-Sandbox-Input-2.wav"], man)["DI-Sandbox-Input-2.wav"] == "Trumpet DI"
    assert _labels(["DI-Sandbox-Input-2.wav"], {"roles": {"2": "Line"}})["DI-Sandbox-Input-2.wav"] == "Line DI"
