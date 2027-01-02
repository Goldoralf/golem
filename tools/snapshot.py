#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""LE SNAPSHOT : une page HTML qui dit où en est chaque entité de golem (docs/release-tool-plan.md §3, 2026-11-27).

Un panneau par entité (golem, Golem Engine, golem-fx, REAPER, contenu d'usine, coquille vide, golem.fm, golem-site,
golem-binaries, plugins tiers) : ce qui est ici, ce qui est publié, ce que golem épingle, un statut par ligne et ce qu'il
faut faire. Les valeurs viennent de tools/golem_inventory.py ; cette page ne fait que les montrer.

    tools/snapshot.py                 # écrit assets/.cache/snapshot/<date>.html et latest.html, dit le résumé
    tools/snapshot.py --offline       # sans réseau : les lignes « publié » restent grises
    tools/snapshot.py --json          # l'inventaire brut
    tools/snapshot.py --out FICHIER   # ailleurs
    tools/snapshot.py --serve         # la page servie sur 127.0.0.1, avec un bouton ↻ Refresh qui relance l'inventaire

LECTURE SEULE : rien n'est modifié, ni ici ni dans les dépôts voisins. La page est autonome (aucune ressource externe) et
en anglais, comme tout ce que golem affiche. Rend 1 quand au moins une ligne est rouge : un script peut s'y fier.
"""
import argparse
import html
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import golem_inventory as inv                                            # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PILL = {"ok": "aligned", "warn": "to watch", "bad": "behind", "info": "for information", "na": "not read"}
PORT = 8779


def gate(ent):
    """(classe, texte) de la pastille de publication, ou None. La règle est celle de l'inventaire (release_of) ; dite
    seulement quand l'état pourrait inquiéter : une entité alignée n'en a pas besoin."""
    rel = ent.get("release") or inv.release_of(ent)
    if rel == "blocked":
        return "no", "Blocks the release"
    return ("go", "✓ OK to release") if rel == "ok" and ent["status"] in ("warn", "bad") else None


def verdict(data):
    """Le verdict du haut de page : (classe, texte)."""
    no = [e["name"] for e in data["entities"] if (e.get("release") or inv.release_of(e)) == "blocked"]
    if no:
        return "no", "Blocks the release: " + ", ".join(no)
    unread = data.get("offline") or any(e["id"] in inv.GATES and e["status"] == "na" for e in data["entities"])
    return ("na", "Published versions not read: no verdict") if unread else ("go", "✓ OK to release: no version blocks it")

HEADER = "X-Golem-Snapshot"          # en-tête maison : un autre site ne peut pas l'envoyer sans pré-vol CORS, auquel on ne répond pas

# les couleurs de l'app (app/style.css) : la page est un outil du rack
CSS = """
:root{--bg:#0d0f12;--panel:#15191f;--panel2:#1c2129;--line:#262d37;--text:#e7ecf2;--muted:#8a94a3;--accent:#ff5a3c;
  --ok:#2ecc71;--warn:#ff9f43;--bad:#ff4d4d;--na:#5d6675;
  --ui:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace;
  color-scheme:dark}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--text);font:14px/1.45 var(--ui);margin:0}
.wrap{max-width:1240px;margin:0 auto;padding:20px 16px 40px}
header.top{display:flex;flex-wrap:wrap;gap:18px 32px;align-items:flex-end;justify-content:space-between;
  border-bottom:1px solid var(--line);padding-bottom:16px;margin-bottom:18px}
.brand{font:700 26px var(--mono);letter-spacing:-.02em}
.brand i{font-style:normal;color:var(--accent)}
.brand small{display:block;font:400 13px var(--ui);color:var(--muted);letter-spacing:0;margin-top:2px}
.sum{display:flex;flex-wrap:wrap;gap:10px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 14px;min-width:110px}
.kpi b{display:block;font:600 20px var(--mono);font-variant-numeric:tabular-nums}
.kpi span{font-size:12px;color:var(--muted)}
.kpi.bad b{color:var(--bad)}.kpi.warn b{color:var(--warn)}.kpi.ok b{color:var(--ok)}
.target{background:var(--panel2);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:8px;
  padding:12px 16px;margin-bottom:20px}
