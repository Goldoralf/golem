# SPDX-License-Identifier: GPL-3.0-or-later
"""Les instruments clavier d'usine (piano SFZ, e-piano DX7, orgue) voyagent dans l'ÉTAT poussé à
golem.fm, pas en packs (demande golem.fm 2026-09-15) : Library ▸ Keys ▸ Instruments des deux côtés."""

from bridge import rigstatus


def test_keys_instruments_dans_l_etat():
    ki = rigstatus.keys_instruments()
    assert [i["type"] for i in ki] == ["piano", "ep", "organ", "vital"]
    for i in ki[:3]:
        assert i["factory"] is True and i["engine"] in ("sfizz", "dexed", "b3") and isinstance(i["items"], list)
    ep = ki[1]
    assert ep["sounds"] == 32 * ep["count"]


def test_chaque_son_dit_la_valeur_a_ecrire_dans_le_bloc():
    """Audit des claviers du Store (2026-12-21) : l'IA de golem.fm laissait vital.preset / piano.sfz / ep.bank vides
    faute de menu. `choices` donne la valeur exacte du bloc, son par son, et ce qu'il faut pour les distinguer."""
    import os
    from bridge import config as C
    ki = {i["type"]: i for i in rigstatus.keys_instruments()}
    for c in ki["piano"]["choices"]:
        assert c["sfz"].startswith("library/sfz/") and os.path.isfile(os.path.join(C.ROOT, c["sfz"]))
    for c in ki["ep"]["choices"]:
        assert c["bank"].startswith("library/dx7/") and len(c["patches"]) == 32
        assert all("\x00" not in n for n in c["patches"])
    rom = next((c for c in ki["ep"]["choices"] if c["name"] == "rom1a"), None)
    if rom:
        assert rom["patches"][3] == "STRINGS 1"
    v = ki["vital"]
    assert v["count"] == len(v["choices"]) == len(v["items"])
    assert all(set(c) >= {"preset", "name", "author", "style", "pack"} for c in v["choices"])
