# SPDX-License-Identifier: GPL-3.0-or-later
"""L'inventaire des entités et sa page (tools/golem_inventory.py, tools/snapshot.py, docs/release-tool-plan.md §3).
Aucun réseau, aucun dépôt voisin : `sh` et `http` sont remplacés, la racine et le dossier personnel sont jetables."""
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import golem_inventory as inv   # noqa: E402

_spec = importlib.util.spec_from_file_location("golem_snapshot", os.path.join(ROOT, "tools", "snapshot.py"))
snap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(snap)

TAGS = ["golem-engine-9.9-g8", "golem-engine-9.9-g3", "golem-engine-9.9-g10", "golem-fx-0.8.2", "golem-fx-0.8.1",
        "factory-demos-v4", "factory-demos-v10", "linux-plugins-v2"]


def _tree(tmp_path, engine="9.9-g3", fx="0.8.1", win_engine="9.9-g10", mac_fx=None):
    prov = tmp_path / "provision"
    (prov / "windows").mkdir(parents=True)
    (prov / "macos").mkdir()
    (prov / "golem_engine.py").write_text(f'VERSION = "{engine}"\n')
    (prov / "golem_fx.py").write_text(f'VERSION = "{fx}"\n')
    (prov / "windows" / "pins.json").write_text(json.dumps({"golem_engine": {"version": win_engine},
                                                            "golem_fx": {"version": fx}}))
    (prov / "macos" / "pins.json").write_text(json.dumps({"golem_fx": {"version": mac_fx or fx}}))
    return tmp_path


def _ctx(tmp_path, held=None, tags=TAGS):
    root = tmp_path / "golem"
    root.mkdir(exist_ok=True)
    if held is not None:
        (root / "provision").mkdir(exist_ok=True)
        (root / "provision" / "pins-held.json").write_text(json.dumps(held))

    def sh(cmd, cwd=None):
        if cmd[:3] == ["gh", "release", "list"]:
            return json.dumps([{"tagName": t} for t in tags])
        return None
    return inv.Ctx(root=root, home=tmp_path / "home", sh=sh, http=lambda url: None)


def test_les_versions_se_comparent_par_leurs_nombres():
    assert inv.norm("v0.7.3") == "0.7.3" and inv.norm("golem-fx-0.8.2") == "0.8.2" and inv.short("factory-demos-v4") == "v4"
    assert inv.vkey("9.9-g10") > inv.vkey("9.9-g8") and inv.vkey("v10") > inv.vkey("v4")       # pas un tri de texte
    assert inv.latest_of(TAGS, "golem-engine-") == "golem-engine-9.9-g10" and inv.latest_of(TAGS, "factory-demos-") == "factory-demos-v10"
    assert inv.latest_of(TAGS, "nam-") is None


def test_une_epingle_en_retard_est_rouge_et_dit_quoi_faire():
    st, note, fix = inv.compare("9.9-g3", "golem-engine-9.9-g8", what="Linux engine pin")
    assert st == "bad" and "9.9-g8" in note and "9.9-g8" in fix
    assert inv.compare("0.8.2", "golem-fx-0.8.2")[0] == "ok"
    assert inv.compare("7.82", "7.79")[0] == "ok"                       # en avance : rien à monter
    assert inv.compare(None, "1.0")[0] == "na" and inv.compare("1.0", None)[0] == "na"


def test_un_retard_voulu_est_orange_tant_que_rien_de_plus_recent_ne_sort():
    held = {"golem_fx": {"pinned": "0.8.1", "latest": "0.8.2", "reason": "editor archives only", "date": "2026-11-27"}}
    st, note, _ = inv.compare("0.8.1", "golem-fx-0.8.2", "golem_fx", held)
    assert st == "warn" and "editor archives only" in note
    assert inv.compare("0.8.1", "golem-fx-0.8.3", "golem_fx", held)[0] == "bad"     # la raison ne valait que pour 0.8.2
    assert inv.compare("0.8.1", "golem-fx-0.8.2", "reaper", held)[0] == "bad"       # ni pour un autre composant


def test_le_moteur_en_retard_sous_linux_se_voit(tmp_path):
    ctx = _ctx(tmp_path)
    _tree(ctx.root)
    e = inv.read_engine(ctx)
    rows = {r["label"]: r for r in e["rows"]}
    assert rows["Published"]["value"] == "9.9-g10"
    assert rows["Pinned · Linux"]["status"] == "bad" and "9.9-g10" in rows["Pinned · Linux"]["fix"]
    assert rows["Pinned · Windows"]["status"] == "ok" and rows["Pinned · macOS"]["status"] == "na"
    assert rows["Here"]["value"] == "not installed" and e["status"] == "bad"