.target h2{margin:0 0 6px;font:600 15px var(--ui)}
.target ol{margin:0;padding-left:20px;color:var(--text);font-size:13px}
.target li{margin:3px 0}.target li b{color:var(--accent);font-weight:600}
.target p{margin:0;color:var(--muted);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px}
@media (max-width:420px){.grid{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-top:3px solid var(--na);border-radius:10px;overflow:hidden;
  display:flex;flex-direction:column;min-width:0}
.card.s-bad{border-top-color:var(--bad)}.card.s-warn{border-top-color:var(--warn)}.card.s-ok{border-top-color:var(--ok)}
.ch{display:flex;justify-content:space-between;gap:10px;align-items:flex-start;padding:12px 14px 8px}
.ch h3{margin:0;font:600 16px var(--ui)}
.ch .role{display:block;color:var(--muted);font-size:12px;margin-top:1px}
.pill{flex:none;font:600 11px var(--ui);letter-spacing:.04em;text-transform:uppercase;border-radius:999px;padding:3px 9px;white-space:nowrap}
.pill.ok{background:rgba(46,204,113,.16);color:var(--ok)}.pill.warn{background:rgba(255,159,67,.16);color:var(--warn)}
.pill.bad{background:rgba(255,77,77,.18);color:var(--bad)}.pill.na{background:rgba(93,102,117,.25);color:var(--muted)}.pill.info{background:rgba(93,102,117,.25);color:var(--muted)}
.pills{display:flex;flex-direction:column;align-items:flex-end;gap:5px;flex:none}
.gate{font:600 12px var(--ui);border-radius:999px;padding:3px 10px;white-space:nowrap}
.gate.go{background:var(--ok);color:#06210f}.gate.no{background:var(--bad);color:#fff}.gate.na{background:var(--panel2);color:var(--muted);border:1px solid var(--line)}
.target .gate{display:inline-block;white-space:normal;font-size:13px;padding:5px 13px;margin:0 0 9px}
.graph .badge circle{fill:var(--ok);stroke:var(--panel);stroke-width:3}.graph .badge.no circle{fill:var(--bad)}
.graph .badge text{font:800 14px var(--ui);fill:#06210f}.graph .badge.no text{fill:#fff}
.tbl{overflow-x:auto;padding:0 14px}
table{width:100%;border-collapse:collapse;font-size:13px}
td{text-align:left;padding:5px 6px;border-top:1px solid var(--line);vertical-align:top}
tr:first-child td{border-top:none}
td.l{color:var(--muted);white-space:nowrap}
td.v{font-family:var(--mono);font-size:12.5px;overflow-wrap:anywhere}
td.v small{display:block;font:400 12px var(--ui);color:var(--muted);margin-top:1px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-top:5px}
.dot.ok{background:var(--ok)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}.dot.na{background:var(--na)}.dot.info{background:var(--na)}
.todo{margin:10px 14px 14px;padding:9px 11px;background:var(--panel2);border-radius:6px;font-size:12.5px}
.todo.none{color:var(--muted)}.todo ul{margin:0;padding-left:16px}.todo li{margin:2px 0}
.foot{margin-top:22px;color:var(--muted);font-size:12px;display:flex;flex-wrap:wrap;gap:6px 18px;justify-content:space-between}
.legend{display:flex;flex-wrap:wrap;gap:12px}.legend .dot{margin:0 6px 0 0;vertical-align:0}
.refresh{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;font-size:12.5px;color:var(--muted)}
.refresh button{background:var(--accent);color:#fff;border:0;border-radius:6px;padding:7px 14px;font:600 13px var(--ui);cursor:pointer}
.refresh button:disabled{opacity:.55;cursor:wait}
.refresh label{display:flex;align-items:center;gap:5px;cursor:pointer}
.refresh code{font:12px var(--mono);color:var(--text);background:var(--panel2);padding:3px 7px;border-radius:4px}
.refresh .err{color:var(--bad)}
.tabs{display:flex;gap:6px;margin:0 0 16px}
.tabs a{color:var(--muted);text-decoration:none;font:600 13px var(--ui);padding:7px 14px;border-radius:6px;border:1px solid var(--line)}
.tabs a.on{color:var(--text);background:var(--panel2);border-color:var(--accent)}
.view{display:none}.view.on{display:block}
.band{margin:0 0 22px}
.band-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 14px;margin:0 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.band-h h2{margin:0;font:600 15px var(--ui)}
.band-h .why{color:var(--muted);font-size:12.5px}
.band-h .bsum{margin-left:auto;font:12px var(--mono);color:var(--muted)}
.band-h .bsum b.bad{color:var(--bad)}.band-h .bsum b.warn{color:var(--warn)}.band-h .bsum b.ok{color:var(--ok)}
.band.core .grid{grid-template-columns:minmax(360px,620px)}
.band.apart{opacity:.92}
.graph{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px;overflow-x:auto}
.graph svg{display:block;width:100%;min-width:900px;height:auto}
.graph .node rect{fill:var(--panel2);stroke:var(--na);stroke-width:2}
.graph .node.s-ok rect{stroke:var(--ok)}.graph .node.s-warn rect{stroke:var(--warn)}.graph .node.s-bad rect{stroke:var(--bad)}
.graph .node.core rect{stroke-width:3}
.graph .node text{fill:var(--text);font:600 15px var(--ui)}
.graph .node text.st{fill:var(--muted);font:500 11px var(--ui);text-transform:uppercase;letter-spacing:.04em}
.graph a:hover rect{fill:#232a34}
.graph .edge path{fill:none;stroke-width:2}
.graph .edge.ok path{stroke:rgba(46,204,113,.55)}.graph .edge.warn path{stroke:var(--warn)}
.graph .edge.bad path{stroke:var(--bad);stroke-width:3}.graph .edge.na path,.graph .edge.info path{stroke:var(--na);stroke-dasharray:5 4}
.graph .edge rect{fill:var(--bg)}
.graph .edge text{font:12px var(--mono);fill:var(--muted)}
.graph .edge.warn text{fill:var(--warn)}.graph .edge.bad text{fill:var(--bad)}
.graph .tier{fill:var(--muted);font:600 11px var(--ui);letter-spacing:.08em;text-transform:uppercase}
.graph .tierline{stroke:var(--line);stroke-dasharray:2 6}
.gnote{color:var(--muted);font-size:12.5px;margin:10px 4px 0}
.howto{margin:-4px 14px 12px;align-self:flex-end;color:var(--muted);font-size:12px;text-decoration:none}
.howto:hover{color:var(--accent)}
"""

# LE BOUTON ↻ (2026-11-28, demandé par le mainteneur) : servie par `--serve`, la page relance l'inventaire elle-même. Ouverte en
# file://, aucun navigateur ne laisse une page lancer un script : elle montre la commande à la place du bouton.
JS = """
(function(){
  function show(v){
    document.querySelectorAll('.view').forEach(function(e){e.classList.toggle('on',e.id==='v-'+v);});
    document.querySelectorAll('.tabs a').forEach(function(a){a.classList.toggle('on',a.dataset.v===v);});
  }
  document.querySelectorAll('.tabs a').forEach(function(a){
    a.addEventListener('click',function(ev){ev.preventDefault();show(a.dataset.v);history.replaceState(null,'','#'+a.dataset.v);});
  });
  // un bloc du graphe mène à son panneau dans la vue par niveaux
  document.querySelectorAll('.graph a[data-ent]').forEach(function(a){
    a.addEventListener('click',function(ev){ev.preventDefault();show('levels');
      var el=document.getElementById(a.dataset.ent);if(el){el.scrollIntoView({behavior:'smooth',block:'center'});}});
  });
  show(location.hash==='#graph'?'graph':'levels');
})();
(function(){
  var box=document.getElementById('refresh');
  if(location.protocol==='file:'){
    box.innerHTML='To refresh from this page: <code>tools/snapshot.py --serve</code>';
    return;
  }
  var b=document.getElementById('rf'),o=document.getElementById('rf-off'),s=document.getElementById('rf-s');
  b.addEventListener('click',function(){
    b.disabled=true;s.className='';s.textContent='reading every entity… (about 10 s)';
    fetch('/refresh',{method:'POST',headers:{'Content-Type':'application/json','X-Golem-Snapshot':'1'},
                      body:JSON.stringify({offline:o.checked})})
      .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||r.status);return j;});})
      .then(function(){location.reload();})
      .catch(function(e){b.disabled=false;s.className='err';s.textContent='✗ '+e.message;});
  });
})();
"""


def _e(s):
    return html.escape(str(s if s is not None else ""))


# LA CHECKLIST DE CHAQUE ENTITÉ (2026-11-30) : docs/release-dependencies.md, une section par entité, dans le dépôt public
DOC_URL = "https://github.com/Goldoralf/golem/blob/main/docs/release-dependencies.md"
HOWTO = {"golem": "golem", "engine": "golem-engine", "reaper": "reaper", "fx": "golem-fx", "binaries": "golem-binaries",
         "factory": "factory-content", "shell": "empty-shell", "site": "golem-site", "third": "third-party-plugins",
         "fm": "golemfm"}


def card(ent):
    def line(r):
        note = f"<small>{_e(r['note'])}</small>" if r["note"] else ""
        return (f'<tr><td class="l">{_e(r["label"])}</td><td class="v">{_e(r["value"])}{note}</td>'
                f'<td><span class="dot {r["status"]}" title="{PILL[r["status"]]}"></span></td></tr>')

    rows = "".join(line(r) for r in ent["rows"])
    fixes = [r["fix"] for r in ent["rows"] if r["fix"] and r["status"] in ("bad", "warn")]
    todo = ('<div class="todo"><ul>' + "".join(f"<li>{_e(f)}</li>" for f in fixes) + "</ul></div>") if fixes else \
        '<div class="todo none">Nothing to do.</div>'
    howto = (f'<a class="howto" href="{DOC_URL}#{HOWTO[ent["id"]]}" target="_blank" rel="noopener">How to update ›</a>'
             if ent["id"] in HOWTO else "")
    g = gate(ent)
    pill = (f'<span class="pills"><span class="pill {ent["status"]}">{PILL[ent["status"]]}</span>'
            + (f'<span class="gate {g[0]}">{g[1]}</span>' if g else "") + "</span>")
    return (f'<article class="card s-{ent["status"]}" id="{_e(ent["id"])}"><div class="ch"><div><h3>{_e(ent["name"])}</h3>'
            f'<span class="role">{_e(ent["role"])}</span></div>{pill}</div>'
            f'<div class="tbl"><table>{rows}</table></div>{todo}{howto}</article>')


# ── VUE 1 : PAR NIVEAUX (2026-11-30, demandé par le mainteneur) ────────────────────────────────────────────────────────
# Dix panneaux de même poids ne disaient pas ce qui compte pour une release. Quatre bandes : golem ; ce qu'il installe
# (obligatoire : un rouge ici bloque une release) ; ce qui l'accompagne (à surveiller) ; golem.fm, à part (son propre
# produit, son propre cycle). Une entité que la liste ne connaît pas va dans « ce qui l'accompagne » : jamais perdue.
TIERS = [
    ("core", "golem", "the rack: what is released", ["golem"]),
    ("required", "What golem installs", "required: a red line here blocks a release", ["engine", "reaper", "fx", "binaries"]),
    ("companions", "What comes with it", "watched; an orange line never blocks a release", ["factory", "shell", "site", "third"]),
    ("apart", "Apart", "golem.fm: its own product and its own cycle", ["fm"]),
]


def bands(data):
    """[(clé, titre, pourquoi, [entités])] dans l'ordre des niveaux ; une entité inconnue rejoint « companions »."""
    by = {e["id"]: e for e in data["entities"]}
    placed = {i for _k, _t, _w, ids in TIERS for i in ids}
    out = []
    for key, title, why, ids in TIERS:
        ents = [by[i] for i in ids if i in by]
        if key == "companions":
            ents += [e for e in data["entities"] if e["id"] not in placed]
        if ents:
            out.append((key, title, why, ents))
    return out


