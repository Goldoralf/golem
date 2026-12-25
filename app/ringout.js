// SPDX-License-Identifier: GPL-3.0-or-later
// Le panneau RING OUT de l'anti-larsen (golem-fx 0.8.5, README de gfx-suppressor « As coded » §4-5), sous les potards.
// « Ring out » verrouille `learn` sur le plugin (POST /api/gfx/ringout : jamais stocké dans le patch) et lit les crans
// que le plugin trouve (/api/meters/read). Le musicien monte la sono jusqu'au larsen, puis « Stop ». « Keep » recopie
// les crans collants dans la banque Fixed par onParam — le chemin d'édition du Designer, donc la salle est gardée avec
// la lane. Quitter la feuille arrête le ring out. La logique est dans ringout-model.mjs.
import { html, useState, useEffect } from './lib.js';
import { stickyNotches, fixedBank, planKeep, planForget } from './ringout-model.mjs';

const post = (block, on) => fetch('/api/gfx/ringout', { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ block, on }) }).then(r => r.json()).catch(() => ({ ok: false, error: 'golem did not answer' }));

const fmtHz = hz => hz >= 1000 ? (hz / 1000).toFixed(2) + ' kHz' : Math.round(hz) + ' Hz';

export function RingOut({ blockId, params, onParam }) {
  const [on, setOn] = useState(false);
  const [err, setErr] = useState(null);
  const [notches, setNotches] = useState([]);
  const [said, setSaid] = useState(null);

  useEffect(() => {
    if (!on) return undefined;
    let live = true;
    const t = setInterval(() => fetch('/api/meters/read').then(r => r.json())
      .then(d => { if (live && d && d.vals) setNotches(stickyNotches(d.vals)); }).catch(() => {}), 300);
    return () => { live = false; clearInterval(t); };
  }, [on]);
  // quitter la feuille (ou changer de bloc) relâche `learn`
  useEffect(() => () => { if (on) post(blockId, false); }, [on, blockId]);

  const start = async () => {
    setErr(null); setSaid(null); setNotches([]);
    const r = await post(blockId, true);
    if (!r.ok) { setErr(r.error || 'Ring out failed'); return; }
    if (!r.meters) setErr('Learning, but this engine cannot show the notches yet: use REAPER to keep them.');
    setOn(true);
  };
  const stop = async () => { await post(blockId, false); setOn(false); };
  const keep = () => {
    const r = planKeep(params, notches);
    for (const [id, v] of r.writes) onParam(id, v);
    setSaid(r.kept ? `${r.kept} notch${r.kept > 1 ? 'es' : ''} kept in the Fixed bank`
                     + (r.skipped ? ` · ${r.skipped} left out: the bank is full` : '')
                   : r.skipped ? 'The Fixed bank is full' : 'Nothing new to keep');
  };
  const forget = () => { for (const [id, v] of planForget()) onParam(id, v); setSaid('Room forgotten: the Fixed bank is empty'); };

  const bank = fixedBank(params);
  return html`<div class="ringout">
    <div class="ro-row">
      ${on ? html`<button class="chip on" onClick=${stop}>■ Stop</button>`
           : html`<button class="chip" onClick=${start}>Ring out</button>`}
      <span class="muted">${on ? 'Raise the PA until it rings, then Stop.' : 'Finds the room\'s feedback frequencies.'}</span>
    </div>
    ${err ? html`<p class="bad">${err}</p>` : ''}
    ${on || notches.length ? html`<div class="ro-row">
      <span class="ro-lb">Found</span>
      ${notches.length ? notches.map(n => html`<span class="chip">${fmtHz(n.hz)} −${n.cut.toFixed(1)} dB</span>`)
                       : html`<span class="muted">nothing yet</span>`}
      ${notches.length ? html`<button class="chip" onClick=${keep}>Keep</button>` : ''}
    </div>` : ''}
    <div class="ro-row">
      <span class="ro-lb">Fixed</span>
      ${bank.length ? bank.map(n => html`<span class="chip">${fmtHz(n.hz)} −${Number(n.cut).toFixed(1)} dB</span>`)
                    : html`<span class="muted">empty</span>`}
      ${bank.length ? html`<button class="chip" onClick=${forget}>Forget room</button>` : ''}
    </div>
    ${said ? html`<p class="muted">${said}</p>` : ''}
  </div>`;
}
