// SPDX-License-Identifier: GPL-3.0-or-later
// LA GRILLE DE PAS (2026-12-25) des pédales Arp, Seq Filter et Killswitch, dans leur groupe expert — la logique est
// dans step-grid-model.mjs. Une colonne par pas : on tire la valeur au doigt (au demi-ton), on touche le numéro d'une
// colonne pour en faire la DERNIÈRE (`steps`), on bascule les rangées (Gate / Fire, Tie / Slide, Accent). Toute écriture
// passe par onParam : le chemin d'édition du Designer (scène, Custom, sandbox). La tête de lecture vient du meter
// `step`, armé une fois pour 5 min (réarmé toutes les 4 min 40) quand la pédale le publie.
import { html, useState, useEffect, useRef, cls } from './lib.js';
import { GRIDS, N, bit, toggle, clampLen, valueAt, interval } from './step-grid-model.mjs';

function usePlayhead(blockId, meter) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (!meter) return undefined;
    let live = true;
    const arm = () => fetch('/api/meters', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ block: blockId, names: [meter], hold: 300 }) }).catch(() => null);
    arm();
    const ta = setInterval(arm, 280000);
    const tr = setInterval(() => fetch('/api/meters/read').then(r => r.json())
      .then(d => { if (live && d && d.vals) setStep(Math.round(d.vals[meter] || 0)); }).catch(() => {}), 150);
    return () => { live = false; clearInterval(ta); clearInterval(tr); };
  }, [blockId, meter]);
  return step;
}

export function StepGrid({ type, blockId, get, onParam }) {
  const g = GRIDS[type];
  const len = clampLen(get(g.length));
  const play = usePlayhead(blockId, g.meter);
  const drag = useRef(null);
  const masks = Object.fromEntries(g.rows.map(([id]) => [id, Number(get(id)) || 0]));
  const setFrom = (e, i) => {
    const el = e.currentTarget.getBoundingClientRect();
    const v = valueAt((e.clientY - el.top) / el.height, g.values);
    if (v !== Number(get('s' + i))) onParam('s' + i, v);
  };
  const off = g.custom && String(get(g.custom.id)) !== g.custom.value;
  const span = g.values ? g.values.max - g.values.min : 1;
  return html`<div class=${cls('sgrid', off && 'sg-off')}>
    ${off ? html`<div class="sg-note">The figure plays its own steps.
      <button class="chip" onClick=${() => onParam(g.custom.id, g.custom.value)}>Play these steps</button></div>` : ''}
    <div class="sg-cols">
      ${Array.from({ length: N }, (_, k) => {
        const i = k + 1, v = Number(get('s' + i)) || 0;
        const inLen = i <= len;
        return html`<div class=${cls('sg-col', !inLen && 'out', play === i && 'now')}>
          <button class=${cls('sg-num', i === len && 'end')} onClick=${() => onParam(g.length, i)}
            title=${'last step: ' + i}>${i}</button>
          ${g.values ? html`
            <div class="sg-val" onPointerDown=${e => { drag.current = i; e.currentTarget.setPointerCapture(e.pointerId); setFrom(e, i); }}
              onPointerMove=${e => { if (drag.current === i) setFrom(e, i); }}
              onPointerUp=${() => { drag.current = null; }}>
              <span class="sg-zero" style=${`top:${g.values.max / span * 100}%`}></span>
              <span class="sg-bar" style=${v >= 0
                ? `top:${(g.values.max - v) / span * 100}%;height:${v / span * 100}%`
                : `top:${g.values.max / span * 100}%;height:${-v / span * 100}%`}></span>
            </div>
            <span class="sg-iv">${interval(v)}</span>` : ''}
          ${g.rows.map(([id]) => html`<button class=${cls('sg-tg', bit(masks[id], i) && 'on', 'sg-' + id)}
            onClick=${() => onParam(id, toggle(masks[id], i, id))}></button>`)}
        </div>`;
      })}
      <div class="sg-legend">
        <span class="sg-num"></span>${g.values ? html`<span class="sg-val-lb">${g.values.unit}</span><span class="sg-iv"></span>` : ''}
        ${g.rows.map(([, label]) => html`<span class="sg-row-lb">${label}</span>`)}
      </div>
    </div>
  </div>`;
}
