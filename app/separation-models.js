// SPDX-License-Identifier: GPL-3.0-or-later
// §4.3 (décision du mainteneur, 2026-11-30) : golem installe un programme libre en un geste, puis affiche le catalogue
// DE CE PROGRAMME tel qu'il le rend — sans trier, classer ni recommander — et lance SON téléchargement pour la ligne
// touchée. Aucun nom de modèle n'est écrit ici : ils arrivent du programme, à l'écran de cette machine seulement.
import { html, useState, useEffect, post, cls } from './lib.js';

const RUNNING = ['starting', 'venv', 'pip', 'check', 'download'];
const why = e => (e && e.body && e.body.why) || (e && e.message) || 'failed';

// l'état du travail d'installation (un à la fois), relu chaque seconde tant qu'il tourne
function useJob(onEnd) {
  const [st, setSt] = useState(null);
  const load = () => fetch('/api/separation/program-install').then(r => r.json()).then(d => { setSt(d); return d; }).catch(() => null);
  useEffect(() => { load(); }, []);
  const running = st && RUNNING.includes(st.job.phase);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => load().then(d => { if (d && !RUNNING.includes(d.job.phase) && onEnd) onEnd(d); }), 1000);
    return () => clearInterval(t);
  }, [running]);
  return [st, load, running];
}

const JobLine = ({ job, onCancel }) => html`<div class="sw-job">
  <span class="sw-job__ph">${{ starting: 'Starting…', venv: 'Preparing…', pip: 'Installing…', check: 'Checking…', download: 'Downloading…' }[job.phase] || ''}
    ${job.pct != null && job.phase === 'download' ? html` <b>${job.pct} %</b>` : ''}</span>
  <code class="sw-job__ln">${job.line || ''}</code>
  <button class="mini" onClick=${onCancel}>Cancel</button></div>`;

// ── ② « Where is the program? » : les programmes que golem sait installer et qui ne sont pas encore là ──────────────
export function ProgramInstall({ found, onInstalled }) {
  const [st, load, running] = useJob(d => { if (d.job.phase === 'done' && d.job.kind === 'program') onInstalled && onInstalled(); });
  const [variant, setVariant] = useState({});
  const [err, setErr] = useState('');
  if (!st) return '';
  const todo = st.programs.filter(p => p.installable && !p.path && !(found || []).some(f => f.id === p.id && f.managed));
  if (!todo.length) return '';
  const start = async p => {
    setErr('');
    try { await post('/api/separation/program-install', { id: p.id, variant: variant[p.id] || (p.variants[0] || {}).id }); load(); }
    catch (e) { setErr(why(e)); }
  };
  return html`<div class="sw-inst">${todo.map(p => {
    const mine = running && st.job.kind === 'program' && st.job.id === p.id;
    const vid = variant[p.id] || (p.variants[0] || {}).id;
    const v = p.variants.find(x => x.id === vid) || {};
    const other = (found || []).some(f => f.id === p.id);
    return html`<div class="sw-eng sw-inst__it">
      <span class="sw-ic">⇩</span><b>${p.name}</b>
      <span class="muted">${other ? 'or a copy golem installs and keeps up to date' : 'golem can install it for you'} · ${p.licence}</span>
      ${mine ? html`<${JobLine} job=${st.job} onCancel=${() => post('/api/separation/program-install/cancel', {}).then(load)} />` : html`
        <span class="sw-inst__go">
          ${p.variants.length > 1 ? p.variants.map(x => html`<button class=${cls('sw-st', x.id === vid && 'keep')}
              onClick=${() => setVariant({ ...variant, [p.id]: x.id })}>${x.label}</button>`) : ''}
          <button class="mini primary" disabled=${running} onClick=${() => start(p)}>Install${v.size_gb ? ` · about ${v.size_gb} GB` : ''}</button></span>`}
      ${!mine && st.job.id === p.id && st.job.kind === 'program' && st.job.phase === 'failed' ? html`<span class="warnish sw-small">${st.job.error}</span>` : ''}
    </div>`; })}
    ${err ? html`<span class="warnish sw-small">${err}</span>` : ''}
    <small class="muted">Downloaded from the Python package index into golem's own folder — nothing else on this computer changes. It takes several minutes.</small>
  </div>`;
}

