// SPDX-License-Identifier: GPL-3.0-or-later
// LE RACK DE SORTIE sous les tranches du mixer de /live (contrat docs/output-stage.md, maquette B choisie le 2026-11-28).
//
// Une rangée d'unités 1U — Room EQ, Comp, Limit │ Reverb, Delay — puis Dim −20 · Mono · Mute all. Jamais des pédales :
// des golem-fx jouent derrière, mais le musicien règle « sa salle », pas une chaîne d'effets. Un tap sur une unité ouvre
// sa FICHE en tiroir par-dessus le bas des tranches : On/Off (le limiteur : toujours), les presets d'usine, les tiens
// (« ＋ Save as… », appui long = renommer / effacer), trois ou quatre commandes, une note d'une ligne.
//
// CE QUE CET ÉCRAN NE FAIT PAS : il ne règle rien par morceau (l'état est par carte et paire, config/mixer.json), il ne
// garde ni le Dim, ni le Mono, ni le Mute all (momentanés — un redémarrage les relâche).
import { html, useState, useRef, useEffect, post, del, cls, esc, longPress, lpFired } from './lib.js';

const INS = ['eq', 'comp', 'lim'], AUXU = ['reverb', 'delay'];
const SHORT = { eq: 'ROOM EQ', comp: 'COMP', lim: 'LIMIT', reverb: 'REVERB', delay: 'DELAY' };
const NOTE = {
  eq: 'Belongs to this card’s output — the next song does not change it. No latency added.',
  comp: 'Off by default: with a drummer it pumps the click and the backing. Useful for a duo or an acoustic set.',
  lim: 'Always on — it protects the card and your ears. No lookahead: it adds no latency. Working often? Lower the trims.',
  reverb: 'Each strip sends its share — the click stays dry, the backing too unless you raise it. The dry sound gets no latency.',
  delay: 'Quarter, dotted eighth and 1/8 follow the song’s tempo; Slap and Doubler are fixed times.',
};
const sgn = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v);
const fmtDb = v => (v == null ? '' : v <= -60 ? '−∞' : sgn(Math.round(v * 10) / 10));

// ce que l'afficheur d'une unité montre : le preset (ou « custom »), puis UNE valeur
function lcd(u, st, tele) {
  if (!st) return ['', ''];
  const v = st.v || {};
  const name = st.preset_name || 'custom';
  if (u === 'lim') return [fmtDb(v.ceiling) + ' dB', tele ? 'GR ' + (tele.gr || 0).toFixed(1) : ''];
  if (!st.on) return ['off', ''];
  if (u === 'eq') return [name, v.low_cut && v.low_cut !== 'off' ? v.low_cut : (v.tilt ? 'tilt ' + sgn(v.tilt) : '')];
  if (u === 'comp') return [name, v.amount ? '−' + v.amount + ' dB' : ''];
  return [name, fmtDb(v.return)];
}

// la courbe de l'EQ de salle, dessinée d'après ses trois commandes (une forme lisible, pas une mesure)
function eqPath(v, w = 330, h = 92) {
  const lc = v.low_cut === 'off' ? 0 : +v.low_cut, tilt = +v.tilt || 0, boom = +v.boom || 0;
  const pts = [];
  for (let i = 0; i <= 60; i++) {
    const f = 20 * Math.pow(1000, i / 60);                       // 20 Hz … 20 kHz
    let g = tilt * Math.log10(f / 1000) / Math.log10(20);         // ±tilt aux extrémités, 0 à 1 kHz
    g += boom * Math.exp(-Math.pow(Math.log2(f / 150), 2) * 1.5);
    if (lc) g += 12 * Math.log2(Math.min(1, f / lc)) * 1;         // 12 dB/oct sous la coupure
    const x = i / 60 * w, y = h / 2 - Math.max(-18, Math.min(18, g)) * (h / 2 - 4) / 18;
    pts.push((i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1));
  }
  return pts.join(' ');
}