def test_trois_systemes_qui_n_epinglent_pas_le_meme_golem_fx(tmp_path):
    ctx = _ctx(tmp_path)
    _tree(ctx.root, fx="0.8.2", mac_fx="0.8.1")
    r = {r["label"]: r for r in inv.read_fx(ctx)["rows"]}["Pinned · 3 OS"]
    assert r["status"] == "bad" and "macOS 0.8.1" in r["value"]


def test_sans_reseau_ni_depots_voisins_rien_ne_casse(tmp_path):
    ctx = inv.Ctx(root=tmp_path / "golem", home=tmp_path / "home", offline=True, sh=lambda c, cwd=None: None, http=lambda u: None)
    (tmp_path / "golem").mkdir()
    data = inv.collect(ctx)
    assert [e["id"] for e in data["entities"]] == ["golem", "engine", "fx", "reaper", "factory", "shell", "fm", "site",
                                                    "binaries", "third"]
    assert data["counts"]["bad"] == 0 and data["offline"] is True          # « pas lu » n'est jamais « en retard »
    assert all(r["status"] in inv.ORDER for e in data["entities"] for r in e["rows"])


def test_un_lecteur_qui_plante_ne_cache_pas_les_autres(tmp_path, monkeypatch):
    def boom(ctx):
        raise RuntimeError("boom")
    monkeypatch.setattr(inv, "READERS", [boom, inv.read_engine])
    ctx = _ctx(tmp_path)
    _tree(ctx.root)
    data = inv.collect(ctx)
    assert data["entities"][0]["status"] == "bad" and "boom" in data["entities"][0]["rows"][0]["value"]
    assert data["entities"][1]["id"] == "engine"


def test_la_page_montre_chaque_entite_et_echappe_le_texte(tmp_path):
    ctx = _ctx(tmp_path)
    _tree(ctx.root)
    data = inv.collect(ctx)
    data["entities"][0]["rows"].append(inv.row("Hack", "<script>x</script>", "ok"))
    page = snap.render(data)
    assert page.startswith("<!doctype html>") and "<script>x</script>" not in page and "&lt;script&gt;" in page
    for e in data["entities"]:
        assert f'id="{e["id"]}"' in page
    assert "Before the next release" in page and "9.9-g10" in page
    # autonome : aucune RESSOURCE externe (un lien cliquable vers la doc, « How to update », n'en charge aucune)
    import re
    assert not re.search(r'(src|srcset)="https?://', page) and not re.search(r'<link[^>]+href="https?://', page)
    assert "@import" not in page and "url(http" not in page


def test_le_fichier_des_retards_voulus_est_lisible():
    held = json.load(open(os.path.join(ROOT, "provision", "pins-held.json"), encoding="utf-8"))
    for key, h in held.items():
        if key.startswith("_"):
            continue
        assert {"pinned", "latest", "reason", "date"} <= set(h), key


def test_les_pages_de_doc_en_retard_se_comptent(tmp_path):
    ctx = _ctx(tmp_path)
    fm = tmp_path / "home" / "code" / "maestrium"
    (fm / "frontend" / "src" / "content" / "docs").mkdir(parents=True)
    (fm / "frontend" / "public" / "golem-app" / "snapshots" / "factory").mkdir(parents=True)
    (fm / ".git").mkdir()
    (fm / "frontend" / "public" / "golem-app" / "snapshots" / "factory" / "SNAPSHOT.json").write_text(
        json.dumps({"screens": {"factory-health": "aaaa", "companion-now": "cccc"}}))
    (fm / "frontend" / "src" / "content" / "docs" / "reviewed.json").write_text(json.dumps({
        "pages": {"golem/health.en.md": {"shell": "v1", "examples": {"factory-health": "aaaa"}},
                  "start/phone.en.md": {"shell": "v1", "examples": {"companion-now": "bbbb"}}},
        "never_reread": ["golem/live-screen.en.md"]}))
    ctx.sh = lambda *cmd, cwd=None, net=False: "x" if cmd[:3] == ("git", "-C", str(fm)) else None
    rows = {r["label"]: r for r in inv.read_fm(ctx)["rows"]}
    r = rows["Doc pages behind"]
    assert r["value"] == "2 of 3 · 1 whose screen changed · 1 never reread" and r["status"] == "warn"


