# SPDX-License-Identifier: GPL-3.0-or-later
"""Lot 1 de docs/store-libraries.md : un pack de Library que le rack ne sait pas encore poser (`sampleset` du store,
`groovepack`, `beat`) est refusé AVANT tout téléchargement et n'entre JAMAIS dans le catalogue des tones — avant ce
lot, `_install` le rangeait comme un ampli. Un ampli, lui, s'installe comme avant."""
import json

import pytest

from bridge import config as C
from bridge import tones_jobs


def _manifest(kind, uid="local:store-lib-dusty-kit"):
    return {"rev": 1, "missing_blobs": [], "packs": [{
        "uid": uid, "kind": kind, "title": "Dusty Kit", "extra": {"catalog_id": "x1"},
        "assets": [{"sha256": "aa", "bytes": 10, "filename": "Kick_v1.wav", "path": "Dusty Kit/Kick_v1.wav",
                    "nature": "kit", "extra": {"rel": "assets/amps/aa.nam"}}]}]}


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    p = tmp_path / "tones-index.json"
    monkeypatch.setattr(C, "CATALOG", str(p))
    return p


@pytest.mark.parametrize("kind", ["sampleset", "groovepack", "beat"])
def test_un_genre_de_library_sans_branche_est_refuse_sans_rien_tirer_ni_ecrire(kind, catalog, monkeypatch):
    monkeypatch.setattr(tones_jobs, "_req", lambda *a, **k: (200, _manifest(kind)))
    monkeypatch.setattr(tones_jobs, "_download_raw", lambda *a, **k: pytest.fail("rien ne doit être téléchargé"))
    with pytest.raises(RuntimeError, match="nothing installed"):
        tones_jobs._install("local:store-lib-dusty-kit")
    assert not catalog.exists()


def test_le_refus_dun_sampleset_dit_que_cest_une_bibliotheque_du_store(catalog, monkeypatch):
    monkeypatch.setattr(tones_jobs, "_req", lambda *a, **k: (200, _manifest("sampleset")))
    with pytest.raises(RuntimeError, match="sound library from the golem.fm store"):
        tones_jobs._install("local:store-lib-dusty-kit")


def test_un_ampli_entre_toujours_dans_le_catalogue(catalog, monkeypatch):
    monkeypatch.setattr(tones_jobs, "_req", lambda *a, **k: (200, _manifest("amp", uid="t3k:7")))
    got = []
    monkeypatch.setattr(tones_jobs, "_download_raw", lambda sha, dest: got.append(sha))
    tones_jobs._install("t3k:7")
    assert got == ["aa"]
    assert [t["id"] for t in json.loads(catalog.read_text())["tones"]] == [7]


def test_la_liste_suit_les_genres_de_library_de_golem_fm():
    # golem_tones._LIBRARY_KINDS (golem-fm 8dba634a) : chaque genre a une branche ici, ou il est dans NOT_TONES
    library = {"kit", "groove", "groovepack", "sample", "sampleset", "beat"}
    branched = {"kit", "groove", "sample"}
    assert library - branched <= tones_jobs.NOT_TONES
