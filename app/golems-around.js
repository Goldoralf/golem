// SPDX-License-Identifier: GPL-3.0-or-later
// LES AUTRES GOLEMS DU RÉSEAU (docs/golems-around.md, maquette mockups/golems-around.html validée le 2027-01-01) :
// Settings ▸ Connect ▸ Golems, et la fenêtre « Connect to another golem » du bureau (golems.html, `alone` : pas de
// golem qui tourne ici). À gauche les golems, à droite celui qu'on a choisi.
import { html, useState, useEffect, useRef, post, cls, golemShell } from './lib.js';
import { useConfirm } from './confirm-modal.js';

const ago = ts => {
  const s = Math.max(0, Math.round(Date.now() / 1000 - (ts || 0)));
  return !ts ? 'never seen' : s < 5400 ? `seen ${Math.max(1, Math.round(s / 60))} min ago` : s < 172800 ? `seen ${Math.round(s / 3600)} h ago` : `seen ${Math.round(s / 86400)} days ago`;
};
const line = g => g.state === 'off' ? 'Switched off or away · ' + ago(g.seen)
  : g.state === 'new' ? 'Found on the network · not connected'
  : g.state === 'old' ? 'Older version · update it first'
  : [g.dedicated ? 'Dedicated golem' : 'On a computer', g.info.card, g.info.recording && 'recording'].filter(Boolean).join(' · ');
const DOT = { on: '', new: 'no', old: 'no', off: 'dead' };
const TAG = { on: 'ON', new: 'NEW', old: 'OLD', off: '' };

// la première adresse qui répond DEPUIS CET ÉCRAN : le golem d'ici voit l'autre, mais une tablette ne résout pas toujours .local
const answers = async u => {
  try { await fetch(u + '/api/hello', { mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(2500) }); return true; } catch { return false; }
};
const openUrl = (d, base, here, alone) => {
  const shell = alone || golemShell() === 'device';
  const f = new URLSearchParams({ h: d.code, o: shell ? '/app/device.html?shell=remote' : '/app/' });
  if (!alone) { f.set('b', window.top.location.origin + window.top.location.pathname + window.top.location.search); f.set('n', here); }
  return base + '/app/connect.html#' + f;
};

