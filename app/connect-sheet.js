// SPDX-License-Identifier: GPL-3.0-or-later
// « CONNECT A DEVICE », LA SEULE FEUILLE (docs/pairing.md, 2027-01-01). Avant, un code à six chiffres ici (accès complet),
// un QR là (accès réduit), et l'autre écran demandait celui des deux qu'on ne montrait pas. Un TICKET se montre ici sous
// ses deux formes à la fois : le QR et le code donnent le même accès ; pour qui se choisit sur la feuille,
// sans que le QR ni le code affichés changent.
import { html, useState, useEffect, useRef, post, cls } from './lib.js';

const GUEST_DAYS = [[1, '1 day'], [7, '1 week'], [30, '1 month'], [0, 'No end']];   // 0 = jusqu'à ce qu'on retire l'appareil
export const spaced = code => code ? code.slice(0, 3) + ' ' + code.slice(3) : '··· ···';
const get = u => fetch(u, { cache: 'no-store' }).then(r => r.ok ? r.json() : null).catch(() => null);

/** Le ticket affiché : {id, code, left, addr, link, arrived}. `want` = pour qui ; null = pas encore prêt (prénom manquant). */
export function useTicket(want) {
  const [t, setT] = useState(null);
  const [err, setErr] = useState('');
  const [addr, setAddr] = useState('');
  const [link, setLink] = useState('');
  const [arrived, setArrived] = useState(null);
  const [round, setRound] = useState(0);
  const [, tick] = useState(0);
  const cur = useRef(null), seq = useRef(0);
  const key = want ? JSON.stringify(want) : '';
  useEffect(() => { get('/api/network/open-url').then(o => setAddr(((o && o.url) || location.origin).replace(/^https?:\/\//, '').replace(/\/(app\/?)?$/, ''))); }, []);
  useEffect(() => {
    if (!key) return;
    const n = ++seq.current;
    (async () => {
      try {
        // sans personne : le ticket partagé, celui que montrent aussi `golem pair` et l'installateur
        const r = want.shared && !cur.current ? await post('/api/auth/pair-code', {})
          : await post('/api/auth/devices', { ...want, shared: undefined, id: cur.current || undefined });
        if (n !== seq.current) return;
        cur.current = r.id; setErr(''); setT({ ...r, left: r.expires - Date.now() / 1000 });
        const l = await get('/api/auth/qr?fmt=url&invite=' + encodeURIComponent(r.id));
        if (n === seq.current) setLink((l && l.url) || '');
      } catch (e) { if (n === seq.current) setErr((e && e.body && e.body.error) || 'golem did not answer'); }
    })();
  }, [key, round]);
  useEffect(() => {
    if (!t || arrived) return;
    const iv = setInterval(async () => {
      tick(x => x + 1);
      const d = await get('/api/auth/devices'); if (!d || cur.current !== t.id) return;
      const dev = (d.devices || []).find(x => x.id === t.id);      // l'appareil garde l'identifiant de son ticket
      if (dev) { setArrived(dev); return; }
      const inv = (d.invites || []).find(x => x.id === t.id);
      if (!inv || !inv.code) setT(x => x && { ...x, dead: true });  // expiré, ou dix codes faux
    }, 2000);
    return () => clearInterval(iv);
  }, [t && t.id, !!arrived]);
  const again = () => { cur.current = null; setT(null); setArrived(null); setLink(''); setRound(x => x + 1); };
  const min = t ? Math.max(0, Math.ceil((t.expires - Date.now() / 1000) / 60)) : 0;
  return { t, err, addr, link, arrived, again, min, dead: !!(t && (t.dead || min <= 0)) };
}

// le presse-papiers du navigateur n'existe pas en http : repli par une zone de texte, comme page-pedalboard.js
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* http : repli */ }
  const t = document.createElement('textarea');
  t.value = text; t.readOnly = true; t.style.cssText = 'position:fixed;top:0;opacity:0';
  document.body.appendChild(t); t.select(); t.setSelectionRange(0, t.value.length);
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { /* rien */ }
  t.remove();
  return ok;
}

/** `people` : [{id,name}] ; `first` : {person} ou {guest:true}, ce que le bouton d'où l'on vient a déjà choisi. */
export function ConnectSheet({ people, first = {}, onClose, onChanged }) {
  const [who, setWho] = useState(first.person || (first.guest ? '~guest' : ''));
  const [name, setName] = useState('');
  const [days, setDays] = useState(7);
  const [copied, setCopied] = useState('');
  const guest = who === '~guest';
  const [nm, setNm] = useState('');                      // le prénom POSÉ : on ne réécrit pas le ticket à chaque lettre
  useEffect(() => { const h = setTimeout(() => setNm(name.trim()), 500); return () => clearTimeout(h); }, [name]);
  const want = guest ? (nm ? { guest: nm, days } : null) : who ? { person: who } : { shared: true };
  const k = useTicket(want);
  useEffect(() => { if (k.arrived && onChanged) onChanged(); }, [k.arrived && k.arrived.id]);
  const ready = k.t && want && !k.dead && !(guest && nm !== name.trim());
  const person = (people.find(p => p.id === who) || {}).name;
  const copy = async () => { setCopied(await copyText(k.link) ? '✓ Copied' : 'Could not copy'); setTimeout(() => setCopied(''), 2500); };
  if (k.arrived) return html`<div class="dv-sheet-wrap" onClick=${e => e.target.classList.contains('dv-sheet-wrap') && onClose()}><div class="dv-sheet cn">
    <h3>✓ Connected<button class="dv-fl" aria-label="Close" onClick=${onClose}>✕</button></h3>
    <p class="cn-ok"><b>${k.arrived.person_name || k.arrived.model || k.arrived.kind}</b> · ${k.arrived.kind}</p>
    <div class="dv-acts"><button class="chip" onClick=${k.again}>＋ Connect another</button><button class="chip accent" onClick=${onClose}>Done</button></div></div></div>`;
  return html`<div class="dv-sheet-wrap" onClick=${e => e.target.classList.contains('dv-sheet-wrap') && onClose()}><div class="dv-sheet cn">
    <h3>Connect a device<button class="dv-fl" aria-label="Close" onClick=${onClose}>✕</button></h3>
    <div class="cn-row"><span class="dv-lbl">Who uses it?</span><div class="dv-chips">
      <button class=${cls('dv-chip', !who && 'on')} onClick=${() => setWho('')}>Shared device</button>
      ${people.map(p => html`<button key=${p.id} class=${cls('dv-chip', who === p.id && 'on')} onClick=${() => setWho(p.id)}>${p.name || p.id}</button>`)}
      <button class=${cls('dv-chip', guest && 'on')} onClick=${() => setWho('~guest')}>A guest</button></div></div>
    ${guest ? html`<div class="cn-row"><span class="dv-lbl">Guest</span><div class="dv-chips">
      <input id="dv-guest" class="dv-field" maxlength="24" autofocus placeholder="First name" aria-label="Guest's first name" value=${name} onInput=${e => setName(e.target.value)} />
      ${GUEST_DAYS.map(([d, label]) => html`<button class=${cls('dv-chip', days === d && 'on')} onClick=${() => setDays(d)}>${label}</button>`)}</div></div>` : ''}
    <div class=${cls('cn-box', !ready && 'wait')}>
      ${k.t && !k.dead ? html`<img class="dv-qr" src=${'/api/auth/qr?invite=' + encodeURIComponent(k.t.id)} alt="QR to connect a device" />` : html`<div class="dv-qr"></div>`}
      <div class="cn-how">
        ${k.err ? html`<p class="ga-err" role="alert">⚠ ${k.err}</p>` : k.dead ? html`<p><b>This code has expired.</b></p><button class="chip accent" onClick=${k.again}>Show a new one</button>`
          : guest && !name.trim() ? html`<p><b>Type the guest's first name.</b></p>` : html`
        <p><b>Scan</b> with the phone or tablet,</p>
        <p>or open <b class="cn-addr">${k.addr || '…'}</b> in its browser and type</p>
        <div class="dv-code cn-code">${spaced(k.t && k.t.code)}</div>
        <p class="cn-s">One device · ${k.min} min left${person ? ' · opens on ' + person + '’s lines' : guest && days ? ' · plays, does not change golem’s settings' : ''}</p>
        <p class="cn-s">Another golem? There: Settings ▸ Connect ▸ Golems, same code.</p>
        ${k.link ? html`<button class="cn-q" onClick=${copy}>${copied || 'Copy a link to send instead'}</button>` : ''}`}
      </div></div>
  </div></div>`;
}
