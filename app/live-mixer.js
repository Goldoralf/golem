// SPDX-License-Identifier: GPL-3.0-or-later
// Le MIXER de /live (contrat docs/mixer.md, maquette « maison » validée) — doser ce qui
// sort du rack : les lanes d'instruments, les blocs de service, le clic. Plein écran sous la
// topbar, une tranche par source.
//
// CE QUE CET ÉCRAN RÈGLE : le D_VOL du SEND MATÉRIEL de chaque piste-source (le trim du rig),
// jamais le fader de piste (niveau de scène, autorité du preset) ni le bloc Volume (pédale EXP).
// Les niveaux sont du RIG : ils survivent aux recalls et aux redémarrages (config/mixer.json).
//
// 0 dB = UNITÉ, AUX TROIS QUARTS DU FADER (2026-11-28, le mainteneur : « la première fois tout est à fond ; il faudrait un
// niveau 0, pouvoir descendre beaucoup et monter un peu » — et le clic doit pouvoir être vraiment plus fort). Avant,
// le trim ne faisait qu'atténuer (0 dB en haut, bug volume 2026-07-23) : le gain revient, borné à +10 dB, et le
// trait du 0 se voit sur chaque rail. Course comme une table de mixage : fine autour de 0, serrée vers −∞.
//
// LINK — PAS UN MODE (refonte 2026-08-07, verdict : « j'aurais mis juste une case à
// cocher »). Chaque tranche porte une case PERMANENTE ; dès que deux sont cochées, bouger l'un
// de leurs faders les déplace toutes du même ÉCART en dB. Aucun état à comprendre, aucun clic
// d'entrée/sortie de mode — et la case ne coûte rien en hauteur puisqu'elle absorbe l'afficheur
// de dB, qui gaspillait 19 px pour un glyphe.
//
// ⚠ LE DELTA EST BORNÉ, PAS LES MEMBRES. Clamper chaque membre séparément détruit précisément
// ce que le groupe doit préserver : dès qu'un membre touche 0 dB il sature pendant que les
// autres continuent, et les écarts s'écrasent EN SILENCE. Le groupe touche le mur d'un bloc.
// Un groupe monte jusqu'à ce que son membre le plus haut touche +10 dB.
//
// Le mix d'ENREGISTREMENT suit ces niveaux (recopié sur le send vers la piste Recording) : la
// prise porte le mix complet tel qu'entendu ; les DI, eux, restent bruts.
//
// LE RACK DE SORTIE (docs/output-stage.md, maquette B, 2026-11-28) remplace le panneau de texte du bas : une rangée
// d'unités (live-rack.js). Le segment de l'en-tête bascule les faders en ENVOIS (« Reverb sends », « Delay sends » :
// ils virent au violet et montrent le niveau d'envoi de chaque tranche, comme « sends on fader » sur une console). Le
// clic reste sec, toujours ; une boucle passe par le Looper.
import { html, useState, useRef, useAsync, post, cls, esc, LoadGuard } from './lib.js';
import { RackBar, useLimiterMeter } from './live-rack.js';

const DB_MIN = -60, DB_MAX = 10;
const clampDb = v => Math.max(DB_MIN, Math.min(DB_MAX, Math.round(v * 2) / 2));
// la course : [dB, fraction de hauteur], linéaire entre deux points
const CURVE = [[-60, 0], [-40, 0.12], [-20, 0.32], [-10, 0.5], [0, 0.75], [10, 1]];
// un ENVOI va de −∞ à 0 dB (jamais de gain vers un AUX) : sa course occupe tout le rail
const SEND_CURVE = [[-60, 0], [-40, 0.15], [-20, 0.45], [-10, 0.7], [0, 1]];
const lerp = (x, a, b) => a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0]);
export const dbToFrac = (db, curve = CURVE) => { const top = curve[curve.length - 1][0];
  const v = Math.max(DB_MIN, Math.min(top, db ?? 0));
  for (let i = 1; i < curve.length; i++) if (v <= curve[i][0]) return lerp(v, curve[i - 1], curve[i]);
  return 1; };
export const fracToDb = (f, curve = CURVE) => { const v = Math.max(0, Math.min(1, f));
  for (let i = 1; i < curve.length; i++) if (v <= curve[i][1]) {
    const [a, b] = [curve[i - 1], curve[i]]; return a[0] + (v - a[1]) * (b[0] - a[0]) / (b[1] - a[1]); }
  return curve[curve.length - 1][0]; };