# ── --serve : la page et son bouton ↻ (2026-11-28) ───────────────────────────────────────────────────────────────────
def _fake(offline):
    return {"made": "2026-11-28 10:00", "offline": offline, "last_release": "v0.7.4",
            "counts": {"bad": 0, "warn": 1, "ok": 2}, "todo": [], "entities": []}


def _call(port, method, path, body=None, headers=None):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers or {})
    r = c.getresponse()
    out = r.status, r.read().decode()
    c.close()
    return out


def test_serve_rend_la_page_et_le_bouton_relance_l_inventaire(tmp_path):
    import threading
    calls = []
    srv = snap.make_server(0, out=str(tmp_path / "snap.html"), collect=lambda off: calls.append(off) or _fake(off))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        assert srv.server_address[0] == "127.0.0.1" and calls == [False]          # l'inventaire au démarrage
        st, page = _call(port, "GET", "/")
        assert st == 200 and 'id="rf"' in page and "location.protocol==='file:'" in page
        ok = {snap.HEADER: "1", "Content-Type": "application/json"}
        st, body = _call(port, "POST", "/refresh", {"offline": True}, ok)
        assert st == 200 and json.loads(body)["ok"] and calls == [False, True]
        assert (tmp_path / "snap.html").read_text().count('id="rf-off" checked') == 1   # la page réécrite, offline coché
        # les gardes : sans l'en-tête maison (un autre site), avec un Host étranger (rebinding DNS), une autre adresse
        assert _call(port, "POST", "/refresh", {}, {"Content-Type": "application/json"})[0] == 403
        assert _call(port, "POST", "/refresh", {}, {**ok, "Host": "evil.example:%d" % port})[0] == 403
        assert _call(port, "GET", "/", headers={"Host": "evil.example"})[0] == 403
        assert _call(port, "GET", "/../etc/passwd")[0] == 404
        assert calls == [False, True]
    finally:
        srv.shutdown()
        srv.server_close()


def test_serve_un_inventaire_qui_plante_se_dit_sans_tuer_le_serveur(tmp_path):
    import threading
    state = {"n": 0}

    def collect(off):
        state["n"] += 1
        if state["n"] > 1:
            raise RuntimeError("gh is not signed in")
        return _fake(off)
    srv = snap.make_server(0, out=str(tmp_path / "snap.html"), collect=collect)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        st, body = _call(port, "POST", "/refresh", {}, {snap.HEADER: "1", "Content-Type": "application/json"})
        assert st == 500 and "gh is not signed in" in json.loads(body)["error"]
        assert _call(port, "GET", "/")[0] == 200                                   # la dernière page reste servie
    finally:
        srv.shutdown()
        srv.server_close()


def test_une_coquille_gardee_exprès_est_orange_pour_cette_release_seulement(tmp_path):
    """2026-11-28 : « on ne fabrique pas la coquille vide » pour v0.7.4 — orange avec sa raison ; à la release suivante,
    rouge de nouveau."""
    def ctx_for(last, held):
        ctx = _ctx(tmp_path, held=held)
        app = ctx.fm_repo / "frontend" / "public" / "golem-app"
        (app / "snapshots" / "factory").mkdir(parents=True, exist_ok=True)
        (app / "SOURCE.json").write_text(json.dumps({"commit": "60b5277c23666aa6"}))
        (app / "snapshots" / "factory" / "SNAPSHOT.json").write_text(json.dumps({"made": "2026-11-27", "catalog_version": 52}))
        answers = {("describe", "--tags", "--abbrev=0"): last, ("rev-list", "--count"): "3"}
        ctx.git = lambda repo, *a: next((v for k, v in answers.items() if a[:len(k)] == k), "v0.7.3-9-g60b5277c")
        return ctx
    held = {"shell": {"pinned": "60b5277c", "latest": "v0.7.4", "reason": "small differences", "date": "2026-11-28"}}
    e = inv.read_shell(ctx_for("v0.7.4", held))
    target = next(r for r in e["rows"] if r["label"] == "Target")
    assert e["status"] == "warn" and "kept on purpose: small differences" in target["note"] and not target["fix"]
    e = inv.read_shell(ctx_for("v0.7.5", held))                       # la release suivante : la raison ne vaut plus
    assert e["status"] == "bad" and "v0.7.5" in next(r for r in e["rows"] if r["label"] == "Target")["fix"]
    assert inv.read_shell(ctx_for("v0.7.4", {}))["status"] == "bad"


