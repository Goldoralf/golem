// SPDX-License-Identifier: GPL-3.0-or-later
// LA RÉPÈTE SUR L'ÉCRAN DU GOLEM (docs/rehearsal.md, maquette mockups/rehearsal.html) : les joueurs et leur patch, la
// structure, puis le tableau « Make it a song » — une ligne par patch, une colonne par section, et en bas le futur preset.
import { html, useState, useEffect, cls, esc, go, api } from './lib.js';
import { useConfirm } from './confirm-modal.js';
import { shortBlockName } from './designer-model.js';
import { useRehearsal, PlayerBoard, PatchPicker, colorOf, paint, whoOf, ROLE_TAG, errOf } from './rehearsal-board.js';

const NAMES = ['Intro', 'Verse', 'Pre-chorus', 'Chorus', 'Bridge', 'Solo', 'Breakdown', 'Outro'];
const COLS = 5;                                   // sections à l'écran ; au-delà, des pages
const ROWS = 5;                                   // joueurs dans le tableau
const stompsOf = c => (c.blocks || []).filter(b => b.foot && b.on).map(shortBlockName).join(' + ') || 'no stomp';

function Overlay({ title, sub, onClose, children }) {
  useEffect(() => { const k = e => e.key === 'Escape' && onClose(); addEventListener('keydown', k); return () => removeEventListener('keydown', k); }, [onClose]);
  return html`<div class="rh-ov" onClick=${e => e.target.classList.contains('rh-ov') && onClose()}>
    <div class="rh-card" role="dialog" aria-modal="true" aria-label=${title}>
      <div class="rh-chd"><h2>${title}</h2><em>${sub || ''}</em><button onClick=${onClose}>Close</button></div>${children}</div></div>`;
}

const Pages = ({ at, n, set, what }) => n > 1 ? html`<span class="rh-pg"><button disabled=${!at} onClick=${() => set(at - 1)} aria-label=${'previous ' + what}>‹</button>
  ${at + 1} / ${n}<button disabled=${at >= n - 1} onClick=${() => set(at + 1)} aria-label=${'next ' + what}>›</button></span>` : '';

function PlayerCard({ row, foot, onOpen }) {
  return html`<button class=${cls('rh-pl', !row.patch && 'none')} style=${row.patch ? paint(colorOf(row, row.scene)) : ''} onClick=${onOpen}>
    <i>${row.patch ? row.scene : '+'}</i>
    <span><b>${esc(whoOf(row))}</b><small>${row.patch ? esc(row.patch_name) : 'choose a patch'}</small></span>
    <span class="r"><b>${row.patch ? row.mute ? 'Silent' : esc(row.scene_name || 'Scene ' + row.scene) : ''}</b><small>${foot ? 'pedalboard' : ROLE_TAG[row.role] + ' · ' + row.input}</small></span></button>`;
}

function PlayerSheet({ R, row, foot, onClose }) {
  const p = b => R.act('player/' + row.key, b);
  return html`<${Overlay} title=${esc(whoOf(row))} sub=${row.input} onClose=${onClose}>
    <${PatchPicker} row=${row} busy=${R.busy} onPick=${id => p({ patch: id })} rows=${5} cols=${3} />
    ${row.patch ? html`<${PlayerBoard} row=${row} onScene=${s => p({ scene: s })} onStomp=${(b, on) => p({ stomp: b, on })} />` : ''}
    ${R.err ? html`<p class="rh-err" role="alert">${esc(R.err)}</p>` : ''}
    ${row.patch ? html`<div class="rh-act">
      ${foot ? html`<span class="rh-note">The pedalboard plays this patch.</span>` : html`<button onClick=${() => p({ foot: true })}>Give the pedalboard</button>`}
      <button onClick=${async () => { if (await p({ patch: null })) onClose(); }}>Remove this patch</button></div>` : ''}
  <//>`;
}

function CellSheet({ R, sec, first, row, onClose }) {
  const c = sec.cells[row.key];
  const edit = b => R.act('section', { op: 'cell', id: sec.id, player: row.key, ...b });
  return html`<${Overlay} title=${esc(row.patch_name)} sub=${'in ' + sec.name} onClose=${onClose}>
    <div class=${cls('rh-cellb', c.mute && 'mute')}><${PlayerBoard} row=${row} cell=${c} onScene=${s => edit({ scene: s })} onStomp=${(b, on) => edit({ stomp: b, on })} /></div>
    ${R.err ? html`<p class="rh-err" role="alert">${esc(R.err)}</p>` : ''}
    <div class="rh-act">
      <button class=${cls(c.mute && 'on')} aria-pressed=${c.mute} onClick=${() => edit({ mute: !c.mute })}>Silent in this section</button>
      <button disabled=${first} onClick=${() => edit({ previous: true })}>Same as the previous section</button>
      <button onClick=${() => edit({ all: true })}>Use in every section</button></div>
  <//>`;
}

