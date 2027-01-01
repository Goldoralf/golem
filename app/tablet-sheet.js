// SPDX-License-Identifier: GPL-3.0-or-later
// « Continue on a tablet » (docs/installer.md §4) : desktop -> server, SANS couper le son. UN SEUL panneau, ouvert par
// le 📱 de la coquille (app/device.html) et par Settings ▸ System ▸ Dashboard quand golem a une fenêtre — la page de l'app appelle
// alors celui de la coquille (lib.js shellTabletSheet), qui couvre toute la fenêtre et la ferme à la fin.
// DOM nu, sans Preact : la coquille n'est pas l'app. Il vit dans le document qui l'a importé.
//
// Le moteur ne bouge pas : seule la fenêtre s'en va (onClose — /api/ui/quit sans stop, qui marque la fermeture VOULUE ;
// la croix système, elle, arrête golem desktop — 2026-11-08). Avant, on
// donne ce dont la tablette a besoin : l'adresse qui MARCHE (le nom s'il répond, sinon l'IP — /api/network/open-url),
// et le ticket « Connect a device » (QR et code) : sans lui, une tablette ne pourrait pas arrêter golem, et sans fenêtre
// personne d'autre ne le peut.

const CSS = `
#tab-sheet{position:fixed; inset:0; z-index:30; display:flex; align-items:center; justify-content:center;
  background:rgba(7,8,10,.78)}
#tab-sheet[data-off]{display:none}
.ts-card{width:min(560px, calc(100vw - 32px)); background:#15171b; border:1px solid #2a2e35; border-radius:14px;
  padding:18px 20px; color:#e7ecf2; font:13px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  display:flex; flex-direction:column; gap:12px; box-shadow:0 18px 48px rgba(0,0,0,.6)}
.ts-card h2{margin:0; font-size:17px}
.ts-card .ts-row{display:flex; gap:16px; align-items:center}
.ts-card img{width:150px; height:150px; background:#fff; border-radius:10px; padding:6px; flex:none}
.ts-card .ts-url{font:600 15px ui-monospace,monospace; word-break:break-all}
.ts-card .ts-mute{color:#8a94a3}
.ts-card .ts-code{font:700 26px ui-monospace,monospace; letter-spacing:.18em; color:#ffb020}
.ts-card .ts-foot{display:flex; gap:10px; justify-content:flex-end; align-items:center}
.ts-card button{height:40px; padding:0 16px; border-radius:9px; border:1px solid #2a2e35; background:#1c2028;
  color:#e7ecf2; font:600 13px system-ui,sans-serif; cursor:pointer}
.ts-card button.go{background:var(--accent, #ff5a3c); border-color:var(--accent, #ff5a3c); color:#fff}
.ts-card button.link{height:auto; padding:0; border:none; background:none; color:#8a94a3; text-decoration:underline}
`;

const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

/** Ouvre le panneau. `onClose` : ferme la fenêtre golem (absent = on n'est pas dans une fenêtre : « Done »). */
export async function openTabletSheet({ onClose } = {}) {
  if (!document.getElementById('tab-sheet-css')) {
    const st = document.createElement('style');
    st.id = 'tab-sheet-css'; st.textContent = CSS;
    document.head.appendChild(st);
  }
  let el = document.getElementById('tab-sheet');
  if (!el) {
    el = document.createElement('div');
    el.id = 'tab-sheet';
    el.onclick = e => { if (e.target === el) el.dataset.off = ''; };
    document.body.appendChild(el);
  }
  delete el.dataset.off;
  el.innerHTML = '<div class="ts-card"><h2>Continue on a tablet</h2><p class="ts-mute">reading the address…</p></div>';
  const j = u => fetch(u, { cache: 'no-store' }).then(r => r.ok ? r.json() : null).catch(() => null);
  const [open, devs] = await Promise.all([j('/api/network/open-url'), j('/api/auth/devices')]);
  const url = (open && open.url) || ('http://' + location.hostname + ':' + location.port + '/');
  const main = ((devs && devs.devices) || []).some(d => d.admin);
  // le MÊME ticket que « Connect a device » (docs/pairing.md) : le QR et le code connectent, l'un ou l'autre
  const tk = await fetch('/api/auth/pair-code', { method: 'POST' }).then(r => r.ok ? r.json() : null).catch(() => null);
  const addr = url.replace(/^https?:\/\//, '').replace(/\/(app\/?)?$/, '');
  el.innerHTML = `<div class="ts-card">
    <h2>Continue on a tablet</h2>
    <div class="ts-row"><img src="${tk && tk.id ? '/api/auth/qr?invite=' + encodeURIComponent(tk.id) : '/api/network/open-qr?v=' + Date.now()}" alt="QR: connect the tablet">
      <div><div class="ts-mute"><b>Scan</b> with the tablet, or open</div><div class="ts-url">${esc(addr)}</div>
        ${tk && tk.code ? `<div class="ts-mute">and type</div><div class="ts-code">${esc(tk.code.slice(0, 3) + ' ' + tk.code.slice(3))}</div>` : ''}
        ${open && !open.named ? '<div class="ts-mute">on the same Wi-Fi as this computer</div>' : ''}</div></div>
    ${main ? '<div class="ts-mute">A tablet already connected only needs to open golem.</div>' : ''}
    <div class="ts-mute">${onClose
      ? 'This window closes; golem keeps running and the sound does not stop. Open golem again to get the window back.'
      : 'golem keeps running; the sound does not stop.'}</div>
    <div class="ts-foot">${onClose ? '<button id="ts-cancel">Cancel</button><button class="go" id="ts-go">Close this window</button>'
      : '<button class="go" id="ts-cancel">Done</button>'}</div>
  </div>`;
  document.getElementById('ts-cancel').onclick = () => { el.dataset.off = ''; };
  const go = document.getElementById('ts-go');
  if (go) go.onclick = () => onClose();
}