const UNITY = dbToFrac(0) * 100;
const fmt = db => (db == null || db <= DB_MIN) ? '−∞' : (db === 0 ? '0' : (db > 0 ? '+' : '−') + Math.abs(db).toFixed(Math.abs(db) < 10 ? 1 : 0));

// fader vertical tactile : la course CURVE (−60..+10, 0 aux trois quarts), bas de course = −∞ (send coupé) ; un double
// tap ramène à 0 dB.
// mode 'solo' : le tap saute à la position (attendu au doigt, et vrai aussi pour une tranche
// cochée SEULE — un groupe d'un est un fader normal). mode 'group' : le tap ne saute pas, le
// parent n'exploite que le DELTA depuis le début du geste.
// Throttle ~8/s (chaque envoi = une écriture de .command.json + un tick Reaper), envoi FINAL
// garanti au relâchement.
function Fader({ db, mode = 'solo', onStart, onChange, disabled, max = DB_MAX, curve = CURVE, send = false }) {
  const ref = useRef(null);
  const throttle = useRef({ t: 0, timer: null, last: null });
  const pct = dbToFrac(db, curve) * 100;

  const dbAt = (clientY) => {
    const r = ref.current.getBoundingClientRect();
    const frac = 1 - Math.max(0, Math.min(1, (clientY - r.top) / r.height));
    const v = Math.min(max, clampDb(fracToDb(frac, curve)));  // une boucle du looper s'arrête à 0 dB (son JSFX)
    if (send) return v;                                     // un envoi n'a pas d'unité où accrocher : 0 est son haut
    return Math.abs(v) <= 0.75 ? 0 : v;                     // l'unité « accroche » : un doigt ne vise pas un demi-dB
  };
  const emit = (v, final) => {
    const th = throttle.current;
    th.last = v;
    const now = Date.now();
    if (final || now - th.t > 120) {
      th.t = now;
      if (th.timer) { clearTimeout(th.timer); th.timer = null; }
      onChange(v);
    } else if (!th.timer) {
      th.timer = setTimeout(() => { th.timer = null; th.t = Date.now(); onChange(th.last); }, 130);
    }
  };
  const down = (e) => {
    if (disabled) return;
    // ⚠ capturer l'ÉLÉMENT : e.currentTarget n'est valide que pendant la dispatch — dans un
    // handler différé (up) il est null, et le removeEventListener plantait au relâchement
    const el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    onStart && onStart(dbAt(e.clientY));
    if (mode === 'solo') emit(dbAt(e.clientY), false);      // group : delta pur, personne ne saute
    const move = ev => emit(dbAt(ev.clientY), false);
    const up = ev => {
      emit(dbAt(ev.clientY), true);
      el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', up);
    };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', up);
  };

  return html`<div class=${cls('lmx-fader', disabled && 'off', send && 'lmx-send')} ref=${ref} onPointerDown=${down}
    onDblClick=${() => { if (!disabled && mode === 'solo' && !send) onChange(0); }}>
    <div class="lmx-rail">
      <div class="lmx-fill" style=${`height:${pct}%`} />
      ${!send && html`<div class="lmx-unity" style=${`bottom:${UNITY}%`} title="0 dB — double tap to come back here" />`}
      <div class="lmx-knob" style=${`bottom:calc(${pct}% - 9px)`} />
    </div>
  </div>`;
}