def _count(ents):
    return {st: sum(1 for e in ents for r in e["rows"] if r["status"] == st) for st in ("bad", "warn", "ok")}


def band_html(key, title, why, ents):
    c = _count(ents)
    bits = " · ".join(f'<b class="{st}">{c[st]}</b> {lab}' for st, lab in (("bad", "behind"), ("warn", "to watch"),
                                                                          ("ok", "aligned")) if c[st] or st == "ok")
    return (f'<section class="band {key}"><div class="band-h"><h2>{_e(title)}</h2><span class="why">{_e(why)}</span>'
            f'<span class="bsum">{bits}</span></div><div class="grid">{"".join(card(e) for e in ents)}</div></section>')


# ── VUE 2 : LE GRAPHE DES DÉPENDANCES ──────────────────────────────────────────────────────────────────────────────────
# Une flèche A → B : A dépend de B. Ce qui y circule et son état viennent des LIGNES de l'inventaire (une épingle, une
# release hébergée, la coquille servie) : le graphe dit ce que l'inventaire lit, jamais une version écrite ici. Positions
# FIXES (dix blocs) : un placement automatique ferait bouger les blocs d'une lecture à l'autre.
NODES = {   # id: (x, y) du centre, dans une toile de 1200 × 650 ; les bandes de la vue 1, de haut en bas
    "binaries": (600, 45),
    "reaper": (1040, 165), "fx": (360, 165), "engine": (840, 165),
    "golem": (600, 290),
    "factory": (150, 455), "shell": (460, 455), "site": (770, 455), "third": (1060, 455),
    "fm": (460, 600),
}
NODE_W, NODE_H = 190, 54
EDGES = [   # (de, vers, entité lue, libellé de ligne ou None pour l'état de l'entité, texte ; {v} = la valeur de la ligne)
    ("golem", "engine", "engine", "Pinned · Linux", "pins {v}"),
    ("golem", "reaper", "reaper", "Pinned · Linux", "pins {v}"),
    ("golem", "fx", "fx", "Pinned · 3 OS", "pins {v}"),
    ("golem", "third", "third", None, "pins the plugins"),
    ("golem", "binaries", "binaries", "linux-plugins", "Linux plugins {v}"),
    ("engine", "binaries", "binaries", "golem-engine", "published {v}"),
    ("fx", "binaries", "binaries", "golem-fx", "published {v}"),
    ("golem", "factory", "factory", "Pinned by golem", "{v}"),
    ("factory", "fx", "factory", "Rendered with", "rendered with {v}"),
    ("shell", "golem", "shell", "Target", "app of {v}"),
    ("fm", "shell", "shell", "golem.fm runs", "runs {v}"),
    ("site", "shell", "shell", "golem-site runs", "runs {v}"),
    ("fm", "factory", "factory", "Served by golem.fm", "serves {v}"),
    ("site", "fm", "site", "Its docs", "docs"),
]


