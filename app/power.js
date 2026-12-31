// SPDX-License-Identifier: GPL-3.0-or-later
// ÉTEINDRE ET REDÉMARRER LE RACK (docs/installer.md §4, 2026-12-31) : l'ordinateur entier, pas seulement golem. Ouvert
// à tout appareil appairé (décision du mainteneur : une personne seule devant golem doit pouvoir tout y faire), et
// seulement sur un golem dédié — GET /api/system/power le dit. Servi à l'app (Settings ▸ System) et au Companion.
import { html, useState, useAsync, post } from './lib.js';
import { useConfirm } from './confirm-modal.js';

const ASK = {
  shutdown: { title: 'Shut down golem?', ok: 'Shut down',
    body: ['Turn your speakers down first. golem stops, then its computer turns itself off.',
           'To start it again, press the power button on the rack.'] },
  restart: { title: 'Restart golem?', ok: 'Restart',
    body: ['Turn your speakers down first. golem stops, its computer restarts, and golem comes back on its own.'] },
};

export function usePower() {
  const { data: pw, reload } = useAsync(() => fetch('/api/system/power').then(r => r.ok ? r.json() : {}).catch(() => ({})), []);
  const [err, setErr] = useState('');
  const [ask, confirmEl] = useConfirm();
  const go = async action => {
    setErr('');
    const a = ASK[action];
    const now = await fetch('/api/system/power').then(r => r.json()).catch(() => pw) || {};
    const rec = !!now.recording;
    if (!await ask({ ...a, danger: true, body: [rec && '⚠ A take is recording: it will be cut.', ...a.body] })) return;
    const r = await post('/api/system/power', { action, force: rec }).catch(e => e.body || { error: 'golem did not answer' });
    if (r.error) { setErr(r.error); reload(); }
  };
  return { known: !!pw, show: !!(pw && pw.dedicated), can: !!(pw && pw.available), why: (pw && pw.why) || '', err, go, confirmEl };
}

// Couvre l'écran de TOUS les appareils : l'état garde son dernier message une fois le bridge parti, donc le panneau
// reste jusqu'au premier état du golem revenu (ou de l'échec, qui rend l'écran).
export const PowerOverlay = ({ st, wsUp }) => {
  const p = st && st.ui && st.ui.power;
  if (!p) return '';
  const off = p.action === 'shutdown';
  return html`<div class="pw-over" role="status"><div>
    <b>${off ? 'golem is shutting down' : 'golem is restarting'}</b>
    <p>${off ? 'Wait until the power light is off before you unplug it. To start it again, press the power button on the rack.'
      : wsUp ? 'golem is stopping…' : 'This page comes back on its own in a minute or two.'}</p></div></div>`;
};
