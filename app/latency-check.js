// SPDX-License-Identifier: GPL-3.0-or-later
// L'écran guidé « Measure latency » (Settings ▸ Gear ▸ Soundcard) : la latence aller-retour mesurée avec un câble de
// boucle, réglage par réglage. Le bridge tient la séance (bridge/latency_check.py) : il ARRÊTE le moteur, joue un son
// de test pour régler le gain, mesure, puis RELANCE toujours le moteur (Done, Cancel, erreur, ou 5 min sans geste).
// Pourquoi : l'écran disait 2,7 ms, le câble 9,2 ms (docs/low-latency-linux.md §4).
import { html, useState, useEffect, useRef, cls, esc, post, api } from './lib.js';

const STEPS = [['cable', 'Cable'], ['level', 'Level'], ['measure', 'Measure'], ['result', 'Result']];
const stepOf = ph => ph === 'measuring' ? 'measure' : ph === 'done' ? 'result' : (ph === 'ready' || ph === 'level') ? 'level' : 'cable';

// le niveau reçu sur l'entrée bouclée : ce qu'il faut faire du gain (le son de test part à −12 dBFS)
const verdict = db => db == null ? null
  : db < -45 ? { k: 'bad', t: 'Nothing comes back — check the cable, the output and the input.' }
  : db < -35 ? { k: 'warn', t: 'Too low — turn this input’s gain up, then send the tone again.' }
  : db > -3 ? { k: 'warn', t: 'Too hot — turn this input’s gain down, then send the tone again.' }
  : { k: 'ok', t: 'Good level.' };

const Nums = ({ n, cur, onPick, label }) => html`<div class="latc-nums" role="group" aria-label=${label}>
  ${Array.from({ length: n }, (_, i) => i + 1).map(k => html`<button class=${cls('latc-num', k === cur && 'on')}
    onClick=${() => onPick(k)}>${k}</button>`)}</div>`;