// ── ③ le champ Model : la liste DU PROGRAMME ─────────────────────────────────────────────────────────────────────────
export function ModelPicker({ recipeId, program, modelsDir, onUse, onClose }) {
  const [cat, setCat] = useState(null);
  const [q, setQ] = useState('');
  const [group, setGroup] = useState('');
  const [err, setErr] = useState('');
  const read = fresh => post('/api/separation/models', { id: recipeId, program, models_dir: modelsDir || '', fresh: !!fresh })
    .then(setCat).catch(e => setCat({ why: why(e) }));
  const [st, load, running] = useJob(() => read());
  useEffect(() => { read(); }, [recipeId, program, modelsDir]);
  const act = async (path, m) => {
    setErr('');
    try { await post(path, { id: recipeId, program, models_dir: modelsDir || '', filename: m.filename }); load(); read(); }
    catch (e) { setErr(why(e)); }
  };
  const groups = cat && cat.models ? [...new Set(cat.models.map(m => m.group).filter(Boolean))] : [];
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const list = cat && cat.models ? cat.models.filter(m => (!group || m.group === group || (group === '✓' && m.installed))
    && words.every(w => (m.name + ' ' + m.filename + ' ' + m.stems.join(' ')).toLowerCase().includes(w))) : [];
  const job = st && st.job;
  return html`<div class="sw-browse sw-models">
    <div class="sep-row"><input class="sw-field" spellcheck="false" placeholder="Search — a name, or a stem (vocals, drums…)"
        value=${q} onInput=${e => setQ(e.target.value)} />
      <button class="mini" onClick=${onClose}>Close</button></div>
    ${groups.length ? html`<div class="sep-row sw-models__g">
      <button class=${cls('sw-st', !group && 'keep')} onClick=${() => setGroup('')}>All</button>
      <button class=${cls('sw-st', group === '✓' && 'keep')} onClick=${() => setGroup('✓')}>Installed</button>
      ${groups.map(g => html`<button class=${cls('sw-st', group === g && 'keep')} onClick=${() => setGroup(g)}>${g}</button>`)}
      <span class="grow"></span><small class="muted">${cat.models.length} in the program's list</small></div>` : ''}
    ${job && running && job.kind === 'model' ? html`<${JobLine} job=${job} onCancel=${() => post('/api/separation/program-install/cancel', {}).then(load)} />` : ''}
    ${err || (job && job.kind === 'model' && job.phase === 'failed') ? html`<span class="warnish sw-small">${err || job.error}</span>` : ''}
    <div class="sw-browse__list sw-models__list">
      ${!cat ? html`<span class="muted">asking the program for its list…</span>` : cat.why ? html`<span class="warnish">${cat.why}</span>
          <button class="mini" onClick=${() => { setCat(null); read(true); }}>Try again</button>`
      : !list.length ? html`<span class="muted">nothing matches</span>`
      : list.map(m => { const dl = running && job.kind === 'model' && job.model === m.filename;
        return html`<div class=${cls('sw-model', m.installed && 'on')}>
          <span class="sw-model__n"><b>${m.name}</b><small class="muted">${m.stems.join(' · ')}</small></span>
          ${m.installed ? html`<button class="mini primary" onClick=${() => onUse(m.filename, cat.models_dir)}>Use</button>
              <button class="mini" disabled=${running} onClick=${() => act('/api/separation/models/remove', m)}>Remove</button>`
            : dl ? html`<span class="muted sw-small">${job.pct != null ? job.pct + ' %' : '…'}</span>`
            : html`<button class="mini" disabled=${running} onClick=${() => act('/api/separation/models/download', m)}>Install</button>`}
        </div>`; })}
    </div>
    <small class="muted">This is the list the program publishes, in its own order — golem does not choose or rank. Each model has its own licence: check it before you use it.</small>
  </div>`;
}