export function GolemsPanel({ alone = false }) {
  const [d, setD] = useState(null);
  const [denied, setDenied] = useState(false);
  const [sel, setSel] = useState('');
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  const [code, setCode] = useState('');
  const [adding, setAdding] = useState(false);
  const [addr, setAddr] = useState('');
  const [note, setNote] = useState('');
  const [ask, confirmEl] = useConfirm();
  const live = useRef(true);
  const load = () => fetch('/api/golems').then(r => { if (r.status === 403) setDenied(true); return r.ok ? r.json() : null; })
    .then(x => { if (x && live.current) setD(x); }).catch(() => {});
  useEffect(() => {
    live.current = true; let t;
    const loop = async () => { await load(); if (live.current) t = setTimeout(loop, 4000); };
    loop();
    return () => { live.current = false; clearTimeout(t); };
  }, []);
  const pick = id => { setSel(id); setErr(''); setCode(''); setNote(''); setAdding(false); };
  const act = async (what, body) => {
    setBusy(what); setErr(''); setNote('');
    const r = await post('/api/golems/' + what, body).catch(e => (e && e.body) || { error: 'golem did not answer' });
    setBusy('');
    if (!r || r.error) { setErr((r && r.error) || 'golem did not answer'); return r && r.recording ? r : null; }
    return r;
  };
  if (denied) return html`<div class="ga-denied"><b>This device only plays.</b>
    <p class="muted">A guest with an end date does not see the other golems.</p></div>`;
  if (!d) return html`<div class="ga-denied muted">Searching the network…</div>`;

  const list = d.golems || [];
  const g = list.find(x => x.id === sel) || (sel === 'here' ? null : list[0]) || null;
  const open = async () => {
    const r = await act('open', { id: g.id }); if (!r) return;
    setBusy('open');
    for (const u of r.urls) if (await answers(u)) { window.top.location.href = openUrl(r, u, d.here.name, alone); return; }
    setBusy(''); setErr(`${g.name} answers golem, but not this screen. Put this screen on the same network.`);
  };
  const power = async action => {
    const off = action === 'shutdown', rec = g.info.recording;
    if (!await ask({ title: `${off ? 'Shut down' : 'Restart'} ${g.name}?`, danger: true, ok: off ? 'Shut down' : 'Restart',
      body: [rec && '⚠ A take is recording there: it will be cut.', 'The sound stops there.',
        off ? 'To start it again, press the power button on it.' : 'It comes back in the list in a minute or two.'] })) return;
    if (await act('power', { id: g.id, action, force: rec })) setNote(off ? `${g.name} is shutting down.` : `${g.name} is restarting.`);
    load();
  };
  const forget = async () => {
    if (!await ask({ title: `Forget ${g.name}?`, ok: 'Forget', danger: true, body: 'You will need a new code to open it from here again.' })) return;
    if (await act('forget', { id: g.id })) { pick(''); load(); }
  };
  const connect = async e => { e.preventDefault(); if (await act('pair', { id: g.id, code })) { setCode(''); load(); } };
  const add = async e => {
    e.preventDefault(); const r = await act('add', { address: addr });
    if (r) { setAddr(''); setAdding(false); await load(); setSel(r.id); }
  };
  const errEl = err ? html`<p class="ga-err" role="alert">⚠ ${err}</p>` : '';
  const forgetBtn = html`<button class="q" onClick=${forget}>Forget this golem</button>`;

  const detail = () => {
    if (adding) return html`<div><h2>Add by address</h2><div class="s">For a golem the list does not show.</div></div>
      <form class="ga-code" onSubmit=${add}><input class="ad" value=${addr} placeholder="golem-rack.local" aria-label="Address of the golem" spellcheck="false" autocomplete="off"
        onInput=${e => setAddr(e.target.value)} /><button disabled=${!addr.trim() || !!busy}>${busy ? 'Looking…' : 'Add'}</button></form>${errEl}
      <p class="ga-h">Its address is in its own Settings ▸ Connect ▸ Wi-Fi.</p>`;
    if (!g && !alone) return html`<div><h2>${d.here.name}</h2><div class="s"><b>● On</b> · this is the golem you are looking at</div></div>
      ${list.length ? '' : html`<p class="ga-p">No other golem on this network. A golem that is switched on, on the same network, appears here by itself.</p>`}`;
    if (!g) return html`<div><h2>No golem found yet</h2></div><p class="ga-p">Switch your golem on, and put it on the same network as this computer. It appears here by itself.</p>`;
    if (g.state === 'on') return html`<div><h2>${g.name}</h2><div class="s"><b>● On</b> · ${g.dedicated ? 'dedicated golem' : 'on a computer'}${g.info.admin ? '' : ' · you only play there'}</div></div>
      <button class="ga-open" disabled=${!!busy} onClick=${open}>${busy === 'open' ? 'Opening…' : `Open ${g.name} in this window`}</button>
      <p class="ga-h">${alone ? 'You control it completely from here.' : `You control it completely from here. ${d.here.name} keeps running: to come back, tap the name at the top left.`}</p>
      <div class="ga-k"><span>Preset</span><b>${g.info.preset || '—'}</b><span>Sound card</span><b>${g.info.card || '—'}</b>
        <span>Version</span><b>${g.info.version || '—'}</b><span>Address</span><b>${g.address}</b></div>
      ${errEl}${note ? html`<p class="ga-h">${note}</p>` : ''}
      <div class="ga-a">${g.dedicated ? html`<button disabled=${!g.info.power || !!busy} onClick=${() => power('restart')}>↻ Restart golem</button>
        <button disabled=${!g.info.power || !!busy} onClick=${() => power('shutdown')}>⏻ Shut down golem</button>` : ''}${forgetBtn}</div>`;
    if (g.state === 'new') return html`<div><h2>${g.name}</h2><div class="s">On · found on this network · ${g.address}</div></div>
      <ol><li>On ${g.name}, open <b>Settings ▸ Connect ▸ Devices ▸ Connect a device</b>.</li><li>Type the code under the QR:</li></ol>
      <form class="ga-code" onSubmit=${connect}><input inputmode="numeric" maxlength="7" value=${code.length > 3 ? code.slice(0, 3) + ' ' + code.slice(3) : code} placeholder="··· ···" aria-label="Code shown by this golem" autocomplete="off"
        onInput=${e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} /><button disabled=${code.length !== 6 || !!busy}>${busy ? 'Connecting…' : 'Connect'}</button></form>${errEl}
      <p class="ga-h">Once only. Then it opens with one tap, without internet.</p>
      ${g.known ? html`<div class="ga-a">${forgetBtn}</div>` : ''}`;
    if (g.state === 'old') return html`<div><h2>${g.name}</h2><div class="s">On · found on this network</div></div>
      <p class="ga-p">This golem runs an older version, which cannot be connected from here. Update it in its Settings ▸ About.</p>`;
    return html`<div><h2>${g.name}</h2><div class="s">Not on this network now · ${ago(g.seen)}</div></div>
      <p class="ga-p">Switch it on, and put it on the same network as ${alone ? 'this computer' : 'this golem'}. It comes back in the list by itself.</p>${errEl}<div class="ga-a">${forgetBtn}</div>`;
  };
  const item = (id, dot, name, sub, tag, on) => html`<button class=${cls('ga-i', on && 'on', dot === 'dead' && 'off')} onClick=${() => pick(id)}>
    <i class=${'ga-dot ' + dot}></i><span><b>${name}</b><small>${sub}</small></span><em>${tag}</em></button>`;
  return html`<div class=${cls('ga', alone && 'alone')}>
    <div class="ga-l"><div class="ga-list">
      ${alone ? '' : item('here', '', d.here.name, 'The golem you are looking at', 'THIS ONE', !adding && !g)}
      ${list.map(x => item(x.id, DOT[x.state], x.name, line(x), TAG[x.state], !adding && g && g.id === x.id))}</div>
      <div class="ga-foot"><small>⟳ Searching the network…</small><button onClick=${() => { setErr(''); setAdding(true); }}>＋ Add by address</button></div></div>
    <div class="ga-d">${detail()}</div>${confirmEl}</div>`;
}

