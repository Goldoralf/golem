// SPDX-License-Identifier: GPL-3.0-or-later
// Connect ▸ golem.fm — « Bands on this golem » (docs/shared-rack.md §2, §5.4, §6) : un golem de salle de répète est en
// ACCÈS LIBRE. Un groupe s'y rattache avec un code que son admin approuve sur golem.fm ; le propriétaire n'approuve pas.
// L'écran le dit avant de montrer le code : ce qui reste sur ce golem s'ouvre par quiconque est devant. Le propriétaire
// détache ici ; la synchro qui suit retire du rack les chansons, setlists, téléphones et photos du groupe.
import { html, useState, useEffect, useRef, post, cls, esc, safeHref } from './lib.js';

export function RackBands({ paired }) {
  const [band, setBand] = useState(null);           // GET /api/band
  const [att, setAtt] = useState(null);             // {code, approve_url, qr} pendant le rattachement
  const [armDet, setArmDet] = useState(null);
  const [msg, setMsg] = useState('');
  const poll = useRef(null);
  const load = () => fetch('/api/band').then(r => r.json()).then(setBand).catch(() => setBand(null));
  useEffect(() => { load(); return () => clearInterval(poll.current); }, []);
  if (!paired) return null;                          // un golem non appairé ne rattache personne

  const attached = ((band || {}).bands || []).filter(b => b.attached);
  // l'avis du dernier détachement (rack_spaces.on_detached), une semaine : les prises jamais montées restent ici
  const note = ((band || {}).detached || []).filter(n => n && n.at && Date.now() - Date.parse(n.at) < 7 * 864e5).slice(-1)[0];

  const start = async () => {
    setMsg('');
    const d = await post('/api/golemfm/attach', {}).catch(e => ({ error: String(e) }));
    if (!d || d.error || !d.ok) { setMsg('✗ ' + ((d && d.error) || 'no code from golem.fm')); return; }
    setAtt(d);
    clearInterval(poll.current);
    poll.current = setInterval(async () => {
      const st = await fetch('/api/golemfm/attach/status').then(r => r.json()).catch(() => null);
      if (st && st.attached) {
        clearInterval(poll.current); setAtt(null);
        setMsg(`✓ ${(st.band && st.band.name) || 'The band'} is attached to this golem`); load();
      } else if (st && !st.active) { clearInterval(poll.current); setAtt(null); setMsg('✗ the code expired'); }
    }, 3000);
  };
  const cancel = () => { clearInterval(poll.current); setAtt(null); fetch('/api/golemfm/attach', { method: 'DELETE' }).catch(() => {}); };
  const detach = async b => {
    if (armDet !== b.id) { setArmDet(b.id); setTimeout(() => setArmDet(a => a === b.id ? null : a), 3000); return; }
    setArmDet(null);
    const r = await fetch('/api/golemfm/attachments/' + encodeURIComponent(b.id), { method: 'DELETE' })
      .then(x => x.json()).catch(() => null);
    setMsg(r && r.ok ? `✓ ${b.name} detached` : '✗ ' + ((r && r.error) || 'golem.fm is out of reach'));
    load();
  };

  if (att) return html`<div class="qr-panel rb-attach">
    ${Array.isArray(att.qr) ? html`<svg class="qr" viewBox=${'0 0 ' + att.qr.length + ' ' + att.qr.length} shape-rendering="crispEdges">
      ${att.qr.map((row, y) => row.map((c, x) => c ? html`<rect x=${x} y=${y} width="1" height="1" />` : ''))}
    </svg>` : ''}
    <div class="qr-help">
      <b>Code: <code style="font-size:16px">${att.code}</code></b><br/>
      An admin of the band scans the QR (or types the code on golem.fm) and approves
      ${att.approve_url ? html` — or <a href=${safeHref(att.approve_url)} target="_blank" rel="noopener noreferrer">on this device</a>` : ''}.${' '}
      <b>Anyone at this screen can open what is kept on this golem</b>: upload your takes, then remove them from here.
      <div><button class="mini" onClick=${cancel}>cancel</button></div>
    </div>
  </div>`;

  return html`<div class="rb">
    <div class="rb-row">
      <b>Bands on this golem</b>
      ${attached.length ? attached.map(b => html`<span class="rb-chip" title=${'attached by ' + (b.attached_by || 'an admin of the band')}>
        ◈ ${esc(b.name || b.id)}
        <button class=${cls('rb-x', armDet === b.id && 'arm')} title=${'detach ' + (b.name || b.id) + ' from this golem'}
          onClick=${() => detach(b)}>${armDet === b.id ? 'detach?' : '✕'}</button></span>`)
        : html`<span class="muted">only yours</span>`}
      <span class="grow"></span>
      <button class="mini edit-only" onClick=${start}
        title="let another band use this golem: an admin of that band approves on golem.fm">+ Add a band</button>
    </div>
    ${msg ? html`<p class="muted small">${msg}</p>` : ''}
    ${note ? html`<p class="muted small">${esc(note.name || note.id)} was detached${note.pending_takes
      ? html` — <b>${note.pending_takes} take${note.pending_takes > 1 ? 's' : ''} never uploaded</b> stay here (Library ▸ Tracks ▸ Recordings)` : ''}.</p>` : ''}
  </div>`;
}