export function LiveMixer({ rig, onClose }) {
  const { data, err, reload } = useAsync(() => fetch('/api/mixer').then(r => r.json()), []);
  // état optimiste : le fader suit le doigt, le POST confirme — sans ça chaque throttle
  // ferait sauter le curseur en arrière le temps de l'aller-retour
  const [local, setLocal] = useState({});
  // la sélection meurt à la fermeture du mixer, elle n'est JAMAIS persistée : un groupe qui
  // survivrait invisiblement, c'est le doigt qui traîne différé de trois jours
  const [sel, setSel] = useState([]);
  const gesture = useRef(null);
  const [view, setView] = useState('mix');              // 'mix' | 'reverb' | 'delay' — les faders montrent quoi
  const [sheet, setSheet] = useState(null);             // l'unité du rack ouverte en tiroir
  const [sendsLocal, setSendsLocal] = useState({});
  const tele = useLimiterMeter(data && data.rack && data.rack.telemetry);

  if (!data || !data.sources) return html`<${LoadGuard} err=${err} reload=${reload} label="Reading the mixer…" />`;
  const st = (rig && rig.state) || {};
  const lv = { ...data.levels };
  for (const [k, v] of Object.entries(local)) lv[k] = { ...lv[k], ...v };
  const dbOf = id => (lv[id] || {}).db ?? 0;

  // une source qui a disparu du preset ne doit plus peser dans un geste de groupe : on écrirait
  // des niveaux pour une piste absente, invisiblement
  const alive = data.sources.filter(s => s.present).map(s => s.id);
  const group = sel.filter(id => alive.includes(id));
  const linked = id => group.includes(id);

  // une tranche de BOUCLE (« loop:N ») : son volume vit dans le looper (et la table du preset), pas dans un send
  const loopSlot = id => String(id).startsWith('loop:') ? +String(id).slice(5) : null;
  const maxOf = id => (loopSlot(id) != null ? 0 : DB_MAX);     // le plafond d'une tranche (une boucle : 0 dB)
  const postLoop = (id, ch) => post('/api/looper', { op: 'level', slot: loopSlot(id), ...ch }).catch(() => {});
  const postOne = (id, db) => {
    setLocal(l => ({ ...l, [id]: { ...l[id], db } }));
    if (loopSlot(id) != null) postLoop(id, { db });
    else post('/api/mixer', { source: id, db }).catch(() => {});
  };
  const postGroup = (changes) => {                  // {id: db} — UNE requête pour tout le geste
    setLocal(l => {
      const n = { ...l };
      for (const [id, db] of Object.entries(changes)) n[id] = { ...n[id], db };
      return n;
    });
    const ch = Object.entries(changes);
    ch.filter(([id]) => loopSlot(id) != null).forEach(([id, db]) => postLoop(id, { db }));
    const mx = ch.filter(([id]) => loopSlot(id) == null);
    if (mx.length) post('/api/mixer', { levels: Object.fromEntries(mx.map(([id, db]) => [id, { db }])) }).catch(() => {});
  };
  const toggleMute = (id) => {
    const mute = !(lv[id] || {}).mute;
    setLocal(l => ({ ...l, [id]: { ...l[id], mute } }));
    if (loopSlot(id) != null) postLoop(id, { mute });
    else post('/api/mixer', { source: id, mute }).catch(() => {});
  };
  const toggleLink = (id) => setSel(s => s.includes(id) ? s.filter(x => x !== id) : [...s, id]);

  // ≥ 2 pour coupler : une case cochée seule est « armée », son fader reste un fader normal
  const modeFor = (id) => (group.length >= 2 && linked(id)) ? 'group' : 'solo';
  const startFor = (id) => (tapDb) => {
    if (modeFor(id) !== 'group') { gesture.current = null; return; }
    gesture.current = { ids: [...group], base: Object.fromEntries(group.map(s => [s, dbOf(s)])), first: tapDb };
  };
  const changeFor = (id) => (db) => {
    const g = gesture.current;
    if (!g) { postOne(id, db); return; }
    const bases = g.ids.map(s => g.base[s]);
    // ⚠ borner le DELTA (pas les membres) : le groupe touche le mur d'un seul bloc, les écarts
    // survivent. Clamper membre par membre les écraserait dès qu'un seul sature.
    const delta = Math.max(DB_MIN - Math.min(...bases),
                  Math.min(...g.ids.map(s => maxOf(s) - g.base[s]), db - g.first));
    postGroup(Object.fromEntries(g.ids.map(s => [s, clampDb(g.base[s] + delta)])));
  };

  const main = (data.destinations || []).find(d => !d.virtual);
  const recording = !!(st.perf && (st.perf.recording || st.perf.state === 'rec'));
  // les envois : seulement quand l'AUX existe sur cette paire (une table classe 3 n'en a pas)
  const stage = data.rack;
  const d0 = stage && stage.dests && stage.dests[0];
  const hasAux = !!(d0 && d0.units && d0.units.reverb && d0.units.reverb.available);
  const sendsMode = hasAux && (view === 'reverb' || view === 'delay');
  const sendOf = id => ((sendsLocal[id] || {})[view]) ?? (((data.sends || {})[id] || {})[view]);
  const postSend = (id, db) => {
    setSendsLocal(l => ({ ...l, [id]: { ...l[id], [view]: db } }));
    post('/api/mixer/send', { source: id, aux: view, db }).catch(() => {});
  };
  const warn = Object.values(tele || {}).some(x => x && x.warn);

  return html`<div class="lmx">
    <section class="card-panel lmx-head">
      <b>Mixer</b>
      <span class="lmx-dest">→ ${main ? esc(main.label + (main.role ? ' · ' + main.role : '')) : 'the outputs'}</span>
      ${hasAux && html`<span class="lmx-seg">
        ${[['mix', 'Mix'], ['reverb', 'Reverb sends'], ['delay', 'Delay sends']].map(([k, l]) => html`<button
          class=${cls(view === k && 'on', k !== 'mix' && 'aux')} onClick=${() => { setView(k); setSheet(null); }}>${l}</button>`)}
      </span>`}
      <span class="lmx-spacer" />
      ${warn && html`<span class="lmx-warn" title="The limiter is reducing more than 1 dB often, or by more than 3 dB">
        ⚠ Limiter working often — lower the trims</span>`}
      <span class=${cls('lmx-rec', recording && 'on')}
        title="The recording mix follows these levels — DIs stay raw.">● rec mix follows</span>
      <button class="chip" onClick=${onClose}>Done</button>
    </section>
    <section class=${cls('card-panel lmx-strips', sendsMode && 'lmx-sends')}>
      ${sendsMode && data.sources.map(s => {
        // le MODE ENVOIS : le fader de chaque tranche = son envoi vers l'AUX (post-trim), le clic reste sec
        const dry = s.id === 'click' || s.kind === 'loop';
        const v = sendOf(s.id);
        return html`<div class=${cls('lmx-strip', !s.present && 'off')}>
          <i>${esc(s.label)}</i><small>${esc(s.sub || '')}</small>
          <span class="lmx-sendtag">${dry ? '\u00a0' : (view === 'reverb' ? '→ REVERB' : '→ DELAY')}</span>
          <div class="lmx-body">
            ${dry ? html`<div class="lmx-dry">${s.kind === 'loop' ? html`via<br />looper` : html`stays<br />dry`}</div>`
              : html`<${Fader} db=${v ?? -60} disabled=${!s.present} max=${0} curve=${SEND_CURVE} send=${true}
                  onChange=${db => postSend(s.id, db)} />`}
          </div>
          <div class="lmx-link lmx-sendval"><b>${dry ? '—' : fmt(v ?? -60)}</b></div>
          <div class="lmx-mute lmx-sendlbl">SEND</div>
        </div>`;
      })}
      ${!sendsMode && data.sources.map((s, i) => {
        const v = lv[s.id] || {};
        const on = linked(s.id);
        // la barre de liaison ne s'allume qu'à partir de DEUX : cochée seule = armée, pas couplée
        const prev = i > 0 && linked(data.sources[i - 1].id) && group.length >= 2;
        const next = i < data.sources.length - 1 && linked(data.sources[i + 1].id) && group.length >= 2;
        const meter = st.levels ? (st.levels[s.id] ?? (s.role ? st.levels[s.role] : null) ?? null) : null;   // par entrée (in1, in2…), repli par rôle
        return html`<div class=${cls('lmx-strip', !s.present && 'off', s.kind === 'loop' && 'lmx-loop')}
          title=${s.present ? '' : 'not in this preset — the level is kept and will apply when it is'}>
          <i>${esc(s.label)}</i><small>${esc(s.sub || '')}</small>
          <div class="lmx-body">
            <${Fader} db=${v.db ?? 0} disabled=${!s.present} mode=${modeFor(s.id)} max=${maxOf(s.id)}
              onStart=${startFor(s.id)} onChange=${changeFor(s.id)} />
            ${/* la gouttière est RÉSERVÉE sur les 8 même sans mesure : sinon les knobs des
                  tranches qui en ont une ne sont pas sur la même verticale que les autres, et
                  8 knobs désalignés, ça se voit avant tout le reste */''}
            <div class=${cls('lmx-meter', meter == null && 'ghost')}>
              <div style=${`height:${Math.round((meter || 0) * 100)}%`} /></div>
          </div>
          <button class=${cls('lmx-link', on && 'on', prev && 'l', next && 'r')}
            disabled=${!s.present}
            title=${on ? 'linked — drag any linked fader, they all move together'
                       : 'link this strip: check two or more, then drag one fader'}
            aria-pressed=${on ? 'true' : 'false'}
            onClick=${() => s.present && toggleLink(s.id)}>
            <em /><b>${fmt(v.db ?? 0)}</b>
          </button>
          <button class=${cls('lmx-mute', v.mute && 'on')} disabled=${!s.present}
            onClick=${() => toggleMute(s.id)}>${v.mute ? 'MUTED' : 'MUTE'}</button>
        </div>`;
      })}
    </section>
    <${RackBar} stage=${stage} tele=${tele} view=${view} setView=${v => { setView(v); }} sheet=${sheet} setSheet=${setSheet}
      onChanged=${reload} />
  </div>`;
}