def test_un_arbre_de_dev_dont_seul_le_veilleur_a_change_n_est_pas_perime(tmp_path):
    # 9.9-g9 (2026-11-29) : deux commits du veilleur Lua, lu depuis les sources — le build n'a pas à suivre
    dev = tmp_path / "home" / "golem-engine"
    (dev / "golem" / "engine").mkdir(parents=True)
    (dev / "golem" / "engine" / "run.sh").write_text("")
    lib = dev / "build" / "libs" / "ardour"
    lib.mkdir(parents=True)
    (lib / "libardour.so").write_text("")
    os.utime(lib / "libardour.so", (1795700000, 1795700000))            # 2026-11-26
    asked = []

    def sh(cmd, cwd=None):
        if cmd[:3] == ["gh", "release", "list"]:
            return json.dumps([{"tagName": "golem-engine-9.9-g9"}])
        if "describe" in cmd:
            return "golem-engine-9.9-g9"
        if "log" in cmd:
            asked.append(cmd)
            compiled = ":(exclude)golem" in cmd
            return "2026-11-25" if compiled else "2026-11-28"            # le dernier commit hors golem/ est plus vieux
        return None
    root = tmp_path / "golem"
    root.mkdir()
    _tree(root, engine="9.9-g9", win_engine="9.9-g9")
    ctx = inv.Ctx(root=root, home=tmp_path / "home", sh=sh, http=lambda url: None)
    here = {r["label"]: r for r in inv.read_engine(ctx)["rows"]}["Here"]
    assert here["status"] == "ok" and not here["note"]
    assert asked and all(":(exclude)golem" in c for c in asked)


ASSETS = "SHA256SUMS\nSHA256SUMS.sig\ngolem-setup.exe\ngolem-setup.exe.sig"


def _golem_ctx(tmp_path, *, dirty="", behind="0", since="3", runs=None, assets=ASSETS):
    root = tmp_path / "golem"
    (root / "library" / "catalog").mkdir(parents=True, exist_ok=True)
    (root / "library" / "catalog" / "effects.json").write_text('{"catalog_version": 52}')

    def sh(cmd, cwd=None):
        if cmd[:2] == ["gh", "run"]:
            return json.dumps(runs if runs is not None else [])
        if cmd[:2] == ["gh", "api"]:
            return assets if "/releases/tags/" in cmd[2] else "v0.7.5"
        if cmd[0] == "git":
            a = cmd[3:]
            if a[:1] == ["status"]:
                return dirty
            if a[:2] == ["rev-list", "--count"]:
                return behind if a[2].startswith("HEAD..") else since
            if a[:2] == ["describe", "--tags"]:
                return "v0.7.5" if "--abbrev=0" in a else "v0.7.5-3-gabc"
            if a[:1] == ["rev-parse"]:
                return "abc123"
        return None
    return inv.Ctx(root=root, home=tmp_path / "home", sh=sh, http=lambda url: None)


def test_ce_qui_est_normal_entre_deux_releases_ne_colore_pas_golem(tmp_path):
    # 2026-11-30 : « on vient de publier et golem est en TO WATCH, c'est trop contraignant »
    runs = [{"headSha": "abc123", "name": "CI", "status": "in_progress", "conclusion": ""},      # relancée par le tag
            {"headSha": "abc123", "name": "CI", "status": "completed", "conclusion": "success"}]
    e = inv.read_golem(_golem_ctx(tmp_path, dirty=" M provision/pins-held.json", runs=runs))
    rows = {r["label"]: r for r in e["rows"]}
    assert rows["Here"]["status"] == "info" and "clean tree" in rows["Here"]["note"]
    assert rows["Not released"]["status"] == "info"
    assert rows["CI of HEAD"]["status"] == "ok"                              # une exécution verte suffit
    assert e["status"] == "ok"


def test_ce_qui_demande_d_agir_reste_visible(tmp_path):
    e = inv.read_golem(_golem_ctx(tmp_path, behind="2"))
    assert {r["label"]: r for r in e["rows"]}["Here"]["status"] == "warn"   # en retard sur origin : tirer
    failed = [{"headSha": "abc123", "name": "CI", "status": "completed", "conclusion": "failure"}]
    e = inv.read_golem(_golem_ctx(tmp_path, runs=failed))
    assert e["status"] == "bad"
    running = [{"headSha": "abc123", "name": "CI", "status": "in_progress", "conclusion": ""}]
    assert {r["label"]: r for r in inv.read_golem(_golem_ctx(tmp_path, runs=running))["rows"]}["CI of HEAD"]["status"] == "info"