def _row(by, eid, label):
    e = by.get(eid)
    if not e:
        return None
    if label is None:
        return {"value": "", "status": e["status"]}
    return next((r for r in e["rows"] if r["label"] == label), None)


def _short(v):
    v = str(v or "")
    v = v.replace("factory-demos-", "demos ").replace(" · catalogue ", ", cat. ").replace("golem-fx ", "fx ")
    v = v.split(" / ")[0].split(" · ")[0]
    return v.replace("shell ", "") if v.startswith("shell ") else v


def _anchor(a, b):
    """Le point du bord du bloc `a` tourné vers le centre de `b`."""
    (ax, ay), (bx, by_) = NODES[a], NODES[b]
    dx, dy = bx - ax, by_ - ay
    if dx == 0 and dy == 0:
        return ax, ay
    sx = (NODE_W / 2) / abs(dx) if dx else float("inf")
    sy = (NODE_H / 2) / abs(dy) if dy else float("inf")
    k = min(sx, sy)
    return ax + dx * k, ay + dy * k


def graph_svg(data):
    by = {e["id"]: e for e in data["entities"]}
    W, H = 1200, 650
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="golem and what it depends on">',
             '<defs>' + "".join(
                 f'<marker id="ar-{st}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
                 f'<path d="M0,0 L10,5 L0,10 z" fill="{col}"/></marker>'
                 for st, col in (("ok", "rgba(46,204,113,.75)"), ("warn", "#ff9f43"), ("bad", "#ff4d4d"),
                                 ("na", "#5d6675"), ("info", "#5d6675"))) + '</defs>']
    # les niveaux, en fond : ce que golem installe en haut, ce qui l'accompagne en bas, golem.fm à part
    for y, txt in ((12, "what golem installs"), (382, "what comes with it"), (540, "apart: golem.fm")):
        parts.append(f'<text class="tier" x="12" y="{y + 12}">{txt}</text>')
    for y in (374, 532):
        parts.append(f'<line class="tierline" x1="0" x2="{W}" y1="{y}" y2="{y}"/>')
    # les flèches d'abord (les blocs passent dessus)
    for a, b, eid, label, text in EDGES:
        if a not in NODES or b not in NODES or a not in by or b not in by:
            continue
        r = _row(by, eid, label)
        st = (r or {}).get("status") or "na"
        val = _short((r or {}).get("value"))
        txt = text.format(v=val).strip() if r else "?"
        (x1, y1), (x2, y2) = _anchor(a, b), _anchor(b, a)
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        tw = 7.4 * len(txt) + 12
        parts.append(f'<g class="edge {st}"><path d="M{x1:.0f},{y1:.0f} L{x2:.0f},{y2:.0f}" marker-end="url(#ar-{st})"/>'
                     f'<rect x="{mx - tw / 2:.0f}" y="{my - 10:.0f}" width="{tw:.0f}" height="19" rx="4"/>'
                     f'<text x="{mx:.0f}" y="{my + 4:.0f}" text-anchor="middle">{_e(txt)}</text></g>')
    for nid, (x, y) in NODES.items():
        e = by.get(nid)
        if not e:
            continue
        core = " core" if nid == "golem" else ""
        g = gate(e)
        bx, by2 = x + NODE_W / 2 - 4, y - NODE_H / 2 + 4
        badge = (f'<g class="badge {g[0]}"><title>{g[1]}</title><circle cx="{bx:.0f}" cy="{by2:.0f}" r="13"/>'
                 f'<text x="{bx:.0f}" y="{by2 + 5:.0f}" text-anchor="middle">{"✓" if g[0] == "go" else "!"}</text></g>') if g else ""
        parts.append(f'<a href="#{_e(nid)}" data-ent="{_e(nid)}"><g class="node s-{e["status"]}{core}">'
                     f'<title>{_e(e["role"])}</title>'
                     f'<rect x="{x - NODE_W / 2:.0f}" y="{y - NODE_H / 2:.0f}" width="{NODE_W}" height="{NODE_H}" rx="10"/>'
                     f'<text x="{x}" y="{y - 3}" text-anchor="middle">{_e(e["name"])}</text>'
                     f'<text class="st" x="{x}" y="{y + 15}" text-anchor="middle">{_e(PILL[e["status"]])}</text></g>{badge}</a>')
    parts.append("</svg>")
    return "".join(parts)