function SongTable({ R, v, rows, onBack }) {
  const [cell, setCell] = useState(null);
  const [cp, setCp] = useState(0);
  const [rp, setRp] = useState(0);
  const [title, setTitle] = useState('');
  const [kind, setKind] = useState(null);
  const [made, setMade] = useState(null);
  const [saving, setSaving] = useState(false);
  const secs = v.sections, nc = Math.ceil(secs.length / COLS), nr = Math.ceil(rows.length / ROWS);
  const view = secs.slice(cp * COLS, cp * COLS + COLS);
  const over = v.scenes.length > v.max_scenes;
  const why = over ? `${v.scenes.length} different sounds, a preset holds ${v.max_scenes}: make two sections alike` : !title.trim() ? 'Name the song' : !kind ? 'Say if it is a cover or an original' : '';
  const create = async () => { setSaving(true);
    try { setMade(await api('/api/rehearsal/song', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title, kind }) })); }
    catch (e) { R.setErr(errOf(e)); } finally { setSaving(false); } };
  const play = async () => { try { await api('/api/arrangement', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'select', song: made.song }) }); go('live'); }
    catch (e) { R.setErr(errOf(e)); } };
  const sel = cell && secs.find(s => s.id === cell.sec), selRow = cell && rows.find(r => r.key === cell.key);
  return html`<div class="rh">
    <div class="rh-hd"><input class="rh-title" placeholder="Name the song" aria-label="Song name" maxlength="80" value=${title} onInput=${e => setTitle(e.target.value)} />
      <span class="tb-seg" role="group" aria-label="Kind">${[['original', 'Original'], ['cover', 'Cover']].map(([k, l]) => html`<button class=${cls(kind === k && 'on')} aria-pressed=${kind === k} onClick=${() => setKind(k)}>${l}</button>`)}</span>
      <span class="sp"></span><button onClick=${onBack}>Back</button>
      <button class="primary" disabled=${!!why || saving} title=${why} onClick=${create}>Create the song</button></div>
    <div class="rh-tb" style=${'--n:' + view.length}>
      <div class="h"><b>Patch</b><small><${Pages} at=${rp} n=${nr} set=${setRp} what="players" /></small></div>
      ${view.map(s => html`<div class="h"><b>${esc(s.name)}</b><small>${s.bars} bars</small></div>`)}
      ${rows.slice(rp * ROWS, rp * ROWS + ROWS).map(r => html`<div class="p"><em>${ROLE_TAG[r.role]}</em><span><b>${esc(r.patch_name)}</b><small>${esc(whoOf(r))}</small></span></div>
        ${view.map(s => { const c = s.cells[r.key]; return !c ? html`<span></span>` : html`<button class=${cls('c', c.mute && 'mute', c.check && 'check')} style=${'--c:' + colorOf(r, c.scene)}
          disabled=${!v.can_edit} onClick=${() => setCell({ sec: s.id, key: r.key })}><strong>${c.mute ? '–' : c.scene}</strong><span><b>${c.mute ? 'Silent' : esc(c.scene_name || 'Scene ' + c.scene)}</b><small>${c.mute ? '' : esc(stompsOf(c))}</small></span></button>`; })}`)}
    </div>
    <div class="rh-tb out" style=${'--n:' + view.length}>
      <div class="p"><span><b>New preset</b><small class=${cls(over && 'bad')}>${v.scenes.length} of ${v.max_scenes} scenes</small></span></div>
      ${view.map(s => html`<div class="o"><strong>${s.preset_scene}</strong><span><b>Scene ${s.preset_scene}</b><small>${rows.map(r => { const c = s.cells[r.key]; return !c || c.mute ? '–' : c.scene; }).join(' ')}</small></span></div>`)}
    </div>
    <div class="rh-ft">${R.err ? html`<span class="rh-err" role="alert">${esc(R.err)}</span>` : html`<span>${why ? why + '.' : 'The patches are copied into the song: changing them later does not change it.'} ${secs.some(s => rows.some(r => (s.cells[r.key] || {}).check)) ? html`<b class="dash">Dashed: check this cell, the patch changed since.</b>` : ''}</span>`}
      <${Pages} at=${cp} n=${nc} set=${setCp} what="sections" /></div>
    ${sel && selRow && sel.cells[selRow.key] ? html`<${CellSheet} R=${R} sec=${sel} first=${secs[0].id === sel.id} row=${selRow} onClose=${() => setCell(null)} />` : ''}
    ${made ? html`<${Overlay} title="The song is ready" sub=${''} onClose=${() => setMade(null)}>
      <p>“${esc(made.name)}” has ${made.scenes} scene${made.scenes > 1 ? 's' : ''} and ${secs.length} section${secs.length > 1 ? 's' : ''}. It is in Songs, and its preset is in the Designer.</p>
      <div class="rh-act"><button class="primary" onClick=${play}>Load the song</button><button onClick=${() => { setMade(null); onBack(); }}>Keep exploring</button></div><//>` : ''}
  </div>`;
}

export function RehearsalSession({ rig }) {
  const st = rig.state || {};
  const R = useRehearsal(st);
  const [ask, confirmEl] = useConfirm();
  const [open, setOpen] = useState(null);           // le joueur dont le pédalier est ouvert
  const [sel, setSel] = useState(null);
  const [page, setPage] = useState(0);
  const [table, setTable] = useState(false);
  const [names, setNames] = useState(null);         // « add » ou l'id d'une section à renommer
  const v = R.v;
  if (!v) return html`<div class="rh rh-empty"><p>${R.err || 'Loading…'}</p></div>`;
  if (!v.allowed) return html`<div class="rh rh-empty"><h2>${esc((st.mode || {}).name || 'This mode')} plays a preset</h2>
    <p>Each section sets everyone's sound here. Switch to Rehearsal to explore.</p><button class="primary" onClick=${() => go('system/mode')}>Open the modes</button></div>`;
  if (!v.open) return html`<div class="rh rh-empty"><h2>Start from the sounds</h2>
    <p>Each player picks a patch and explores it. When a structure appears, it becomes a song.</p>
    <button class="primary" disabled=${R.busy || !v.players.length} onClick=${() => R.act('start')}>Start a rehearsal</button>
    ${!v.players.length ? html`<p>No input has an instrument yet. Set them in Settings ▸ Gear.</p>` : ''}
    ${R.err ? html`<p class="rh-err" role="alert">${esc(R.err)}</p>` : ''}</div>`;
  const rows = v.players.filter(p => p.patch);
  if (table && v.sections.length && rows.length) return html`<${SongTable} R=${R} v=${v} rows=${rows} onBack=${() => setTable(false)} />`;
  const row = v.players.find(p => p.key === open);
  const secs = v.sections, cur = secs.find(s => s.id === sel) || secs[secs.length - 1];
  const pages = Math.max(1, Math.ceil((secs.length + 1) / COLS)), pg = Math.min(page, pages - 1);
  const S = b => R.act('section', b);
  const pickName = async n => { const t = names; setNames(null);
    const r = t === 'add' ? await S({ op: 'add', name: n, bars: 8, after: cur && cur.id }) : await S({ op: 'set', id: t, name: n });
    if (r && t === 'add') { const i = cur ? r.sections.findIndex(s => s.id === cur.id) + 1 : r.sections.length - 1; setSel(r.sections[i].id); setPage(Math.floor(i / COLS)); } };
  const move = async by => { const r = await S({ op: 'move', id: cur.id, by }); if (r) setPage(Math.floor(r.sections.findIndex(s => s.id === cur.id) / COLS)); };
  const discard = async () => { if (await ask({ title: 'Discard this rehearsal?', body: 'The players’ choices and the sections are forgotten. Patches, songs and takes are kept.', ok: 'Discard', danger: true })) { await R.act('discard'); setSel(null); } };
  const shown = secs.slice(pg * COLS, pg * COLS + COLS);
  return html`<div class="rh">
    <div class="rh-hd"><h1>Rehearsal</h1><em>${secs.length ? `${secs.length} section${secs.length > 1 ? 's' : ''} · ${secs.reduce((a, s) => a + s.bars, 0)} bars` : rows.length ? v.can_edit ? 'Play, then add the first section.' : 'The structure is fixed in this mode.' : 'Tap a player to choose a patch.'}</em>
      <span class="sp"></span><${Pages} at=${pg} n=${pages} set=${setPage} what="sections" />
      <button onClick=${discard}>Discard</button>${v.can_edit ? html`<button disabled=${!v.can_undo} onClick=${() => S({ op: 'undo' })}>Undo</button>` : ''}
      <button class="primary" disabled=${!secs.length || !rows.length} onClick=${() => setTable(true)}>Make it a song</button></div>
    <div class="rh-secs">${shown.map((s, i) => html`<button class=${cls('rh-sec', cur && s.id === cur.id && 'on')} aria-pressed=${!!cur && s.id === cur.id} onClick=${() => setSel(s.id)}>
        <small>${pg * COLS + i + 1}</small><b>${esc(s.name)}</b><small>${s.bars} bars</small></button>`)}
      ${shown.length < COLS && v.can_edit ? html`<button class="rh-sec add" disabled=${!rows.length || R.busy} onClick=${() => setNames('add')}>+ Section<small>${rows.length ? 'keeps what you play now' : ''}</small></button>` : ''}</div>
    ${cur && !v.can_edit ? html`<div class="rh-tool"><b>${esc(cur.name)}</b><span class="rh-note">The structure is fixed in this mode.</span><span class="sp"></span>
      <button onClick=${() => R.act('listen', { id: cur.id })}>Listen</button></div>` : cur ? html`<div class="rh-tool"><button class="nm" onClick=${() => setNames(cur.id)}>${esc(cur.name)} ▾</button>
      <button aria-label="fewer bars" disabled=${cur.bars <= 1} onClick=${() => S({ op: 'set', id: cur.id, bars: cur.bars - 1 })}>−</button><b>${cur.bars} bars</b>
      <button aria-label="more bars" onClick=${() => S({ op: 'set', id: cur.id, bars: cur.bars + 1 })}>+</button><span class="sp"></span>
      <button onClick=${() => R.act('listen', { id: cur.id })} title="everyone takes the sound of this section">Listen</button>
      <button onClick=${() => S({ op: 'capture', id: cur.id })} title="this section takes what everyone plays now">Use the sounds of now</button>
      <button aria-label="move earlier" disabled=${secs[0].id === cur.id} onClick=${() => move(-1)}>◀</button><button aria-label="move later" disabled=${secs[secs.length - 1].id === cur.id} onClick=${() => move(1)}>▶</button>
      <button onClick=${() => S({ op: 'copy', id: cur.id })}>Copy</button><button onClick=${() => { S({ op: 'remove', id: cur.id }); setSel(null); }}>Remove</button></div>` : ''}
    <div class=${cls('rh-pls', v.players.length > 8 && 'many')}>${v.players.map(p => html`<${PlayerCard} row=${p} foot=${v.foot === p.key} onOpen=${() => setOpen(p.key)} />`)}</div>
    ${!v.playing && rows.length ? html`<div class="rh-tool"><span class="rh-note">${esc(st.preset_name || 'Another sound')} is playing, not this rehearsal.</span><span class="sp"></span>
      <button class="primary" disabled=${R.busy} onClick=${() => R.act('start')}>Play the rehearsal</button></div>` : ''}
    <div class="rh-ft">${R.err || v.error ? html`<span class="rh-err" role="alert">${esc(R.err || v.error)}</span>` : html`<span>${v.alone ? 'Each player changes only their own sound, patch included: the others keep playing.' : 'Each player changes only their own sound. Loading another patch cuts the whole band for a moment: best done between two songs.'}</span>`}</div>
    ${row ? html`<${PlayerSheet} R=${R} row=${row} foot=${v.foot === row.key} onClose=${() => setOpen(null)} />` : ''}
    ${names ? html`<${Overlay} title=${names === 'add' ? 'New section' : 'Rename the section'} onClose=${() => setNames(null)}>
      <div class="rh-names">${NAMES.map(n => html`<button onClick=${() => pickName(n)}>${n}</button>`)}</div>
      <form class="rhp-s" onSubmit=${e => { e.preventDefault(); const n = e.target.elements.n.value.trim(); if (n) pickName(n); }}>
        <input name="n" maxlength="40" placeholder="Another name" aria-label="Another name" /><button type="submit">OK</button></form><//>` : ''}
    ${confirmEl}
  </div>`;
}
