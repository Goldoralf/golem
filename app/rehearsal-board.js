// SPDX-License-Identifier: GPL-3.0-or-later
// LE PÉDALIER D'UN JOUEUR (docs/rehearsal.md §4) : #6-#10 en haut, les scènes en bas, aux couleurs de SON patch. Le même
// sur la tablette, sur le téléphone et dans l'éditeur d'une case. Il ne touche que ce joueur.
import { html, useState, useEffect, cls, esc, post, LIVE_PALETTE } from './lib.js';
import { ICON, shortBlockName, hydrateBlockMeta } from './designer-model.js';

// les vrais noms des blocs viennent du catalogue (« Phaser », pas « phaser-js »)
let _meta = null;
const ensureMeta = () => _meta || (_meta = fetch('/api/effects').then(r => r.json()).then(d => hydrateBlockMeta(d.effects || d, d)).catch(() => { _meta = null; }));
// l'encre lisible sur la couleur d'une scène : les patches choisissent la leur, claire ou sombre
export const inkOn = hex => { const m = /^#([0-9a-f]{6})$/i.exec(hex || ''); if (!m) return '#fff';
  const [r, g, b] = [0, 2, 4].map(i => { const v = parseInt(m[1].slice(i, i + 2), 16) / 255; return v <= .04 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
  return .2126 * r + .7152 * g + .0722 * b > .18 ? '#0b0d10' : '#fff'; };
export const paint = c => `--c:${c};--ink:${inkOn(c)}`;

export const errOf = e => (e && e.body && e.body.error) || 'the golem did not answer';
export const ROLE_TAG = { guitar: 'GTR', bass: 'BASS', voice: 'VOX', keys: 'KEYS', 'keys-pads': 'KEYS', pads: 'PADS', drums: 'DRUM', line: 'LINE' };
export const colorOf = (row, sid) => (row.colors || {})[sid]
  || LIVE_PALETTE[Math.max(0, (row.scenes || []).findIndex(s => s.id === sid)) % LIVE_PALETTE.length];
export const whoOf = row => row.person_name || row.name;

// la session, relue quand le golem dit qu'elle a changé
export function useRehearsal(st) {
  const [v, setV] = useState(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [, named] = useState(0);
  useEffect(() => { ensureMeta().then(() => named(1)); }, []);
  const key = [st.rehearsal_rev, st.preset_id, st.scene_id, (st.mode || {}).id, JSON.stringify(st.stomps || {}), (st.inputmap || {}).card].join('|');
  useEffect(() => { let on = true;
    fetch('/api/rehearsal').then(r => r.ok ? r.json() : Promise.reject(r)).then(d => on && setV(d)).catch(() => on && setErr('the golem did not answer'));
    return () => { on = false; }; }, [key]);
  useEffect(() => { if (!err) return; const t = setTimeout(() => setErr(''), 6000); return () => clearTimeout(t); }, [err]);
  const act = async (path, body) => {
    setErr(''); setBusy(true);
    try { const r = await post('/api/rehearsal/' + path, body || {}); if (r && r.players) setV(r); return r; }
    catch (e) { setErr(errOf(e)); return null; }
    finally { setBusy(false); }
  };
  return { v, err, setErr, act, busy };
}

// `cell` = {scene, blocks} : ce que montre le pédalier (le son du moment, ou la case d'une section)
export function PlayerBoard({ row, cell, onScene, onStomp }) {
  const c = cell || row;
  const feet = [6, 7, 8, 9, 10].map(sw => [sw, (c.blocks || []).filter(b => b.foot === sw)]);
  const rest = (c.blocks || []).filter(b => !(b.foot >= 6 && b.foot <= 10));
  const col = colorOf(row, c.scene);
  return html`<div class="rhb" style=${paint(col)}>
    <div class="rhb-row">${feet.map(([sw, bs]) => bs.length ? html`<button class=${cls('rhb-st', bs.some(b => b.on) && 'on')}
        aria-pressed=${bs.some(b => b.on)} onClick=${() => { const on = !bs.some(b => b.on); bs.forEach(b => b.on !== on && onStomp(b.id, on)); }}>
        <i>#${sw}</i><span class="g">${ICON[bs[0].type] || '•'}</span><b>${esc(shortBlockName(bs[0]))}${bs.length > 1 ? ' +' + (bs.length - 1) : ''}</b></button>`
      : html`<span class="rhb-st none"><i>#${sw}</i></span>`)}</div>
    <div class="rhb-row sc">${(row.scenes || []).map((s, i) => html`<button class=${cls('rhb-sc', s.id === c.scene && 'on')} style=${paint(colorOf(row, s.id))}
        aria-pressed=${s.id === c.scene} onClick=${() => onScene(s.id)}><i>${i < 5 ? '#' + (i + 1) : ''}</i><strong>${s.id}</strong><b>${esc(s.name && s.name !== s.id ? s.name : '')}</b></button>`)}</div>
    ${rest.length ? html`<div class="rhb-more">${rest.map(b => html`<button class=${cls(b.on && 'on')} aria-pressed=${b.on} onClick=${() => onStomp(b.id, !b.on)}>${esc(shortBlockName(b))}</button>`)}</div>` : ''}
  </div>`;
}

let _patches = null;
const loadPatches = () => _patches || (_patches = fetch('/api/patches').then(r => r.json()).then(d => d.patches || d).catch(() => { _patches = null; return []; }));
const clean = n => String(n || '').replace(/\s*·\s*[a-z-]+\s*$/i, '');

// ◀ nom ▶ et le choix : la fenêtre RESTE ouverte après un tap — on essaie, on passe au suivant
export function PatchPicker({ row, onPick, busy, rows = 6, cols = 2 }) {
  const [all, setAll] = useState([]);
  const [open, setOpen] = useState(!row.patch);
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  useEffect(() => { _patches = null; loadPatches().then(setAll); }, []);
  useEffect(() => { setOpen(!row.patch); setQ(''); setPage(0); }, [row.key]);
  const mine = all.filter(x => row.patch_roles.includes(x.role || 'guitar')).sort((a, b) => clean(a.name).localeCompare(clean(b.name)));
  const at = mine.findIndex(x => x.id === row.patch);
  const step = d => mine.length && onPick(mine[(at + d + mine.length) % mine.length].id);
  const k = q.trim().toLowerCase();
  const found = !k ? mine : mine.filter(x => [x.name, ...(x.scenes || []).map(s => s.name)].some(t => String(t || '').toLowerCase().includes(k)));
  const n = rows * cols, pages = Math.max(1, Math.ceil(found.length / n)), pg = Math.min(page, pages - 1);
  const sceneHit = x => k && !String(x.name || '').toLowerCase().includes(k) && (x.scenes || []).find(s => String(s.name || '').toLowerCase().includes(k));
  return html`<div class=${cls('rhp', open && 'open')}>
    <div class="rhp-hd">
      <button disabled=${busy || mine.length < 2} onClick=${() => step(-1)} aria-label="previous patch">◀</button>
      <button class=${cls('nm', open && 'on')} aria-expanded=${open} onClick=${() => setOpen(!open)}>${row.patch ? esc(clean(row.patch_name)) : 'Choose a patch'}<small>▾</small></button>
      <button disabled=${busy || mine.length < 2} onClick=${() => step(1)} aria-label="next patch">▶</button>
    </div>
    ${open ? html`<div class="rhp-pop">
      <div class="rhp-s"><input placeholder="Search a patch or a scene" aria-label="Search a patch or a scene" value=${q} onInput=${e => { setQ(e.target.value); setPage(0); }} />
        <button onClick=${() => setOpen(false)} disabled=${!row.patch}>Done</button></div>
      <div class="rhp-l" style=${`--rows:${rows};--cols:${cols}`}>${found.slice(pg * n, pg * n + n).map(x => html`<button class=${cls(x.id === row.patch && 'on')} disabled=${busy}
        onClick=${() => onPick(x.id)}><b>${esc(clean(x.name))}</b>${sceneHit(x) ? html`<small>${esc(sceneHit(x).name)}</small>` : ''}</button>`)}
        ${!found.length ? html`<p>No patch for this instrument.</p>` : ''}</div>
      <div class="rhp-pg"><button disabled=${!pg} onClick=${() => setPage(pg - 1)} aria-label="previous page">‹</button><span>${pg + 1} / ${pages}</span>
        <button disabled=${pg >= pages - 1} onClick=${() => setPage(pg + 1)} aria-label="next page">›</button></div>
    </div>` : ''}
  </div>`;
}