// curseur horizontal tactile : envoi ~7/s pendant le geste, envoi final garanti au relâchement
function HSlider({ c, value, onChange, disabled }) {
  const ref = useRef(null);
  const th = useRef({ t: 0, timer: null, last: null });
  const auto = value === 'auto';
  const v = auto ? c.min : +value;
  const pct = (v - c.min) / (c.max - c.min) * 100;
  const at = x => {
    const r = ref.current.getBoundingClientRect();
    const f = Math.max(0, Math.min(1, (x - r.left) / r.width));
    const raw = c.min + f * (c.max - c.min);
    return Math.round(raw / c.step) * c.step;
  };
  const send = (val, final) => {
    const t = th.current; t.last = val;
    const now = Date.now();
    if (final || now - t.t > 140) { t.t = now; clearTimeout(t.timer); t.timer = null; onChange(val, final); }
    else if (!t.timer) t.timer = setTimeout(() => { t.timer = null; t.t = Date.now(); onChange(t.last, false); }, 150);
  };
  const down = e => {
    if (disabled) return;
    const el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    send(at(e.clientX), false);
    const move = ev => send(at(ev.clientX), false);
    const up = ev => { send(at(ev.clientX), true); el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up); };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', up);
  };
  const zero = c.min < 0 && c.max > 0 ? (-c.min) / (c.max - c.min) * 100 : null;
  return html`<span class=${cls('lrk-sl', disabled && 'off', auto && 'auto')} ref=${ref} onPointerDown=${down}>
    ${zero != null && html`<i class="lrk-z" style=${`left:${zero}%`} />`}
    <b style=${`left:calc(${pct}% - 8px)`} /></span>`;
}

function valText(c, v) {
  if (v === 'auto') return 'auto';
  if (c.hint && c.unit === '') return v <= (c.min + c.max) / 2 - 10 ? c.hint[0] : v >= (c.min + c.max) / 2 + 10 ? c.hint[1] : 'neutral';
  if (c.id === 'return') return fmtDb(v) + ' dB';
  const n = Math.abs(v) < 10 && c.step < 1 ? (+v).toFixed(1) : String(Math.round(v));
  return (c.unit === 'dB' && v > 0 ? '+' : '') + n.replace('-', '−') + (c.unit ? ' ' + c.unit : '');
}

function Control({ c, value, onSet, disabled }) {
  if (c.kind === 'enum') {
    return html`<span class="lrk-chips">${c.options.map((o, i) => html`<button class=${cls('lrk-chip', String(o) === String(value) && 'on')}
      disabled=${disabled} onClick=${() => onSet(o, true)}>${esc(c.labels ? c.labels[i] : String(o))}</button>`)}</span>`;
  }
  if (c.kind === 'bool') {
    return html`<span class="lrk-chips"><button class=${cls('lrk-chip', value && 'on')} disabled=${disabled}
      onClick=${() => onSet(!value, true)}>${value ? 'On' : 'Off'}</button></span>`;
  }
  return html`<${HSlider} c=${c} value=${value} disabled=${disabled} onChange=${(v, final) => onSet(v, final)} />
    ${c.auto && html`<button class=${cls('lrk-chip lrk-auto', value === 'auto' && 'on')} disabled=${disabled}
      onClick=${() => onSet(value === 'auto' ? c.min : 'auto', true)}>auto</button>`}
    <span class="lrk-val">${esc(valText(c, value))}</span>`;
}