// — OÙ JE SUIS : ouvert depuis un autre golem (connect.html l'a retenu pour cet onglet), la barre porte le nom de CE
// golem à la place du logo ; le toucher propose de rentrer. « ‹ nom du golem de départ » se lisait comme le golem ouvert
// (retour du mainteneur, 2027-01-01) —
export function BackHome({ locked }) {
  const [home] = useState(() => { try { return JSON.parse(sessionStorage.getItem('golem.home')); } catch { return null; } });
  const ok = !!home && /^https?:\/\/[\w.\-:[\]]+\/app\//.test(home.url || '');
  const [name, setName] = useState(() => location.hostname.replace(/\.local$/, ''));
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => { if (ok) fetch('/api/hello').then(r => r.json()).then(h => { if (h && h.name) setName(h.name); }).catch(() => {}); }, [ok]);
  useEffect(() => {
    if (!open) return undefined;
    const out = e => { if (e.type === 'keydown' ? e.key === 'Escape' : !(box.current && box.current.contains(e.target))) setOpen(false); };
    document.addEventListener('pointerdown', out); document.addEventListener('keydown', out);
    return () => { document.removeEventListener('pointerdown', out); document.removeEventListener('keydown', out); };
  }, [open]);
  if (!ok) return '';
  const back = () => { try { sessionStorage.removeItem('golem.home'); } catch { /* privé */ } window.top.location.href = home.url; };
  return html`<div class=${cls('tb-home', locked && 'keep')} ref=${box}>
    <button class="tb-home-b" title=${'You are on ' + name} aria-haspopup="menu" aria-expanded=${open} onClick=${() => setOpen(!open)}><span>${name}</span><i>▾</i></button>
    ${open ? html`<div class="tb-home-m" role="menu"><p>You are on <b>${name}</b></p>
      <button role="menuitem" onClick=${back}>‹ Back to ${home.name}</button></div>` : ''}</div>`;
}