def test_une_release_sans_golem_setup_exe_est_rouge(tmp_path):
    # 2026-12-01 (docs/installer.md §1 bis) : le bouton Download de golem.fm pointe sur releases/latest/download/golem-setup.exe
    rows = {r["label"]: r for r in inv.read_golem(_golem_ctx(tmp_path))["rows"]}
    assert rows["Windows setup"]["status"] == "ok" and "not code-signed" in rows["Windows setup"]["value"]
    e = inv.read_golem(_golem_ctx(tmp_path, assets="SHA256SUMS\nSHA256SUMS.sig"))
    row = {r["label"]: r for r in e["rows"]}["Windows setup"]
    assert row["status"] == "bad" and e["status"] == "bad" and "build_setup_exe.py v0.7.5 --upload" in row["fix"]


# ── les deux vues de la page (2026-11-30) ─────────────────────────────────────────────────────────────────────────────

def _ent(eid, name, status="ok", rows=()):
    return {"id": eid, "name": name, "role": name, "status": status,
            "rows": [{"label": l, "value": v, "status": st, "note": "", "fix": ""} for l, v, st in rows]}


def test_les_niveaux_rangent_chaque_entite_et_n_en_perdent_aucune():
    ents = [_ent(i, i) for i in ("golem", "engine", "reaper", "fx", "binaries", "factory", "shell", "site", "third", "fm",
                                 "nouveau")]
    got = {k: [e["id"] for e in es] for k, _t, _w, es in snap.bands({"entities": ents})}
    assert got["core"] == ["golem"] and got["apart"] == ["fm"]
    assert got["required"] == ["engine", "reaper", "fx", "binaries"]
    assert got["companions"][:4] == ["factory", "shell", "site", "third"] and "nouveau" in got["companions"]


def test_le_graphe_dit_ce_que_l_inventaire_lit():
    ents = [_ent("golem", "golem"),
            _ent("engine", "Golem Engine", "bad", [("Pinned · Linux", "9.9-g8", "bad")]),
            _ent("binaries", "golem-binaries", "ok", [("golem-engine", "9.9-g10 / 9.9-g10", "ok")])]
    svg = snap.graph_svg({"entities": ents})
    assert '<g class="edge bad">' in svg and "pins 9.9-g8" in svg            # l'épingle en retard : rouge, avec sa valeur
    assert "published 9.9-g10" in svg                                      # « publié / épinglé » : la valeur publiée
    assert "REAPER" not in svg                                             # une entité absente : ni bloc ni flèche
    page = snap.render({"made": "2026-11-30 10:00", "last_release": "v0.7.5", "counts": {"bad": 1, "warn": 0, "ok": 1},
                        "todo": [], "entities": ents})
    assert 'id="v-levels"' in page and 'id="v-graph"' in page and "<svg" in page


