"""L'accusé d'un job golem.fm (test grandeur nature du 2026-12-10) : son statut HTTP est lu, ce qui n'a pas pu
partir est réessayé, un refus ne l'est pas — et le journal ne dit plus « done » quand golem.fm n'a rien reçu."""
from bridge import tones_jobs as TJ


def _fake(monkeypatch, answers):
    calls = []

    def req(method, path, body=None, **k):
        calls.append((method, path, body))
        return answers[min(len(calls), len(answers)) - 1]
    monkeypatch.setattr(TJ, "_req", req)
    monkeypatch.setattr(TJ, "ACK_RETRY_S", (0.0, 0.0))
    monkeypatch.setattr(TJ.time, "sleep", lambda s: None)
    return calls


def test_accuse_recu_du_premier_coup(monkeypatch):
    calls = _fake(monkeypatch, [(200, {})])
    assert TJ.post_ack(148, {"ok": True}) == 200
    assert calls == [("POST", "/api/ext/tones/jobs/148/ack", {"ok": True})]


def test_golemfm_injoignable_puis_revenu_on_reessaie(monkeypatch):
    calls = _fake(monkeypatch, [(0, "connection refused"), (502, "bad gateway"), (200, {})])
    assert TJ.post_ack(148, {"ok": True}) == 200
    assert len(calls) == 3


def test_jamais_joint_rend_zero_sans_boucler(monkeypatch):
    calls = _fake(monkeypatch, [(0, "down")])
    assert TJ.post_ack(148, {"ok": True}) == 0
    assert len(calls) == 3                       # le premier envoi + deux reprises, pas plus


def test_un_refus_ne_se_reessaie_pas(monkeypatch):
    calls = _fake(monkeypatch, [(404, "no such job")])
    assert TJ.post_ack(148, {"ok": True}) == 404
    assert len(calls) == 1


def test_plus_aucun_accuse_ne_passe_a_cote():
    """Tous les accusés passent par post_ack : un `_req(… /ack)` nu perdrait de nouveau son statut."""
    import pathlib
    import re
    for f in pathlib.Path("bridge").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        for m in re.finditer(r'_req\([^)]*?/ack"', src):
            assert f.name == "tones_jobs.py" and "def post_ack" in src[:m.start()], f"{f.name} : accusé hors post_ack"


def test_rack_non_appaire_ne_reessaie_pas(monkeypatch):
    calls = _fake(monkeypatch, [(0, "not paired")])
    assert TJ.post_ack(148, {"ok": True}) == 0
    assert len(calls) == 1