def render(data):
    """La page entière, autonome, depuis l'inventaire (tools/golem_inventory.collect)."""
    c = data["counts"]
    todo = data.get("todo") or []
    if todo:
        target = "<ol>" + "".join(f'<li><b>{_e(t["entity"])}</b> · {_e(t["fix"])}</li>' for t in todo) + "</ol>"
    else:
        target = "<p>Nothing is behind.</p>"
    vc, vt = verdict(data)
    off = " · offline: published versions not read" if data.get("offline") else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>golem snapshot</title><link rel="icon" href="data:,"><style>{CSS}</style></head><body><div class="wrap">
<header class="top"><div class="brand">/golem<i>_</i> snapshot
<small>Where every golem entity stands · read on {_e(data["made"])}{off}</small></div>
<div class="sum"><div class="kpi"><b>{_e(data.get("last_release") or "?")}</b><span>last release</span></div>
<div class="kpi bad"><b>{c["bad"]}</b><span>behind</span></div><div class="kpi warn"><b>{c["warn"]}</b><span>to watch</span></div>
<div class="kpi ok"><b>{c["ok"]}</b><span>aligned</span></div></div>
<div class="refresh" id="refresh"><button id="rf" type="button">↻ Refresh</button>
<label><input type="checkbox" id="rf-off"{" checked" if data.get("offline") else ""}> offline</label><span id="rf-s"></span></div></header>
<section class="target"><h2>Before the next release</h2><span class="gate {vc}">{_e(vt)}</span>{target}</section>
<nav class="tabs"><a href="#levels" data-v="levels" class="on">By level</a><a href="#graph" data-v="graph">Dependencies</a></nav>
<div class="view on" id="v-levels">{"".join(band_html(*b) for b in bands(data))}</div>
<div class="view" id="v-graph"><div class="graph">{graph_svg(data)}</div>
<p class="gnote">An arrow A → B: A depends on B; on the arrow, what flows between them, as the inventory reads it.
Green: aligned · orange: to watch, or behind on purpose · red: behind · grey dashes: not read.
A green ✓ on a block: not aligned, but you can release. A red !: it blocks the release. Click a block to open its panel.</p></div>
<div class="foot"><div class="legend"><span><span class="dot ok"></span>aligned</span>
<span><span class="dot warn"></span>to watch, or behind on purpose</span>
<span><span class="dot bad"></span>behind</span><span><span class="gate go">✓ OK to release</span> not aligned, but does not block</span><span><span class="dot na"></span>not read, or not applicable</span></div>
<span>tools/snapshot.py · read-only · a delay kept on purpose is written in provision/pins-held.json</span></div>
</div><script>{JS}</script></body></html>
"""


def write(data, out=None):
    """Écrit la page (latest.html et celle du jour, ou `out`). Rend les chemins écrits."""
    page = render(data)
    if out:
        outs = [Path(out)]
    else:
        d = ROOT / "assets" / ".cache" / "snapshot"
        outs = [d / (data["made"][:10] + ".html"), d / "latest.html"]
    for o in outs:
        o.parent.mkdir(parents=True, exist_ok=True)
        o.write_text(page, encoding="utf-8")
    return outs


# ── --serve : la page sur 127.0.0.1, et son bouton ↻ ─────────────────────────────────────────────────────────────────
# Ce n'est PAS une route du bridge : le snapshot ne veut dire quelque chose que sur le poste du mainteneur (dépôts voisins,
# gh connecté) et marche golem éteint. Un seul geste exposé, en lecture seule : refaire l'inventaire. Gardes : écoute sur
# 127.0.0.1 seulement, Host local exigé (rebinding DNS), POST avec l'en-tête maison (un autre site ne peut pas l'envoyer).
def _fresh():
    """Ce fichier et l'inventaire RELUS depuis le disque (2026-11-30). Un serveur lancé le matin gardait le code du matin :
    les règles changées dans la journée ne se voyaient qu'après l'avoir relancé, et ↻ Refresh montrait l'ancien verdict."""
    import importlib
    import importlib.util
    importlib.reload(inv)
    spec = importlib.util.spec_from_file_location("golem_snapshot_fresh", __file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_server(port=PORT, offline=False, out=None, collect=None):
    lock = threading.Lock()
    state = {"page": None}

    def refresh(off):
        with lock:
            if collect:                                  # les tests passent leur inventaire, avec le code chargé
                data = collect(off)
                write(data, out)
                state["page"] = render(data)
                return data
            mod = _fresh()                               # le code du jour, pas celui du lancement
            data = mod.inv.collect(mod.inv.Ctx(offline=off))
            mod.write(data, out)
            state["page"] = mod.render(data)
            return data

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):                       # le terminal ne dit que l'essentiel
            pass

        def _local(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return host in ("127.0.0.1", "localhost", "::1")

        def _send(self, code, body, ctype):
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj), "application/json")

        def do_GET(self):
            if not self._local():
                return self._json(403, {"error": "local only"})
            if self.path.split("?")[0] not in ("/", "/index.html", "/latest.html"):
                return self._json(404, {"error": "not found"})
            self._send(200, state["page"], "text/html; charset=utf-8")

        def do_POST(self):
            if not self._local() or self.headers.get(HEADER) != "1":
                return self._json(403, {"error": "refused"})
            if self.path != "/refresh":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                data = refresh(bool(body.get("offline")))
            except Exception as e:                       # l'inventaire a échoué : la page le dit, le serveur reste
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
            c = data["counts"]
            print(f"↻ {data['made']} — {c['bad']} behind, {c['warn']} to watch, {c['ok']} aligned", flush=True)
            self._json(200, {"ok": True, "counts": c, "made": data["made"]})

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            # un onglet fermé ou un rechargement pendant l'envoi : rien à dire dans le terminal
            if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
                return
            super().handle_error(request, client_address)

    refresh(offline)                                     # l'inventaire AVANT d'écouter : personne n'attend une page vide
    srv = Server(("127.0.0.1", port), Handler)
    srv.refresh = refresh
    return srv