// la FICHE d'une unité, en tiroir
function Sheet({ unit, st, dest, rack, onPatch, onClose, onSends, tele, onPresetsChanged }) {
  const [saving, setSaving] = useState(null);           // texte en cours de « Save as… »
  const [editing, setEditing] = useState(null);         // {id, name} : un preset à toi, appui long
  const ctls = (rack.controls || {})[unit] || [];
  const pre = (rack.presets || {})[unit] || { factory: [], mine: [] };
  const aux = AUXU.includes(unit);
  const col = unit === 'lim' ? '#ff5a3c' : aux ? '#b06cf0' : '#3d9be9';
  const v = st.v || {};
  const save = () => {
    const name = (saving || '').trim();
    if (!name) return;
    post('/api/mixer/presets', { unit, name, values: v }).then(r => {
      setSaving(null); onPresetsChanged().then(() => onPatch({ preset: r.preset.id }));
    }).catch(() => {});
  };
  const rename = () => {
    if (!editing || !editing.name.trim()) return;
    fetch('/api/mixer/presets', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ unit, id: editing.id, name: editing.name }) })
      .then(() => { setEditing(null); onPresetsChanged(); }).catch(() => {});
  };
  const remove = () => {
    if (!editing) return;
    del(`/api/mixer/presets?unit=${encodeURIComponent(unit)}&id=${encodeURIComponent(editing.id)}`)
      .then(() => { setEditing(null); onPresetsChanged(); }).catch(() => {});
  };
  const lim = unit === 'lim';
  return html`<div class="lrk-sheet" style=${`--dcol:${col}`} data-doc="live.mixer.rack">
    <div class="lrk-col lrk-main">
      <div class="lrk-row lrk-title">
        <b>${esc((rack.labels || {})[unit] || unit).toUpperCase()} · ${esc(dest.label)}</b>
        ${st.modified && html`<span class="lrk-mod">● modified</span>`}
        <span class="lmx-spacer" />
        ${lim ? html`<span class="lrk-chip on lrk-lock">🔒 Always on</span>`
              : html`<button class=${cls('lrk-chip', st.on && 'on')} onClick=${() => onPatch({ on: !st.on })}>
                  ${st.on ? '● On' : '○ Off'}</button>`}
      </div>
      <div class="lrk-row"><label>Factory</label><span class="lrk-chips lrk-wrap">
        ${pre.factory.map(p => html`<button class=${cls('lrk-chip', st.preset === p.id && 'on')}
          onClick=${() => onPatch({ preset: p.id })}>${esc(p.name)}</button>`)}</span></div>
      <div class="lrk-row"><label>Mine</label><span class="lrk-chips">
        ${lim ? html`<span class="lrk-note">no presets of your own for the safety limiter</span>`
          : editing ? html`<input class="lrk-input" value=${editing.name} maxlength="40"
                onInput=${e => setEditing({ ...editing, name: e.target.value })} onKeyDown=${e => e.key === 'Enter' && rename()} />
              <button class="lrk-chip on" onClick=${rename}>Rename</button>
              <button class="lrk-chip lrk-danger" onClick=${remove}>Delete</button>
              <button class="lrk-chip" onClick=${() => setEditing(null)}>Cancel</button>`
          : saving != null ? html`<input class="lrk-input" placeholder="Name" value=${saving} maxlength="40" autofocus
                onInput=${e => setSaving(e.target.value)} onKeyDown=${e => e.key === 'Enter' && save()} />
              <button class="lrk-chip on" onClick=${save}>Save</button>
              <button class="lrk-chip" onClick=${() => setSaving(null)}>Cancel</button>`
          : html`${pre.mine.map(p => html`<button class=${cls('lrk-chip lrk-mine', st.preset === p.id && 'on')}
                title="hold to rename or delete" ...${longPress(() => setEditing({ id: p.id, name: p.name }))}
                onClick=${() => { if (!lpFired()) onPatch({ preset: p.id }); }}>${esc(p.name)}</button>`)}
              <button class="lrk-chip lrk-save" onClick=${() => setSaving('')}>＋ Save as…</button>`}
      </span></div>
      <div class="lrk-grid">
        ${ctls.map(c => html`<div class=${cls('lrk-c', c.kind === 'enum' && c.options.length > 4 && 'wide')}><span class="lrk-cl">${esc(c.label)}</span>
          <${Control} c=${c} value=${v[c.id]} disabled=${!st.available}
            onSet=${(val, final) => onPatch({ values: { [c.id]: val } }, final)} /></div>`)}
        ${lim && html`<div class="lrk-c"><span class="lrk-cl">Reduction</span>
          <span class="lrk-gr"><b style=${`width:${Math.min(100, ((tele && tele.gr) || 0) / 6 * 100)}%`} /></span>
          <span class="lrk-val">${tele ? (tele.gr || 0).toFixed(1) + ' dB' : '—'}</span></div>`}
      </div>
    </div>
    <div class="lrk-col lrk-side">
      ${unit === 'eq' ? html`<svg class="lrk-curve" viewBox="0 0 330 92" preserveAspectRatio="none">
          <line x1="0" y1="46" x2="330" y2="46" stroke="#2a313b" stroke-dasharray="3 4" />
          <path d=${eqPath(v)} fill="none" stroke=${st.on ? '#3d9be9' : '#4e5865'} stroke-width="2.5" /></svg>`
        : aux ? html`<div class="lrk-auxgo"><button class="lrk-btn lrk-aux" onClick=${() => onSends(unit)}>
            ${unit === 'reverb' ? 'Reverb' : 'Delay'} sends on the faders ›</button></div>`
        : html`<div class="lmx-spacer" />`}
      <div class="lrk-row"><span class="lrk-note">${NOTE[unit]}</span>
        <button class="lrk-btn" onClick=${onClose}>Close</button></div>
    </div>
  </div>`;
}

