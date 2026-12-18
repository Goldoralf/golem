# SPDX-License-Identifier: GPL-3.0-or-later
"""Une démo PREND le moteur, puis le rend. Le retour remettait toujours le brouillon du Designer (.sandbox.json) : un
rappel fait pendant le rendu attendait son tour, puis ce retour le remplaçait comme « périmé ». Le mainteneur rappelle
my-lovely-man pendant les démos de golem.fm, le moteur reste sur « Karaoke » (2026-12-11). On remet ce qui est chargé."""
from bridge import app, preview, recall
from bridge.state import state


def _spy(monkeypatch):
    calls = []
    monkeypatch.setattr(recall, "emit_sandbox", lambda pid, scene, action="rig_recall": calls.append(("emit", pid, scene)))
    monkeypatch.setattr(recall, "reapply_sandbox", lambda: calls.append(("sandbox",)))
    return calls


def test_les_demos_rendent_le_moteur_par_restore_live():
    assert preview._restore_live is recall.restore_live
    assert app.preview_mod._restore_live is recall.restore_live


def test_un_rappel_fait_pendant_le_rendu_est_celui_qu_on_remet(monkeypatch):
    calls = _spy(monkeypatch)
    monkeypatch.setattr(state, "preset_id", "my-lovely-man")
    monkeypatch.setattr(state, "scene_id", "B")
    recall._LAST_EMIT.update(pid="my-lovely-man", shape=("x",))
    recall.restore_live()
    assert calls == [("emit", "my-lovely-man", "B")]
    assert recall._LAST_EMIT["pid"] is None          # rebuild forcé : le moteur porte le rig de la démo


def test_un_essai_revient_par_le_brouillon(monkeypatch):
    for pid in ("sandbox-try", "patch:factory-voice-karaoke", None):
        calls = _spy(monkeypatch)
        monkeypatch.setattr(state, "preset_id", pid)
        recall.restore_live()
        assert calls == [("sandbox",)], pid


def test_un_preset_qui_ne_compile_plus_retombe_sur_le_brouillon(monkeypatch):
    calls = []
    monkeypatch.setattr(recall, "emit_sandbox", lambda pid, scene, action="rig_recall": calls.append("emit") or "unknown preset")
    monkeypatch.setattr(recall, "reapply_sandbox", lambda: calls.append("sandbox"))
    monkeypatch.setattr(state, "preset_id", "gone")
    recall.restore_live()
    assert calls == ["emit", "sandbox"]
