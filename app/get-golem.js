// SPDX-License-Identifier: GPL-3.0-or-later
// « INSTALLE GOLEM SUR CE PC AUSSI » (demande du mainteneur, 2026-12-31) : la première fois qu'un ORDINATEUR ouvre dans son
// navigateur le golem d'une autre machine. golem installé ici, `golem remote` ouvre ce même golem dans la fenêtre de golem
// desktop. Une seule fois par navigateur et par adresse ; jamais sur un téléphone, une tablette, le golem lui-même, ni
// dans la fenêtre golem (golemShell).
import { html, useState, useEffect, golemShell } from './lib.js';

const KEY = 'golem.get-golem.seen';
const seen = () => { try { return !!localStorage.getItem(KEY); } catch { return true; } };

export function GetGolem() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (seen() || golemShell() || window.parent !== window) return;
    fetch('/api/auth/whoami').then(r => r.json())
      .then(w => setOn(!!(w && !w.local && w.device && w.device.kind === 'Computer'))).catch(() => {});
  }, []);
  if (!on) return '';
  const close = () => { try { localStorage.setItem(KEY, '1'); } catch { /* navigation privée : redit la prochaine fois */ } setOn(false); };
  return html`<div class="gg-wrap" role="dialog" aria-label="Install golem on this computer too"><div class="gg-card">
    <h2>Install golem on this computer too</h2>
    <p>You can then control this golem completely from the golem desktop window, instead of a browser tab.</p>
    <ol><li>Install golem on this computer.</li>
      <li>Open <b>Connect to another golem</b> <span class="muted">(Linux: right-click the golem icon; Windows: Start menu; macOS: Applications)</span>.</li>
      <li>Choose this golem in the list: <b class="gg-url">${location.host.replace(/:8770$/, '')}</b></li></ol>
    <div class="gg-acts"><button class="chip" onClick=${close}>Continue in the browser</button>
      <a class="chip accent" href="https://github.com/Goldoralf/golem#install" target="_blank" rel="noopener" onClick=${close}>Get golem ↗</a></div>
  </div></div>`;
}