// la BARRE du rack (sous les tranches) + le tiroir ouvert. `stage` = /api/mixer .rack.
export function RackBar({ stage, tele = {}, view, setView, sheet, setSheet, onChanged }) {
  const dests = (stage && stage.dests) || [];
  const [di, setDi] = useState(0);
  const [local, setLocal] = useState({});                // {unit: état} optimiste
  const [live, setLive] = useState((stage && stage.live) || {});
  const [presets, setPresets] = useState(stage && stage.presets);
  const pending = useRef({});
  if (!stage || !dests.length) return html`<section class="card-panel lmx-foot"><span class="muted">No stereo output pair in
    this card’s patch — the output rack needs one (Soundcard ▸ outputs).</span></section>`;
  const dest = dests[Math.min(di, dests.length - 1)];
  const units = { ...dest.units, ...local };
  const t = tele[dest.pair];
  const rack = { ...stage, presets: presets || stage.presets };

  const patch = (unit, body, final = true) => {
    // optimiste : le geste se voit tout de suite ; la réponse du bridge fait foi
    setLocal(l => {
      const cur = { ...(l[unit] || units[unit]) };
      if (body.on != null) cur.on = body.on;
      if (body.values) { cur.v = { ...cur.v, ...body.values }; cur.modified = true; }
      if (body.preset) {
        const p = [...(rack.presets[unit].factory || []), ...(rack.presets[unit].mine || [])].find(x => x.id === body.preset);
        if (p) { cur.v = { ...cur.v, ...p.v }; cur.preset = p.id; cur.preset_name = p.name; cur.modified = false; }
      }
      return { ...l, [unit]: cur };
    });
    const seq = (pending.current[unit] || 0) + 1;
    pending.current[unit] = seq;
    post('/api/mixer/rack', { key: dest.key, unit, ...body }).then(r => {
      if (pending.current[unit] === seq && final && r && r.unit) setLocal(l => ({ ...l, [unit]: r.unit }));
    }).catch(() => {});
  };
  const togglePower = (u, e) => {
    e.stopPropagation();
    if (u === 'lim' || !units[u].available) return;
    patch(u, { on: !units[u].on });
  };
  const setLiveKey = (k) => {
    const nv = !live[k];
    setLive(l => ({ ...l, [k]: nv }));
    post('/api/mixer/live', { [k]: nv }).then(r => setLive(r.live || {})).catch(() => {});
  };
  const reloadPresets = () => fetch('/api/mixer').then(r => r.json()).then(d => {
    setPresets((d.rack || {}).presets); onChanged && onChanged(); return d;
  });
  const shown = [...INS, ...AUXU].filter(u => units[u] && units[u].available);
  const leds = [0.5, 1.5, 3, 6].map((th, i) => (t && t.gr >= th) ? (i < 2 ? 'g' : i < 3 ? 'y' : 'r') : '');

  return html`
    ${sheet && units[sheet] && html`<${Sheet} unit=${sheet} st=${units[sheet]} dest=${dest} rack=${rack} tele=${t}
      onPatch=${(b, final) => patch(sheet, b, final)} onClose=${() => setSheet(null)}
      onSends=${u => { setSheet(null); setView(u); }} onPresetsChanged=${reloadPresets} />`}
    <section class="lrk-bar">
      <button class="lrk-lbl" disabled=${dests.length < 2} onClick=${() => { setDi((di + 1) % dests.length); setLocal({}); }}
        title=${dests.length > 1 ? 'next output' : ''}>
        <b>${esc(dest.label)}<br />RACK</b>
        <span class="lrk-leds" title="limiter gain reduction">${leds.map(c => html`<u class=${c} />`)}</span>
      </button>
      ${shown.map((u, i) => {
        const st = units[u];
        const [a, b] = lcd(u, st, t);
        const aux = AUXU.includes(u);
        return html`${aux && i > 0 && !AUXU.includes(shown[i - 1]) && html`<span class="lrk-vsep" />`}
          <div class=${cls('lrk-u', st.on && 'on', u === 'lim' && 'lock', aux && 'aux',
              (sheet === u || view === u) && 'sel')} role="button" onClick=${() => setSheet(sheet === u ? null : u)}>
            <button class="lrk-pwr" aria-label=${u === 'lim' ? 'always on' : (st.on ? 'switch off' : 'switch on')}
              onClick=${e => togglePower(u, e)} />
            <span class="lrk-nm"><b>${SHORT[u]}</b></span>
            <span class="lrk-lcd">${esc(a)}${b && html`<em>${esc(b)}</em>`}</span>
          </div>`;
      })}
      <div class="lrk-mini">
        <button class=${cls(live.dim && 'on')} onClick=${() => setLiveKey('dim')}>DIM −20</button>
        <button class=${cls(live.mono && 'on')} onClick=${() => setLiveKey('mono')}>MONO</button>
        <button class=${cls(live.mute_all && 'on', 'lrk-muteall')} onClick=${() => setLiveKey('mute_all')}>MUTE ALL</button>
      </div>
    </section>
`;
}

// la mesure du limiteur (golem_bus.jsfx -> /api/mixer/meter), deux fois par seconde tant que le mixer est ouvert
export function useLimiterMeter(initial) {
  const [tele, setTele] = useState(initial || {});
  useEffect(() => {
    let on = true;
    const tick = () => fetch('/api/mixer/meter').then(r => r.json()).then(d => { if (on) setTele(d.telemetry || {}); }).catch(() => {});
    tick();
    const t = setInterval(tick, 500);
    return () => { on = false; clearInterval(t); };
  }, []);
  return tele;
}