export function LatencyCheck({ onClose, onSaved }) {
  const [st, setSt] = useState(null);
  const [out, setOut] = useState(2);
  const [inp, setInp] = useState(2);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const closing = useRef(false);
  const open = useRef(false);                      // une séance ouverte PAR CET ÉCRAN (à refermer en partant)

  const poll = async () => { try { const s = await api('/api/latency-check'); setSt(s); return s; } catch (e) { return null; } };
  useEffect(() => {
    poll();
    const t = setInterval(async () => {
      const s = await poll();
      if (closing.current && s && s.phase === 'idle') { clearInterval(t); onClose(); }
    }, 700);
    // quitter l'écran pendant une séance la referme : le moteur repart, le rack ne reste jamais muet
    return () => { clearInterval(t); if (open.current && !closing.current) post('/api/latency-check/finish', {}).catch(() => {}); };
  }, []);
  useEffect(() => { if (st && st.phase === 'done' && st.saved && onSaved) onSaved(); }, [st && st.phase, st && st.saved]);

  const call = async (path, body) => {
    setBusy(true); setErr('');
    try { const s = await post(path, body || {}); if (s && s.phase) setSt(s); return s; }
    catch (e) { setErr((e.body && e.body.error) || String(e)); return null; }
    finally { setBusy(false); }
  };
  const start = async () => { const s = await call('/api/latency-check/start'); if (s) open.current = true; };
  const finish = async () => {
    if (!st || st.phase === 'idle') { onClose(); return; }
    closing.current = true; await call('/api/latency-check/finish');
  };

  if (!st) return html`<div class="latc-scrim"><div class="latc-panel"><p class="muted">Loading…</p></div></div>`;
  const ph = st.phase;
  const step = stepOf(ph);
  const nOut = Math.min(18, st.outputs || 2), nIn = Math.min(18, st.inputs || 2);
  const lv = st.levels || null;
  const mine = lv ? lv[inp - 1] : null;
  const v = verdict(mine);
  // le son revient sur une AUTRE entrée que celle choisie : la proposer
  const elsewhere = lv ? lv.map((db, i) => ({ db, k: i + 1 })).filter(x => x.k !== inp && x.db > -35).sort((a, b) => b.db - a.db)[0] : null;
  const res = st.results || [];
  const prog = st.progress || [0, 0];
  const message = err || st.error || '';
  // Windows (ASIO) et macOS (Core Audio) : un tampon par sens, pas de « périodes » ; le pilote ou Core Audio déclarent
  // leur latence, la colonne la montre à côté de la mesure
  const asio = st.backend === 'asio' || st.backend === 'coreaudio';
  const says = st.backend === 'coreaudio' ? 'Core Audio says' : 'Driver says';

  const body = () => {
    if (ph === 'stopping') return html`<div class="latc-wait">⏳ Stopping the sound and freeing the card…</div>`;
    if (ph === 'restarting' || (closing.current && ph === 'idle'))
      return html`<div class="latc-wait">⏳ Bringing the sound back…</div>`;
    if (step === 'cable') return html`
      <div class="latc-cols">
        <div class="latc-col">
          <h4>1 · Plug one cable</h4>
          <p>A jack cable from one <b>output</b> of the card to one of its <b>inputs</b>.</p>
          <div class="latc-pick"><span>Output</span><${Nums} n=${nOut} cur=${out} onPick=${setOut} label="Output" /></div>
          <div class="latc-pick"><span>Input</span><${Nums} n=${nIn} cur=${inp} onPick=${setInp} label="Input" /></div>
        </div>
        <div class="latc-col">
          <h4>2 · On the card</h4>
          <ul class="latc-list">
            <li><b>Direct monitor off</b> — otherwise the loop howls</li>
            <li>The input at <b>line</b> level: no INST, no 48V</li>
            <li>Its gain about halfway</li>
            <li>Headphones down: you will hear short clicks</li>
          </ul>
          <p class="latc-note">The sound stops while golem measures (about a minute). It comes back when you press Done or close this screen — by itself after five minutes if you forget.</p>
        </div>
      </div>`;
    if (step === 'level') return html`
      <p>Send a test tone on output <b>${out}</b> and look at what comes back on input <b>${inp}</b>.</p>
      <div class="latc-meters">
        ${(lv || Array.from({ length: nIn }, () => null)).slice(0, 18).map((db, i) => html`
          <button class=${cls('latc-meter', i + 1 === inp && 'on')} onClick=${() => setInp(i + 1)} title=${'use input ' + (i + 1)}>
            <span class="latc-bar"><i style=${'height:' + (db == null ? 0 : Math.max(0, Math.min(100, (db + 60) / 60 * 100))) + '%'}></i></span>
            <b>${db == null ? '—' : db.toFixed(0)}</b><small>In ${i + 1}</small></button>`)}
      </div>
      ${v ? html`<p class=${'latc-v ' + v.k}>${v.t}</p>` : html`<p class="muted">No tone sent yet.</p>`}
      ${elsewhere && (!v || v.k === 'bad') ? html`<p class="latc-v warn">The tone comes back on input ${elsewhere.k}.
        <button class="mini" onClick=${() => setInp(elsewhere.k)}>Use input ${elsewhere.k}</button></p>` : ''}`;
    if (step === 'measure') return html`
      <p>Measuring each buffer setting: ten clicks each, about six seconds per setting.</p>
      <div class="latc-prog"><i style=${'width:' + (prog[1] ? prog[0] / prog[1] * 100 : 0) + '%'}></i></div>
      <p class="muted">${prog[0]} / ${prog[1]} settings</p>`;
    return html`
      <table class="latc-tbl">
        <tr><th>${asio ? 'Buffer' : 'Buffer × periods'}</th><th>Round trip</th><th>Buffers</th><th>Card</th>${asio ? html`<th>${says}</th>` : ''}</tr>
        ${res.map(r => html`<tr class=${cls(r.error && 'latc-x')}>
          <td>${asio ? r.period : `${r.period} × ${r.periods}`}</td>
          ${r.error ? html`<td colspan=${asio ? 4 : 3}>${r.error.startsWith('xrun') ? 'drops out' : esc(r.error)}</td>`
            : html`<td><b>${r.ms.toFixed(1)} ms</b>${r.clean ? '' : html` <small>uneven</small>`}</td><td>${r.buffer_ms.toFixed(1)}</td><td>${r.card_ms.toFixed(1)}</td>${asio ? html`<td>${r.declared_ms != null ? r.declared_ms.toFixed(1) : '—'}</td>` : ''}`}
        </tr>`)}
      </table>
      <p class="latc-note">${st.saved ? 'Saved for this card: golem now shows the measured round trip. ' : 'Nothing saved. '}
        The card column is what no software sees: converters, USB, firmware.</p>`;
  };

  const actions = () => {
    if (ph === 'stopping' || ph === 'restarting' || closing.current) return '';
    if (step === 'cable') return html`
      <button onClick=${onClose}>Cancel</button>
      <button class="primary" disabled=${busy || !st.available} onClick=${start}>Stop the sound and start</button>`;
    if (step === 'level') return html`
      <button onClick=${finish}>Cancel</button>
      <button disabled=${busy || ph === 'level'} onClick=${() => call('/api/latency-check/level', { out })}>
        ${ph === 'level' || busy ? '⏳ Listening…' : lv ? 'Send the tone again' : 'Send a test tone'}</button>
      <button class="primary" disabled=${busy || !v || v.k === 'bad'} onClick=${() => call('/api/latency-check/measure', { out, in: inp })}>Measure</button>`;
    if (step === 'measure') return html`<button onClick=${finish}>Cancel</button>`;
    return html`
      <button onClick=${() => call('/api/latency-check/level', { out })}>Measure again</button>
      <button class="primary" onClick=${finish}>Done — bring the sound back</button>`;
  };

  return html`<div class="latc-scrim">
    <div class="latc-panel">
      <div class="latc-head">
        <b>Measure the latency</b><span class="muted">${esc(st.card_name || st.card || '')}</span>
        <div class="latc-steps">${STEPS.map(([k, l], i) => html`<span class=${cls('latc-step', k === step && 'on')}>${i + 1} ${l}</span>`)}</div>
      </div>
      ${!st.available && step === 'cable' ? html`<p class="latc-v bad">${esc(st.why_not || 'Not available.')}</p>` : ''}
      <div class="latc-body">${body()}</div>
      ${message && !closing.current ? html`<p class="latc-v bad">${esc(message)}</p>` : ''}
      <div class="latc-acts">${actions()}</div>
    </div>
  </div>`;
}
