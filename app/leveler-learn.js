// SPDX-License-Identifier: GPL-3.0-or-later
// Le panneau du LEVELER (golem-fx gfx-leveler README §5.2, 2026-12-25), sous les potards : le gain appliqué (`ride`,
// un petit fader), le témoin Ride / Idle (`state`), la sonie de la voix (`loud`), et « Learn target » — 5 s de chant
// lues, `target` écrit par onParam (le chemin d'édition du Designer). Les meters sont armés UNE fois pour 5 min, puis
// réarmés toutes les 4 min 40 tant que la feuille est ouverte (le slot unique de commandes porte aussi les scènes).
import { html, useState, useEffect, useRef, cls } from './lib.js';
import { learner } from './leveler-model.mjs';

const NAMES = ['ride', 'loud', 'state'];
const arm = blockId => fetch('/api/meters', { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ block: blockId, names: NAMES, hold: 300 }) }).catch(() => null);

export function LevelerLearn({ blockId, range, onParam }) {
  const [m, setM] = useState(null);
  const [prog, setProg] = useState(null);           // null = pas d'apprentissage en cours
  const [said, setSaid] = useState(null);
  const lr = useRef(null);
  const op = useRef(onParam);           // la boucle vit au montage : onParam toujours celui du dernier rendu
  op.current = onParam;
  useEffect(() => {
    let live = true;
    arm(blockId);
    const ta = setInterval(() => arm(blockId), 280000);
    const tr = setInterval(() => fetch('/api/meters/read').then(r => r.json()).then(d => {
      if (!live || !d || !d.vals) return;
      setM(d.vals);
      const l = lr.current;
      if (!l) return;
      setProg(l.feed(d.vals, performance.now() / 1000));
      const v = l.done();
      if (v !== null) {
        lr.current = null; setProg(null);
        op.current('target', v);
        setSaid(`Target set to ${v.toFixed(1)} LUFS`);
      }
    }).catch(() => {}), 200);
    return () => { live = false; clearInterval(ta); clearInterval(tr); };
  }, [blockId]);

  const learn = () => { lr.current = learner(range); setProg(0); setSaid(null); };
  const cancel = () => { lr.current = null; setProg(null); };
  const has = m && Number.isFinite(m.ride);
  const ride = has ? Math.max(-24, Math.min(24, m.ride)) : 0;
  const riding = has && Math.round(m.state) === 1;
  return html`<div class="dynmeter lvl">
    <span class="dm-lb">RIDE</span>
    <div class="dm-bar lvl-bar"><span class="lvl-zero"></span>
      <span class="dm-fill lvl-fill" style=${`left:${ride < 0 ? 50 + ride / 48 * 100 : 50}%;width:${Math.abs(ride) / 48 * 100}%`}></span></div>
    <span class="dm-val">${has ? (ride > 0 ? '+' : '') + ride.toFixed(1) : '—'}<i>dB</i></span>
    <span class=${cls('dm-led', riding && 'open')} title=${riding ? 'Ride: voice detected' : 'Idle: holding'}></span>
    <span class="dm-val">${has && m.loud > -70 ? m.loud.toFixed(1) : '—'}<i>LUFS</i></span>
    ${prog === null ? html`<button class="chip" onClick=${learn} disabled=${!has}>Learn target</button>`
      : html`<button class="chip on" onClick=${cancel}>Sing… ${Math.round(prog * 100)} %</button>`}
    ${said ? html`<span class="muted lvl-said">${said}</span>` : ''}
  </div>`;
}