def test_chaque_panneau_mene_a_sa_checklist():
    # docs/release-dependencies.md : une section par entité ; l'ancre GitHub = le titre en minuscules, sans ponctuation
    import re
    doc = open(os.path.join(ROOT, "docs", "release-dependencies.md"), encoding="utf-8").read()
    anchors = {re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^## (.+)$", doc, re.M)}
    ids = {i for _k, _t, _w, group in snap.TIERS for i in group}
    assert ids <= set(snap.HOWTO), ids - set(snap.HOWTO)
    assert set(snap.HOWTO.values()) <= anchors, set(snap.HOWTO.values()) - anchors
    page = snap.card(_ent("engine", "Golem Engine"))
    assert 'href="' + snap.DOC_URL + '#golem-engine"' in page


def test_un_document_d_usine_change_depuis_le_lot_se_voit(tmp_path):
    """2027-01-01 : une capture remplacée dans un patch ne touche ni le catalogue ni golem-fx — le panneau restait vert."""
    import hashlib
    root = tmp_path / "golem"
    (root / "bridge").mkdir(parents=True)
    (root / "bridge" / "factory_demos.py").write_text('TAG = "factory-demos-v10"\n')
    for kind, name in (("patches", "a.json"), ("patches", "b.json"), ("grooves", "g.mid")):
        (root / "library" / "factory" / kind).mkdir(parents=True, exist_ok=True)
        (root / "library" / "factory" / kind / name).write_text(name)
    (root / "library" / "factory" / "grooves" / "meta.json").write_text("{}")        # pas un document du lot
    docs = [{"kind": f.split("/")[0], "file": "factory/" + f, "sha256": hashlib.sha256(f.split("/")[1].encode()).hexdigest()}
            for f in ("patches/a.json", "patches/b.json", "grooves/g.mid")]
    docs.append({"kind": "preset-exports", "file": "factory/preset-exports/p.json", "sha256": "0"})   # fabriqué au paquet
    index = json.dumps({"catalog_version": 55, "golem_fx_version": "0.8.6", "documents": docs})
    ctx = inv.Ctx(root=root, home=tmp_path, sh=lambda c, cwd=None: index if "download" in c else None, http=lambda u: None)
    row = lambda: {r["label"]: r for r in inv.read_factory(ctx)["rows"]}["Documents"]
    assert row()["status"] == "ok" and row()["value"] == "3 in the pack"
    (root / "library" / "factory" / "patches" / "b.json").write_text("retouché")
    (root / "library" / "factory" / "patches" / "c.json").write_text("nouveau")
    assert row()["status"] == "bad" and row()["note"] == "b, c" and "golem.fm" in row()["fix"]


def _factory_ctx(tmp_path, cat, fx):
    root = tmp_path / "golem"
    for d in ("bridge", "provision", "library/catalog"):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "bridge" / "factory_demos.py").write_text('TAG = "factory-demos-v10"\n')
    (root / "provision" / "golem_fx.py").write_text('VERSION = "%s"\n' % fx)
    (root / "library" / "catalog" / "effects.json").write_text(json.dumps({"catalog_version": cat}))
    index = json.dumps({"catalog_version": 55, "golem_fx_version": "0.8.6"})
    return inv.Ctx(root=root, home=tmp_path, sh=lambda c, cwd=None: index if "download" in c else None, http=lambda u: None)


def test_des_demos_sans_bloc_manquant_sont_orange_pas_rouges(tmp_path):
    """2027-01-02 : golem-fx 0.8.7 sans nouveau bloc rendait le contenu d'usine rouge, avec un message faux."""
    got = lambda cat, fx: {r["label"]: r for r in inv.read_factory(_factory_ctx(tmp_path, cat, fx))["rows"]}["Rendered with"]
    assert got(55, "0.8.6")["status"] == "ok"
    r = got(55, "0.8.7")
    assert r["status"] == "warn" and "every demo is there" in r["note"]
    r = got(56, "0.8.7")
    assert r["status"] == "bad" and "have no demo" in r["note"]


def test_la_pastille_de_publication():
    E = lambda i, st: _ent(i, i, st)
    assert snap.gate(E("factory", "warn")) == ("go", "✓ OK to release") == snap.gate(E("fm", "bad"))
    assert snap.gate(E("fx", "bad"))[0] == "no" and snap.gate(E("golem", "ok")) is None and snap.gate(E("fx", "na")) is None
    v = lambda *ents, **k: snap.verdict({"entities": list(ents), **k})
    assert v(E("golem", "ok"), E("factory", "warn"), E("shell", "bad"))[0] == "go"
    assert v(E("golem", "ok"), E("fx", "bad")) == ("no", "Blocks the release: fx")
    assert v(E("golem", "ok"), E("fx", "na"))[0] == "na" and v(E("golem", "ok"), offline=True)[0] == "na"
    svg = snap.graph_svg({"entities": [E("factory", "warn"), E("fx", "bad"), E("golem", "ok")]})
    assert svg.count('class="badge go"') == 1 and svg.count('class="badge no"') == 1


def test_la_pastille_dit_la_regle_de_l_outil_de_publication():
    """Chaque entité contrôlée par tools/release.py AVANT de publier est dans GATES, et réciproquement (golem : sa CI)."""
    import re
    src = open(os.path.join(ROOT, "tools", "release.py"), encoding="utf-8").read()
    src = src[:src.index('@step("after.')]                                       # la coquille : une étape d'APRÈS la publication
    read = {x for g in re.findall(r"_rows\(r, \[([^\]]+)\]", src) for x in re.findall(r'"(\w+)"', g)}
    assert read | {"golem"} == set(inv.GATES)