def serve(port=PORT, offline=False, out=None, open_browser=True):
    srv = make_server(port, offline, out)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"golem snapshot served on {url} — ↻ Refresh on the page re-reads everything · Ctrl+C to stop", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Where every golem entity stands: one HTML page.")
    ap.add_argument("--offline", action="store_true", help="no network read (published versions stay grey)")
    ap.add_argument("--json", action="store_true", help="print the raw inventory instead of writing the page")
    ap.add_argument("--out", help="write the page here (default: assets/.cache/snapshot/<date>.html and latest.html)")
    ap.add_argument("--serve", action="store_true", help="serve the page on 127.0.0.1 with a Refresh button")
    ap.add_argument("--port", type=int, default=PORT, help=f"with --serve (default {PORT})")
    ap.add_argument("--no-open", action="store_true", help="with --serve: do not open the browser")
    a = ap.parse_args(argv)
    if a.serve:
        return serve(a.port, a.offline, a.out, open_browser=not a.no_open)
    data = inv.collect(inv.Ctx(offline=a.offline))
    if a.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
        return 1 if data["counts"]["bad"] else 0
    outs = write(data, a.out)
    c = data["counts"]
    print(f"golem snapshot — last release {data.get('last_release') or '?'} — {c['bad']} behind, {c['warn']} to watch, {c['ok']} aligned")
    for t in data.get("todo") or []:
        print(f"  ✗ {t['entity']} · {t['label']}: {t['fix']}")
    print(f"→ {outs[-1]}")
    return 1 if c["bad"] else 0


if __name__ == "__main__":
    sys.exit(main())
