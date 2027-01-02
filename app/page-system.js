// SPDX-License-Identifier: GPL-3.0-or-later
// Page Système — 3 sous-onglets :
//   Dashboard : santé LIVE (WebSocket) avec ACTIONS dans les tuiles en défaut (restart bridge/Reaper,
//               resync OSC, gouverneur) + buffer audio Reaper réglable (chips 64…512).
//   Content   : inventaire (presets/scènes, amps/cabs/pédales, blocs FX, templates, slots FCB).
//   Update    : mise à jour git bornée aux RELEASES (tags) — check réseau + bascule + restart bridge.
import { HealthPage } from './page-health.js';
import { CpuCoresPanel } from './page-cpu-cores.js';
import { DisplayPanel } from './page-display.js';   // les animations de l'écran (2026-11-25)
import { healthDot } from './health-model.mjs';
import { html, useAsync, useState, useEffect, useRef, post, del, cls, esc, go, shellTabletSheet, setTopAction, LATENCY_WHY, latencyLabel } from './lib.js';
import { Icon, ModeIcon } from './icons.js';
import { usePower } from './power.js';
import { RecPanel } from './designer-sheets.js';
import { FootListPicker, INSTRUMENT } from './foot-list-picker.js';   // la liste au pied d'un mode (2026-10-15)

// faisabilité par taille de buffer (guitare live @48 kHz, Volt en USB)
const BUF_HINT = {
  64: 'aggressive — USB dropouts likely, try only with perf governor',
  96: 'tight — great feel, watch xruns',
  128: 'live sweet spot (default)',
  192: 'safe live',
  256: 'comfortable — latency starts to be felt',
  384: 'high latency — studio/mix only',
  512: 'high latency — studio/mix only',
  1024: 'very high latency — mixing only',
  2048: 'very high latency — mixing only',
};

// tuile de statut : LED (ok/warn/bad, pulse si non-ok) + nom + détail + ACTION optionnelle
// action = {label, onClick, busy, nav} — le bouton vit DANS la tuile (agir là où c'est rouge). `nav` = il ne fait
// qu'emmener ailleurs : il reste en lecture seule ; une action (restart, boost) disparaît (edit-only, docs/shell.md §2).
// `extra` : une seconde commande, compacte, devant l'action (le « Auto » du boost CPU)
const Tile = (name, detail, state, action, extra) => html`<div class=${cls('tile-st', state)}>
  <span class="tile-led"></span>
  <div class="tile-txt"><div class="tile-nm">${name}</div><div class="tile-dt">${detail}</div></div>
  ${extra ? html`<button class=${cls('tile-act tile-act-sm edit-only', extra.on && 'on')} title=${extra.title || ''}
    aria-label=${extra.aria || extra.label} onClick=${extra.onClick}>${extra.label}</button>` : ''}
  ${action ? html`<button class=${cls('tile-act', !action.nav && 'edit-only')} disabled=${!!action.busy}
    onClick=${action.onClick}>${action.busy ? '⏳' : action.label}</button>` : ''}
  ${!action && (state === 'bad' || state === 'warn') ? html`<span class="tile-flag">!</span>` : ''}
</div>`;

// ── sous-onglet Mode (docs/modes.md) — le « contrat d'attention » ─────────────
// 4 cartes (une par mode livré) : icône, description, services montés, verrou.
// Le mode courant vient du state WS (rig.state.mode) ; bascule = POST /api/mode.
// vocabulaire ALIGNÉ sur les instruments du patch Soundcard (patch.INSTRUMENTS : guitar/bass/
// voice/keys/drums/pads/line) + les outils logiciels de la lane Players/Recorder du Designer
const SVC_LABELS = { guitar: 'Guitar', bass: 'Bass', voice: 'Voice', drums: 'Drums', line: 'Line',
  keys: 'Keys', pads: 'Pads', looper: 'Looper', backing: 'Backing', sample: 'Sample', perfrec: 'Rec',
  standard: 'Standards', drummachine: 'Drum machine', arrangement: 'Arrangement', compo: 'Riff' };
// couture Mode ⇄ Soundcard (2026-07-19) : les services d'ENTRÉE parlent le langage
// du patch (icônes/labels de la carte), les OUTILS logiciels sont séparés.
// « Rec » a quitté Tools (2026-09-08) : le REC n'est pas un outil qu'on joue, c'est une décision
// sur ce que devient la soirée — la rangée REC porte les trois états (Off · Global · Custom).
const TOOL_SVCS = ['backing', 'standard', 'sample', 'drummachine', 'looper', 'compo'];   // + Compo (docs/compo.md §7)   // ordre 2026-09-08   // + Standards, Drum machine (2026-09-08)
// politique du métronome par mode (docs/modes.md) : sa config est globale, son DÉCLENCHEMENT
// dépend de la situation de jeu — un click qui fuit en façade sur scène, jamais.
const CLICK_MODES = [
  ['off', 'Off', 'the metronome never starts in this mode'],
  ['preset', 'Per preset', "the Click block of the loaded preset decides"],
  ['manual', 'Manual', 'a plain on/off switch, independent from presets'],
];
// vues de la page Live (mode.ui.live) — miroir de modes.LIVE_VIEWS côté bridge.
// docs/live-pages.md (2026-10-15) : la Timeline devient deux pages ; l'id `timeline` reste celui du Concert
const LIVE_VIEWS = [
  ['pedalboard', 'Pedalboard', 'stomps, scenes and banks, laid out as on the floor'],
  ['rehearsal', 'Rehearsal', 'pick a section of the song, start the band from it, loop it'],
  ['timeline', 'Concert', 'readable from 2 m: the section, the bar, what comes next'],
];

// qui décide du son (mode.sound) — miroir de modes.SOUND_FROM
const SOUND_FROM = [
  ['player', 'Each player', 'Everyone explores on their own. Nobody changes someone else’s sound.'],
  ['preset', 'The preset', 'One preset for the whole band. Each section sets everyone’s scene.'],
];
// CE QU'UN JOUEUR PEUT FAIRE, déduit du choix du dessus (docs/modes.md §4.7) : [libellé, oui/non, champ réglable, pourquoi].
// Un seul interrupteur par cas : celui qui n'aurait aucun effet n'est pas proposé.
const modeRules = m => { const free = m.sound !== 'preset'; return [
  ['Choose their own patch and scene', free, '', free ? '' : 'set by section'],
  ['Use their own stomps', free || m.own_stomps !== false, free ? '' : 'own_stomps', free ? '' : 'from their phone'],
  ['Play without a preset', free, '', free ? '' : 'make a song first'],
  ['Change the song structure', free && m.edit_structure !== false, free ? 'edit_structure' : '', free ? 'in a rehearsal' : 'in the Designer only'],
]; };
// une entrée de la carte joue-t-elle dans ce mode ? Le veto de son RÔLE, puis celui de l'entrée elle-même
const nameOfSound = m => (SOUND_FROM.find(o => o[0] === m.sound) || SOUND_FROM[0])[1];
const roleOn = (m, r) => { const on = k => (m.services || {})[k] !== false; return r === 'keys-pads' ? on('keys') || on('pads') : on(r); };
const inputOn = (m, role, key) => roleOn(m, role) && !(m.inputs_off || []).includes(key);

// une fenêtre de réglage : un titre, le contenu, Close (touche Échap ou tap à côté)
function ModePop({ title, sub, onClose, children }) {
  useEffect(() => { const k = e => e.key === 'Escape' && onClose(); addEventListener('keydown', k); return () => removeEventListener('keydown', k); }, [onClose]);
  return html`<div class="detail" onClick=${e => e.target.classList.contains('detail') && onClose()}>
    <div class="detail-card md-pop" role="dialog" aria-modal="true" aria-label=${title}>
      <h2>${title}</h2>${sub ? html`<p class="md-sub">${sub}</p>` : ''}${children}
      <button class="md-close" onClick=${onClose}>Close</button></div></div>`;
}

// LA PAGE MODE (mockups/mode-rules.html, validée le 2027-01-02) : les modes à gauche ; à droite UNE question — qui décide
// du son — et ce qu'elle permet à un joueur, puis les neuf réglages techniques en tuiles (valeur lisible, un tap ouvre le
// choix). Seconde vue : tous les modes côte à côte (#/system/mode/compare).
export function ModePanel({ rig, desktop, platform, view }) {
  const { data, reload } = useAsync(() => fetch('/api/modes').then(r => r.json()), []);
  const { data: cards, reload: reloadCards } = useAsync(() => fetch('/api/cards').then(r => r.json()), []);
  const { data: roster } = useAsync(() => fetch('/api/band').then(r => r.json()), []);
  // la LISTE AU PIED par défaut du mode (docs/patches.md §7) : setlists ▤ et banks de sons ⛓
  const { data: lists } = useAsync(() => fetch('/api/setlists').then(r => r.json()).catch(() => null), []);
  const cur = (((rig && rig.state) || {}).mode) || {};
  // mode ACTIF : /api/modes.current (refetché par api() après chaque action -> toujours frais),
  // le state WS en repli — ceinture et bretelles contre une page qui raterait un push
  const curId = (data && data.current) || cur.id;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  const api = async (path, body) => {
    setBusy(true); setErr(null);
    // un non-2xx avec un corps JSON (409 needs_confirm, verrou…) revient COMME réponse : c'est
    // `pick` qui sait quoi en faire ; sans corps, l'erreur brute s'affiche
    const r = await post(path, body).catch(e => (e && e.body && typeof e.body === 'object') ? { ...e.body, status: e.status } : { error: String(e) });
    if (r && r.error && !r.needs_confirm) setErr(r.error);
    await reload();
    setBusy(false);
    return r;
  };
  // Un mode peut déclarer l'ESPACE de destination des prises. Quand la bascule tombe pendant
  // un enregistrement ou depuis un mode verrouillé, le bridge répond 409 needs_confirm : la
  // prise EN COURS ne bouge pas (son tag est gelé à son départ), c'est la SUIVANTE qui change
  // — et ça se dit avant, pas après.
  const pick = async id => {
    if (id === curId || busy) return;
    const r = await api('/api/mode', { id });
    if (r && r.needs_confirm) {
      const name = ((((roster || {}).bands) || []).find(b => b.id === r.band) || {}).name || r.band;
      setErr(null);
      if (confirm(r.message + '\n\nSwitch anyway, and record to ' + name + ' from now on?')) {
        await api('/api/mode', { id, confirm: true });
      }
    }
  };
  const svcVal = (m, k) => (m.services || {})[k] !== false;   // absent = autorisé
  // toggle : préserve les services déjà posés + bascule k. Le backend filtre sur modes.SERVICES
  // et un service absent = autorisé -> n'envoyer que les vetos suffit. Édition DIRECTE (plus de
  // crayon, décision 2026-07-26) : chaque chip est togglable en place, sur toutes les cartes.
  const toggleSvc = (m, k) => {
    const services = { ...(m.services || {}) };
    services[k] = !svcVal(m, k);
    api('/api/mode/update', { id: m.id, services });
  };
  const reset = m => api('/api/mode/reset', { id: m.id });

  const modes = (data && data.modes) || [];
  // le patch de la carte ACTIVE (state WS)
  const patchSt = (((rig && rig.state) || {}).inputmap) || {};
  // ── carte DÉCLARÉE par le mode : « Any » + toutes les cartes déjà rencontrées (registre
  // gear-registry) + celle qui est branchée. Déclarer une carte, c'est ce qui permet au rack
  // de RAPPELER le mode quand on adopte cette carte (docs/modes.md §4) — et ce qui allume le
  // badge « not connected » quand elle n'est pas là.
  // les cartes marquées « jamais proposée » (l'audio générique d'un dock) sont hors registre ici :
  // ce sont des interfaces qu'on ne joue pas, elles n'ont rien à faire dans un choix de mode.
  const cardIds = [...new Set(((cards || {}).registry || []).filter(c => !c.ignored).map(c => 'hw:' + c.id)
    .concat(patchSt.card ? [patchSt.card] : []))];
  const cardChoices = [{ id: '', label: 'Any card' },
    ...cardIds.map(id => ({ id, label: id.replace(/^hw:/, '') }))];
  // ── ESPACE déclaré par le mode : « Home » enregistre pour l'espace perso, « Rehearsal » et
  // « Gig » pour le groupe. Le musicien ne tague plus rien, il choisit un mode. Même contrat
  // que la carte : « Keep current » = le mode ne touche à rien (défaut des 5 modes d'usine).
  // La valeur est un bands[].id opaque, jamais un slug — on n'affiche que le nom.
  const spaces = ((roster || {}).bands) || [];
  // Pas de « Keep current » (retour 2026-09-07) : ce troisième sens — « le mode ne touche
  // à rien » — n'existe pas ici, on choisit l'espace et c'est tout. Le désarmement, lui, existe
  // toujours : il était un RE-TAP sur la pastille active, que rien à l'écran n'annonçait ; il
  // s'appelle « None » depuis que la rangée est un segmenté (2026-09-20). Même geste, un nom.
  const spaceChoices = [{ id: '', label: 'Any space' },
    ...spaces.map(b => ({ id: b.id, label: (b.kind === 'personal' ? '👤 ' : '') + (b.name || b.id) }))];
  const spaceName = id => (spaces.find(b => b.id === id) || {}).name;
  // ── MAÎTRE / DÉTAIL (refonte 2026-07-29, rapport de l'agent UX) ───────────────────────────
  // La grille de 8 cartes de 362 px ne tenait pas dans l'écran (2,9 écrans à 800×480 : Gig et
  // Show sous la ligne de flottaison), et surtout elle rendait le geste RARE (éditer un chip)
  // intapable — 70 cibles de 21 px séparées de 4 px, soit la moitié du plancher tactile, où un
  // faux tap DÉMONTE une entrée en silence. On le découvrait au concert.
  //
  // Règle qui fait tout marcher : **le bandeau SÉLECTIONNE, il n'ACTIVE pas.** Lire Gig ne doit
  // pas verrouiller l'UI. L'activation est une action primaire LIBELLÉE dans le détail. Ça coûte
  // un tap de plus, sur des cibles de 118 px et 46 px au lieu de 34 : basculer démonte et remonte
  // le rig, ça mérite d'être dit avant de le faire.
  const [sel, setSel] = useState(null);
  const cur2 = modes.find(m => m.id === (sel || curId)) || modes[0] || null;
  // le tiroir du REC depuis la page Modes (2026-09-08) : il édite LA config globale — la même
  // que le bloc Rec du Designer. Pas de réglage par mode : un mode enregistre (avec la globale) ou pas.
  const [recOpen, setRecOpen] = useState(false);
  const [footPick, setFootPick] = useState(false);     // le modal de la liste au pied (foot-list-picker.js)
  const [inArm, setInArm] = useState(null);             // la pastille d'entrée qui laisserait le mode muet, armée
  // LES ENTRÉES DE LA CARTE DU MODE (2026-09-09) : Home sur la Volt = IN 1 Guitar, IN 2 Voice ;
  // Gig sur la 8×8 = IN 1 Guitar 1 … IN 7 Keys. Le patch appartient à la CARTE (input-map.md) ; le
  // mode la déclare et NOMME ses entrées — éditable même débranchée (/api/inputmap?card=).
  const [ioOpen, setIoOpen] = useState(false);
  const [ioMap, setIoMap] = useState(null);
  const ioCard = cur2 && cur2.card ? cur2.card.replace(/^hw:/, '') : (patchSt.card || '').replace(/^hw:/, '');
  const loadIo = () => ioCard && fetch('/api/inputmap?card=' + encodeURIComponent(ioCard)).then(r => r.json()).then(setIoMap).catch(() => setIoMap(null));
  useEffect(() => { loadIo(); }, [ioCard]);                 // la rangée Inputs en a besoin, pas seulement la feuille
  // les ENTRÉES NUMÉROTÉES de la carte du mode, chacune on/off pour CE mode (2026-09-09 : « dans
  // Gig je devrais avoir la liste complète ») — remplace les quatre vetos par instrument de la carte branchée
  // entrées audio de la carte du mode + ports USB du RACK (liés) — même clé rôle#numéro pour les deux
  const inputChips = [...(((ioMap || {}).inputs || [])), ...(((ioMap || {}).usb || []).filter(u => u.bound))]
    .filter(e => e.role && e.role !== 'none' && e.nth != null)
    .map(e => ({ key: e.role + '#' + e.nth, label: e.name, icon: e.role, person: e.person_name }));
  // COUPER LA DERNIÈRE ENTRÉE JOUÉE demande un second tap (docs/modes.md §3.2, 2026-10-24) : un testeur Windows avait
  // coupé « Guitar 1 », sa seule entrée, dans Pedalboard — chaque son guitare était refusé, sans qu'il le relie au mode
  const toggleInput = (m, it) => { const k = it.key, off = new Set(m.inputs_off || []), on = inputOn(m, it.icon, k);
    if (on && inArm !== k && inputChips.every(c => c.key === k || !inputOn(m, c.icon, c.key))) {
      setInArm(k); setTimeout(() => setInArm(a => a === k ? null : a), 3000); return; }
    setInArm(null);
    if (on) off.add(k); else off.delete(k);
    // rallumer une entrée dont le mode coupe TOUT le rôle : le rôle revient, les autres entrées du rôle restent coupées
    const body = { id: m.id, inputs_off: [...off] };
    if (!on && !roleOn(m, it.icon)) {
      body.services = { ...(m.services || {}), ...Object.fromEntries((it.icon === 'keys-pads' ? ['keys', 'pads'] : [it.icon]).map(r => [r, true])) };
      body.inputs_off = [...new Set([...off, ...inputChips.filter(c => c.icon === it.icon && c.key !== k).map(c => c.key)])];
    }
    api('/api/mode/update', body); };
  const ioSet = async body => { await post('/api/inputmap', { card: ioCard, kind: 'input', ...body })
    .catch(e => setErr((e && e.body && e.body.error) || String(e)));   // « nothing plugged on USB 3 » doit se LIRE
    loadIo(); };
  // DÉCLARER UNE CARTE À LA MAIN (2026-09-09) : « jouer en répète avec la carte du batteur » — elle
  // n'a jamais été branchée ici, on la décrit (nom, entrées, sorties), le mode la déclare, on nomme ses entrées
  const [newCard, setNewCard] = useState(null);
  const declareCard = async () => {
    const r = await post('/api/cards/declare', newCard).catch(e => ({ error: String(e) }));
    if (r && r.error) { setErr(r.error); return; }
    setNewCard(null);
    // ⚠ pas de rechargement de page : il masquait un refus (mode actif et verrouillé -> 409) et la
    // carte déclarée restait « Any » sans un mot (vécu, 2026-09-09). Le registre se relit.
    await reloadCards();
    await api('/api/mode/update', { id: cur2.id, card: 'hw:' + r.card.id });
  };
  const { data: recD, reload: reloadRec } = useAsync(() => fetch('/api/recorder').then(r => r.json()).catch(() => null), []);
  const recGlobal = recD || { in1: true, in2: true, usb: true, mode: 'mix', mix: true };
  const recSummary = r => [[r.in1, 'IN 1'], [r.in2, 'IN 2'], [r.usb, 'USB']].filter(x => x[0]).map(x => x[1]).join('+')
    + ' · ' + ({ mix: 'Mix', tracks: 'Multi', tracks_di: r.mix !== false ? 'Mix + Multi + DI' : 'Multi + DI' })[r.mode || 'mix'];
  const setRec = async (k, v) => {                      // k au vocabulaire de la feuille (rec_mode) -> celui du fichier (mode)
    await post('/api/recorder', { [k === 'rec_mode' ? 'mode' : k]: v }).catch(() => null);
    reloadRec();
  };

  // ── LES NEUF TUILES : la valeur se lit sans ouvrir ; un tap ouvre le choix dans une fenêtre ─────────────────────
  const [pop, setPop] = useState(null);
  const set = (k, v) => api('/api/mode/update', { id: cur2.id, [k]: v });
  const footName = v => { const l = ((lists || {}).setlists || []).find(x => x.id === v);
    return v === INSTRUMENT ? 'Sounds of the instrument' : l ? l.name || l.id : v && !lists ? '…' : v ? v + ' (missing)' : 'Keep the current list'; };
  const nIn = cur2 ? inputChips.filter(c => inputOn(cur2, c.icon, c.key)).length : 0;
  const nTools = cur2 ? TOOL_SVCS.filter(k => svcVal(cur2, k)).length : 0;
  const nameOf = (opts, v) => (opts.find(o => o[0] === v) || [, v])[1];
  const takeTag = m => ({ show: 'Show', gig: 'Gig' })[m.take_kind || (m.id === 'gig' ? 'gig' : 'rehearsal')] || 'Rehearsal';
  const cardGone = m => m.card && patchSt.card && m.card !== patchSt.card;
  const tiles = m => [
    spaces.length ? ['space', 'Space', m.band ? spaceName(m.band) || 'Unknown space' : 'Any space', m.band && !spaceName(m.band)] : null,
    ['card', 'Sound card', m.card ? m.card.replace(/^hw:/, '') + (cardGone(m) ? ' (not connected)' : '') : 'Any card', cardGone(m)],
    ['inputs', 'Inputs', !inputChips.length ? 'None assigned' : !nIn ? 'None on' : nIn + ' of ' + inputChips.length + ' on', !nIn],
    ['tools', 'Tools', nTools ? nTools + ' of ' + TOOL_SVCS.length + ' on' : 'None on'],
    ['live-screen', 'Live screen', nameOf(LIVE_VIEWS, (m.ui || {}).live || 'pedalboard')],
    ['foot-list', 'Foot list', footName(m.foot_list)],
    ['click', 'Click', nameOf(CLICK_MODES, m.click_mode || 'manual')],
    ['rec', 'Recording', !svcVal(m, 'perfrec') ? 'Off' : m.rec_scope === 'set' ? 'On, whole set' : 'On'],
    ['arrangement', 'Arrangement', svcVal(m, 'arrangement') ? 'On' : 'Off'],
  ].filter(Boolean);
  // « un parmi N » : des lignes, un tap choisit et ferme ; la phrase dit ce que le choix change
  const choice = (opts, now, onPick) => html`<div class=${cls('md-opts', opts.length > 5 && 'two')}>${opts.map(([v, lb, why]) => html`
    <button class=${cls('ro-inert', v === now && 'on')} aria-pressed=${v === now} disabled=${busy}
      onClick=${() => { if (v !== now) onPick(v); setPop(null); }}><b>${esc(lb)}</b>${why ? html`<small>${why}</small>` : ''}</button>`)}</div>`;
  // « N interrupteurs indépendants » : on reste dans la fenêtre
  const switches = rows => html`<div class=${cls('md-sws', rows.length > 5 && 'two')}>${rows.map(([k, lb, on, tap, small]) => html`
    <button class="md-r ro-inert" role="switch" aria-checked=${on} disabled=${busy} onClick=${tap}>
      <span>${lb}${small ? html` <small>${small}</small>` : ''}</span><i class=${cls('md-sw', on && 'on')}></i></button>`)}</div>`;
  const popBody = m => ({
    space: () => html`<${ModePop} title=${'Space in ' + m.name} sub="Where the takes recorded in this mode go." onClose=${() => setPop(null)}>
      ${choice(spaceChoices.map(b => [b.id, b.label, b.id ? '' : 'keeps the space already chosen']), m.band || '', v => set('band', v))}<//>`,
    card: () => html`<${ModePop} title=${'Sound card in ' + m.name} sub="Plugging the chosen card brings this mode back." onClose=${() => setPop(null)}>
      ${choice(cardChoices.map(c => [c.id, c.label, c.id && c.id === patchSt.card ? 'connected' : '']), m.card || '', v => set('card', v))}
      <button class="edit-only" onClick=${() => { setPop(null); setNewCard({ id: '', name: '', inputs: 8, outputs: 8 }); }}>Declare another card</button><//>`,
    inputs: () => html`<${ModePop} title=${'Inputs in ' + m.name} sub=${inputChips.length ? 'The inputs this mode plays.' : 'No input has an instrument yet.'} onClose=${() => setPop(null)}>
      ${switches(inputChips.map(it => [it.key, esc(it.label), inputOn(m, it.icon, it.key), () => toggleInput(m, it), inArm === it.key ? 'tap again: nothing would play' : it.person ? esc(it.person) : '']))}
      ${ioCard ? html`<button class="edit-only" onClick=${() => { setPop(null); setIoOpen(true); }}>Name the inputs of ${esc(ioCard)}</button>` : ''}<//>`,
    tools: () => html`<${ModePop} title=${'Tools in ' + m.name} onClose=${() => setPop(null)}>
      ${switches(TOOL_SVCS.map(k => [k, SVC_LABELS[k], svcVal(m, k), () => toggleSvc(m, k)]))}<//>`,
    'live-screen': () => html`<${ModePop} title=${'Live screen in ' + m.name} onClose=${() => setPop(null)}>
      ${choice(LIVE_VIEWS, (m.ui || {}).live || 'pedalboard', v => set('live_view', v))}<//>`,
    'foot-list': () => html`<${FootListPicker} lists=${lists} value=${m.foot_list || ''} modeName=${m.name}
      onPick=${v => v !== (m.foot_list || '') && set('foot_list', v)} onClose=${() => setPop(null)} />`,
    click: () => html`<${ModePop} title=${'Click in ' + m.name} onClose=${() => setPop(null)}>
      ${choice(CLICK_MODES, m.click_mode || 'manual', v => set('click_mode', v))}<//>`,
    rec: () => html`<${ModePop} title=${'Recording in ' + m.name} onClose=${() => setPop(null)}>
      ${choice([[false, 'Off', 'the recorder cannot start here'], [true, 'On', 'takes are tagged ' + takeTag(m)]], !!svcVal(m, 'perfrec'), () => toggleSvc(m, 'perfrec'))}
      <button class="edit-only" onClick=${() => { setPop(null); setRecOpen(true); }}>Recorder settings <small>${recSummary(recGlobal)}, every mode</small></button><//>`,
    arrangement: () => html`<${ModePop} title=${'Arrangement in ' + m.name} onClose=${() => setPop(null)}>
      ${choice([[false, 'Off', 'the sections do not play by themselves'], [true, 'On', "the loaded song's arrangement plays"]], !!svcVal(m, 'arrangement'), () => toggleSvc(m, 'arrangement'))}<//>`,
  })[pop];
  const lockedHere = cur.ui && cur.ui.locked;

  return html`<div class="pg-body mode-body">
    ${view === 'compare' ? html`${err ? html`<p class="mode-err">${err}</p>` : ''}<${ModeCompare} modes=${modes} curId=${curId} spaceName=${spaceName} lists=${lists}
        patchCard=${patchSt.card} onOpen=${id => { setSel(id); go('system/mode'); }} />` : html`<div class="mode-split">
    ${/* la liste SÉLECTIONNE, elle n'active pas (règle du 2026-07-29) : lire Gig ne doit pas verrouiller l'écran */''}
    <nav class=${cls('mode-side', modes.length > 6 && 'many')} data-doc="mode.list">
      ${modes.map(m => html`<button class=${cls('ms-item', cur2 && m.id === cur2.id && 'ms-sel')} aria-current=${!!cur2 && m.id === cur2.id}
        data-doc=${'mode.item:' + m.id} title=${m.desc || m.name} onClick=${() => { setSel(m.id); setErr(null); }}>
        <span class="ms-ico"><${ModeIcon} mode=${m} /></span>
        <span class="ms-txt"><b>${esc(m.name)}</b><small>${esc(m.tagline || m.desc || '')}</small></span>
        ${m.id === curId ? html`<em class="ms-on">Active</em>` : ''}</button>`)}
      <button class="ms-view" data-doc="mode.compare" onClick=${() => go('system/mode/compare')}>Compare the modes</button>
    </nav>
    ${cur2 ? html`<section class="md" data-doc="mode.detail">
      <header class="md-hd">
        <div><h1>${esc(cur2.name)}${cur2._custom ? html` <em class="mode-flag">custom</em>` : cur2._modified ? html` <em class="mode-flag">edited</em>` : ''}
            ${cur2.perf_boost && (!desktop || platform === 'win32') ? html` <em class="mode-flag" title="this mode turns the CPU boost on (Dashboard)">CPU boost</em>` : ''}</h1>
          ${err ? html`<p class="bad" role="alert">${esc(err)}</p>`
            : lockedHere ? html`<p class="bad">${esc(cur.name)} is locked. Hold the golem logo 2 seconds to leave it.</p>` : html`<p>${esc(cur2.desc || '')}</p>`}</div>
        ${cur2._modified ? html`<button class="edit-only" disabled=${busy} title="back to the shipped definition" onClick=${() => reset(cur2)}>Reset</button>` : ''}
        ${cur2._custom ? html`<button class="edit-only" disabled=${busy || cur2.id === curId} title=${cur2.id === curId ? 'switch mode first' : 'delete this custom mode'}
          onClick=${() => { reset(cur2); setSel(null); }}>Delete</button>` : ''}
        ${cur2.id === curId ? html`<span class="md-is" data-doc="mode.state">Active</span>`
          : html`<button class="primary edit-only" data-doc="mode.state" disabled=${busy} title=${cur2.ui && cur2.ui.locked ? 'locks the screen on Live: hold the golem logo 2 seconds to leave' : ''}
              onClick=${() => pick(cur2.id)}>Switch to ${esc(cur2.name)}</button>`}
      </header>
      <div class="md-bx">
        <div class="md-q" data-doc="mode.group.sound">Who sets the sound?</div>
        <div class="md-two">${SOUND_FROM.map(([v, lb, why]) => html`<button class=${cls('ro-inert', (cur2.sound || 'player') === v && 'on')} aria-pressed=${(cur2.sound || 'player') === v}
          disabled=${busy} onClick=${() => (cur2.sound || 'player') !== v && set('sound', v)}><b>${lb}</b><small>${why}</small></button>`)}</div>
        <div class="md-q" data-doc="mode.group.rules">What can a player do here?</div>
        <div class="md-rl">${modeRules(cur2).map(([lb, yes, k, why]) => { const t = html`<span>${lb}${why ? html` <small>· ${why}</small>` : ''}</span>`;
          return k ? html`<button class="md-r ro-inert" role="switch" aria-checked=${yes} disabled=${busy} onClick=${() => set(k, !yes)}>${t}<i class=${cls('md-sw', yes && 'on')}></i></button>`
            : html`<div class="md-r">${t}<b class=${yes ? 'y' : 'n'}>${yes ? 'Yes' : 'No'}</b></div>`; })}</div>
      </div>
      <div class="md-gr" data-doc="mode.group.settings">${tiles(cur2).map(([k, lb, v, warn]) => html`<button data-doc=${'mode.row.' + k} class=${cls(warn && 'warn')} onClick=${() => setPop(k)}>
        <small>${lb}</small><b>${esc(v)}</b></button>`)}</div>
      ${pop && popBody(cur2) ? popBody(cur2)() : ''}
      ${newCard ? html`<div class="detail" onClick=${e => e.target.classList.contains('detail') && setNewCard(null)}>
        <div class="detail-card sm">
          <button class="close" onClick=${() => setNewCard(null)}>×</button>
          <h2>Declare a card</h2>
          <p class="sub muted">A card you don't have here yet. Describe it, this mode will declare it, then name its inputs. When it is plugged for real, the rack measures it and keeps your names.</p>
          <div class="set-row"><label>Id</label><input class="name-in" style="flex:1" placeholder="X88" value=${newCard.id} autofocus onInput=${e => setNewCard({ ...newCard, id: e.target.value })} /></div>
          <div class="set-row"><label>Name</label><input class="name-in" style="flex:1" placeholder="Behringer UMC1820" value=${newCard.name} onInput=${e => setNewCard({ ...newCard, name: e.target.value })} /></div>
          <div class="set-row"><label>Inputs</label><input type="number" min="1" max="64" style="width:84px" value=${newCard.inputs} onInput=${e => setNewCard({ ...newCard, inputs: +e.target.value })} /></div>
          <div class="set-row"><label>Outputs</label><input type="number" min="0" max="64" style="width:84px" value=${newCard.outputs} onInput=${e => setNewCard({ ...newCard, outputs: +e.target.value })} /></div>
          <div class="mode-add-acts"><button class="chip" onClick=${() => setNewCard(null)}>Cancel</button>
            <button class="primary" disabled=${!newCard.id.trim()} onClick=${declareCard}>Declare & use in « ${esc(cur2.name)} »</button></div>
        </div></div>` : ''}
      ${ioOpen ? html`<div class="detail" onClick=${e => e.target.classList.contains('detail') && setIoOpen(false)}>
        <div class="detail-card io-sheet">
          <button class="close" onClick=${() => setIoOpen(false)}>×</button>
          <h2>Inputs of « ${esc(ioCard)} »</h2>
          <p class="sub muted">What is plugged where, and how it is called. A preset lane binds to an input by its name — « Voice 1 » stays « Voice 1 » from one card to the next.${patchSt.card && patchSt.card.replace(/^hw:/, '') === ioCard ? '' : ' This card is not connected: you are preparing its patch.'}</p>
          ${!ioMap ? html`<p class="muted">loading…</p>` : html`<div class="io-rows">
            <div class="io-row io-hd io-nth"><span>Input</span><span>Instrument</span><span>#</span><span>= name</span><span>Who</span></div>
            ${/* « Guitar » + « 1 » = « Guitar 1 » (2026-09-09) : un numéro par instrument, unique sur la carte —
                  simple, générique, et une clé que toute carte satisfait */''}
            ${(ioMap.inputs || []).map(e => { const taken = n => (ioMap.inputs || []).some(x => x !== e && x.role === e.role && x.nth === n);
              return html`<div class="io-row io-nth">
              <b>IN ${e.ch}</b>
              <select onChange=${ev => ioSet({ ch: e.ch, role: ev.target.value })}>
                ${(ioMap.instruments || []).map(i => html`<option value=${i.id} selected=${i.id === e.role}>${i.name}</option>`)}
              </select>
              ${e.role && e.role !== 'none' ? html`<select onChange=${ev => ioSet({ ch: e.ch, nth: +ev.target.value })}>
                ${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => html`<option value=${n} selected=${n === e.nth} disabled=${taken(n)}>${n}${taken(n) ? ' · taken' : ''}</option>`)}
              </select>` : html`<span class="muted">—</span>`}
              <span class=${cls(!e.name && 'muted')}>${e.name ? esc(e.name) : '—'}</span>
              ${/* QUI (2026-09-09 : « Guitar 2 fait aussi Piano 1 et c'est le mainteneur ») : la personne est une propriété de
                    l'ENTRÉE, depuis le roster golem.fm — une personne peut tenir plusieurs entrées */''}
              ${((roster || {}).people || []).length ? html`<select onChange=${ev => ioSet({ ch: e.ch, person: ev.target.value || null })}>
                <option value="" selected=${!e.person}>—</option>
                ${roster.people.map(pe => html`<option value=${pe.id} selected=${pe.id === e.person}>${esc(pe.name)}</option>`)}
              </select>` : html`<span class="muted" title="link this golem to golem.fm to get the band roster">—</span>`}
            </div>`; })}
            ${/* PORTS USB = le RACK, pas la carte (2026-09-09) : le contrôleur est sur le serveur GoleM en
                  Home comme en Show. Quatre ports, toujours listés ; le numéro est partagé avec l'audio. */''}
            ${(ioMap.usb || []).map(u => { const all = [...(ioMap.inputs || []), ...(ioMap.usb || [])];
              const taken = n => all.some(x => x !== u && x.role === u.role && x.nth === n);
              return html`<div class=${cls('io-row io-nth io-usb-row', !u.bound && 'none')}>
              <b>USB ${u.port}</b>
              <select onChange=${ev => ioSet({ ch: u.ch, role: ev.target.value })} title=${u.device ? 'plugged: ' + u.device : 'assigning binds the controller detected on this port'}>
                ${[['none', u.bound ? 'Unassigned' : '— nothing bound'], ['keys-pads', 'Keys + Pads'], ['keys', 'Keys'], ['pads', 'Pads']].map(([id, nm]) => html`<option value=${id} selected=${id === u.role}>${nm}</option>`)}
              </select>
              ${u.bound && u.role !== 'none' ? html`<select onChange=${ev => ioSet({ ch: u.ch, nth: +ev.target.value })}>
                ${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => html`<option value=${n} selected=${n === u.nth} disabled=${taken(n)}>${n}${taken(n) ? ' · taken' : ''}</option>`)}
              </select>` : html`<span class="muted">—</span>`}
              <span class=${cls(!u.name && 'muted')}>${u.name ? esc(u.name) : '—'}${u.device ? html` <small class="muted">· ${esc(u.device)}</small>` : ''}</span>
              ${u.bound && ((roster || {}).people || []).length ? html`<select onChange=${ev => ioSet({ ch: u.ch, person: ev.target.value || null })}>
                <option value="" selected=${!u.person}>—</option>
                ${roster.people.map(pe => html`<option value=${pe.id} selected=${pe.id === u.person}>${esc(pe.name)}</option>`)}
              </select>` : html`<span class="muted">—</span>`}
            </div>`; })}
          </div>`}
          <div class="sbs-ft"><span class="muted io-hint">One person can hold several inputs. Which inputs a mode plays: its Inputs setting.</span><span class="grow"></span><button class="primary" onClick=${() => setIoOpen(false)}>Done</button></div>
        </div></div>` : ''}
      ${recOpen ? html`<div class="detail" onClick=${e => e.target.classList.contains('detail') && setRecOpen(false)}>
        <div class="detail-card rec-mode-card">
          <button class="close" onClick=${() => setRecOpen(false)}>×</button>
          <h2>● Recorder settings</h2>
          <p class="sub">One setting for the whole rack — every mode that records, every preset. The Rec block in the Designer edits the same thing.</p>
          <${RecPanel} svc=${{ recSrc: { ...recGlobal, rec_mode: recGlobal.mode }, onRecSrc: setRec, recInputs: (patchSt.inputs || []).filter(e => e.role && e.role !== 'none') }} />
          <div class="sbs-ft"><span class="grow"></span><button class="primary" onClick=${() => setRecOpen(false)}>Done</button></div>
        </div></div>` : ''}
    </section>` : ''}
    </div>`}
  </div>`;
}


// ── TOUS LES MODES CÔTE À CÔTE (proposition E, 2026-10-20) ───────────────────────────────────────────────────────
// Une ligne par réglage, une colonne par mode : ce qui distingue Gig de Rehearsal se voit d'un coup. Chaque case est
// LUE dans le mode (jamais écrite à la main) ; un tap ouvre ce mode dans la fiche. Les entrées se comptent sur la
// carte que le mode attend (sa configuration d'entrées, /api/inputmap?card=) : jouées / déclarées.
function ModeCompare({ modes, curId, spaceName, lists, patchCard, onOpen }) {
  const cardOf = m => (m.card || patchCard || '').replace(/^hw:/, '');
  const [maps, setMaps] = useState({});
  useEffect(() => {
    [...new Set(modes.map(cardOf).filter(Boolean))].forEach(c => fetch('/api/inputmap?card=' + encodeURIComponent(c))
      .then(r => r.json()).then(d => setMaps(x => ({ ...x, [c]: d }))).catch(() => {}));
  }, [modes.map(m => m.id + m.card).join()]);
  const on = (m, k) => (m.services || {})[k] !== false;
  const inputs = m => {
    const d = maps[cardOf(m)];
    if (!d) return '…';
    const all = [...(d.inputs || []), ...((d.usb || []).filter(u => u.bound))].filter(e => e.role && e.role !== 'none' && e.nth != null);
    const played = all.filter(e => inputOn(m, e.role, e.role + '#' + e.nth));
    if (!all.length) return '—';
    return played.length === 1 && all.length > 1 ? played[0].name + ' only' : played.length + ' of ' + all.length;
  };
  const tools = m => { const n = TOOL_SVCS.filter(k => on(m, k)); return n.length === 1 ? '1 of 6 (' + SVC_LABELS[n[0]] + ')' : n.length + ' of 6'; };
  const foot = m => { if (m.foot_list === '@instrument') return "instrument's bank";   // docs/modes.md §2
    const x = ((lists || {}).setlists || []).find(l => l.id === m.foot_list); return x ? x.name || x.id : m.foot_list ? m.foot_list : 'keep'; };
  const label = (opts, v) => (opts.find(o => o[0] === v) || [, v])[1];
  const yes = i => m => modeRules(m)[i][1] ? 'Yes' : 'No';
  const ROWS = [
    ['Who sets the sound', m => nameOfSound(m)],
    ['Own patch and scene', yes(0)], ['Own stomps', yes(1)], ['Play without a preset', yes(2)], ['Change the structure', yes(3)],
    ['Space', m => spaceName(m.band) || '—'],
    ['Sound card', m => m.card ? m.card.replace(/^hw:/, '') : 'Any'],
    ['Inputs', inputs],
    ['Tools', tools],
    ['Live screen', m => label(LIVE_VIEWS, (m.ui || {}).live || 'pedalboard')],
    ['Foot list', foot],
    ['Click', m => label(CLICK_MODES, m.click_mode || 'manual')],
    ['Recording', m => on(m, 'perfrec') ? 'On' : 'Off'],
    ['Arrangement', m => on(m, 'arrangement') ? 'On' : 'Off'],
  ];
  const tone = v => (v === 'Off' || v === 'No' || v === '—' || v === 'keep' || v === 'Any') ? 'mc-no' : v === 'On' || v === 'Yes' ? 'mc-on' : '';
  return html`<section class="mode-cmp" data-doc="mode.table">
    <table class="mode-mx"><thead><tr><th></th>${modes.map(m => html`<th class=${cls(m.id === curId && 'mx-live')} onClick=${() => onOpen(m.id)}>
      <span class="mx-ico"><${ModeIcon} mode=${m} /></span>${esc(m.name)}${m.id === curId ? html` <em class="ms-on">Active</em>` : ''}</th>`)}</tr></thead>
    <tbody>${ROWS.map(([k, f]) => html`<tr><td class="mx-k">${k}</td>${modes.map(m => { const v = f(m);
      return html`<td class=${cls(tone(v), m.id === curId && 'mx-live')} onClick=${() => onOpen(m.id)}>${v}</td>`; })}</tr>`)}</tbody></table>
    <div class="mode-cmp-f"><button class="ms-view" onClick=${() => go('system/mode')}>Back to one mode</button>
      <span class="muted">Tap a column to open that mode.</span></div>
  </section>`;
}


// ── sous-onglet Dashboard ─────────────────────────────────────────────────────
// OÙ PASSENT LES MILLISECONDES (2026-11-29) : l'aller-retour mesuré au câble, coupé en ce que golem règle (les buffers)
// et ce que la carte ajoute (convertisseurs, USB, pilote) — monitors.split_of. Rien quand le total n'est pas une
// mesure : une estimation ne se décompose pas. La chaîne (plugins à anticipation) n'y est pas encore : le câble ne la
// voit pas, et le moteur ne la publie pas.
export function LatencySplit({ split }) {
  if (!split || split.buffers_ms == null || split.card_ms == null) return '';
  const b = split.buffers_ms, c = split.card_ms;
  return html`<span class="dash-split" title=${'round-trip ' + (Math.round((b + c) * 10) / 10) + ' ms = golem buffers ' + b + ' ms (the buffer you choose here) + sound card ' + c + ' ms (converters, USB, driver: fixed for this card and setting, measured with a cable)'}>
    <span class="ds-bar"><i class="ds-buf" style=${'flex:' + b} /><i class="ds-card" style=${'flex:' + c} /></span>
    <span class="ds-leg"><i class="ds-buf" />golem <b>${b} ms</b></span>
    <span class="ds-leg"><i class="ds-card" />sound card <b>${c} ms</b></span>
  </span>`;
}

const fmtUp = s => s == null ? '—' : s >= 86400 ? Math.floor(s / 86400) + 'd ' + Math.floor(s % 86400 / 3600) + 'h'
  : s >= 3600 ? Math.floor(s / 3600) + 'h ' + Math.floor(s % 3600 / 60) + 'm' : Math.floor(s / 60) + 'm';

// ── CET ORDINATEUR (docs/installer.md §4, FIXÉ 2026-10-16) : la boîte dédiée est un RÉGLAGE, plus un choix
// d'installation. « Start golem with this computer » (golem server au démarrage, sans fenêtre) et, sous Linux seul,
// « Lock down this machine » (harden.sh : un geste séparé, qui touche toute la machine et demande le mot de passe de
// l'utilisateur — jamais gardé). Admin seulement (le bridge refuse les autres : bridge/auth.py ADMIN_PATHS).
function MachineRow({ platform, acts }) {
  const { data: au0, reload: reloadAu } = useAsync(() => fetch('/api/system/autostart').then(r => r.ok ? r.json() : null).catch(() => null), []);
  const [auNow, setAuNow] = useState(null);             // la réponse du geste fait foi (elle porte le nouvel état)
  const au = auNow || au0;
  const { data: hd, reload: reloadHd } = useAsync(() => fetch('/api/system/harden').then(r => r.ok ? r.json() : null).catch(() => null), []);
  // une lecture ratée (bridge en train de redémarrer, ou encore à l'ancienne version) se RETENTE : la ligne restait
  // sur « … » pour toujours (2026-10-16)
  useEffect(() => {
    if (au && hd) return;
    const t = setInterval(() => { if (!au) reloadAu(); if (!hd) reloadHd(); }, 5000);
    return () => clearInterval(t);
  }, [au, hd]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [lock, setLock] = useState(false);              // le panneau « Lock down this machine »
  const linux = platform === 'linux' || (hd && hd.available);
  const on = !!(au && au.on);
  const toggle = async () => {
    if (busy || !au) return;
    setBusy(true); setErr('');
    const r = await post('/api/system/autostart', { on: !on }).catch(e => e.body || { ok: false, why: String(e) });
    setBusy(false);
    if (!r.ok) setErr(r.why || r.error || 'failed');
    if (r && typeof r.on === 'boolean') setAuNow({ ...au, ...r });
  };
  // la phrase dit ce que fait l'interrupteur ICI ; sous Windows/macOS, l'ouverture de session automatique (hint du bridge)
  const explain = !au ? '…' : au.hint;
  return html`<div class="dash-pc">
      <button class=${cls('switch ro-inert', on && 'on', busy && 'busy')} disabled=${!au || busy} onClick=${toggle}
        aria-pressed=${on} aria-label="Start golem with this computer">
        <span class="switch-knob"></span><span class="switch-lbl">${busy ? '…' : on ? 'ON' : 'OFF'}</span></button>
      <div class="dash-pc-txt"><b>Start golem with this computer</b>
        <span class=${cls('muted', err && 'bad')}>${err ? '✗ ' + err : explain}</span></div>
      ${linux ? html`<button class=${cls('dash-pc-lock edit-only', hd && hd.applied && 'done')} disabled=${!hd || (hd && hd.phase === 'running')}
          onClick=${() => setLock(true)}>
        ${!hd ? '…' : hd.phase === 'running' ? '⏳ locking down…' : hd.applied ? '✓ Locked down' : '🔒 Lock down'}</button>` : ''}
      ${acts || ''}
      ${lock ? html`<${LockSheet} hd=${hd} close=${() => { setLock(false); reloadHd(); }} reload=${reloadHd} />` : ''}
    </div>`;
}

function LockSheet({ hd, close, reload }) {
  const [pw, setPw] = useState('');
  const [msg, setMsg] = useState('');
  const [st, setSt] = useState(hd);
  const running = st && st.phase === 'running';
  useEffect(() => {
    if (!running) return;
    const t = setInterval(async () => {
      const d = await fetch('/api/system/harden').then(r => r.json()).catch(() => null);
      if (d) { setSt(d); if (d.phase !== 'running') { reload(); setMsg(d.phase === 'done' ? '✓ this machine is locked down' : '✗ ' + (d.error || 'failed')); } }
    }, 2000);
    return () => clearInterval(t);
  }, [running]);
  const go = async () => {
    if (!pw) return;
    setMsg('checking the password…');
    const r = await post('/api/system/harden', { password: pw }).catch(e => e.body || { ok: false, why: String(e) });
    setPw('');                                        // jamais gardé dans la page non plus
    if (!r.ok) { setMsg('✗ ' + (r.why || r.error || 'failed')); return; }
    setSt(r); setMsg(r.phase === 'done' ? '✓ this machine is locked down' : 'locking down — this takes a minute…');
  };
  const last = st && st.log && st.log.length ? st.log[st.log.length - 1] : '';
  return html`<div class="detail cfm-scrim" onClick=${e => e.target.classList.contains('cfm-scrim') && !running && close()}>
    <div class="detail-card cfm-card dash-lock" role="dialog" aria-modal="true">
      <h3>Lock down this machine</h3>
      <p class="muted">For a computer that is only golem — the rack in the rehearsal room. It changes the whole machine:</p>
      <ul class="dash-lock-list muted">
        <li><b>Firewall</b>: everything closed except golem, mDNS and SSH</li>
        <li><b>Automatic updates frozen</b>: you update by hand, never the day before a gig</li>
        <li><b>USB autosuspend off</b>: the audio interface and the pedalboard stay awake</li>
        <li><b>CPU at full speed</b> from boot; <b>golem.local</b> on the network; SSH by key only if a key is set up</li>
      </ul>
      <p class="muted">It cannot be undone from here: the golem uninstaller puts the machine back as it was.</p>
      ${st && st.applied && !running ? html`<p class="ok">✓ This machine is already locked down.</p>` : html`
        <div class="dash-lock-pw"><label for="lock-pw">Your password</label>
          <input id="lock-pw" type="password" autocomplete="current-password" value=${pw} disabled=${running}
            onInput=${e => setPw(e.target.value)} onKeyDown=${e => e.key === 'Enter' && go()} />
          <span class="muted">used once, never kept</span></div>`}
      ${msg || running ? html`<p class=${cls('muted', msg.startsWith('✗') && 'bad', msg.startsWith('✓') && 'ok')}>${msg}${running && last ? ' · ' + last : ''}</p>` : ''}
      <div class="cfm-nav"><button class="chip" disabled=${running} onClick=${close}>${st && st.applied && !running ? 'Close' : 'Cancel'}</button>
        ${st && st.applied && !running ? '' : html`<button class="primary cfm-danger" disabled=${!pw || running} onClick=${go}>Lock down</button>`}</div>
    </div>
  </div>`;
}

function DashboardPanel({ rig, admin, acts, power }) {
  const { data, reload } = useAsync(() => fetch('/api/system').then(r => r.json()), []);
  // santé machine (3e rangée : Golem CPU / RAM / process Reaper) — poll léger toutes les 5 s
  const [hp, setHp] = useState(null);
  // le disque et le verdict de Health : les faits du bridge (cache 5 s) — le Dashboard ne refait pas Health, il y mène
  const [hf, setHf] = useState(null);
  useEffect(() => {
    let alive = true;
    const load = () => {
      fetch('/api/system/health').then(r => r.json()).then(d => alive && setHp(d)).catch(() => {});
      fetch('/api/health/facts').then(r => r.json()).then(d => alive && setHf(d)).catch(() => {});
    };
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  const [perf, setPerf] = useState('');                   // '' | '…' (en cours) | message d'erreur
  const [busy, setBusy] = useState({});                   // {bridge|reaper|osc: true} pendant une action
  const s = (rig && rig.state) || {};
  const wsUp = !!(rig && rig.wsUp);                        // bridge = WebSocket vivant (temps réel)
  const running = !!s.reaper_running, osc = !!s.reaper_connected;
  const gov = data && data.cpu_governor;
  const pf = data && data.perf;                          // le mode performance : {auto, on_battery, available…}
  const lat = s.latency_ms ?? (data && data.audio_latency_ms), xr = s.xruns_recent || 0;
  const desktopAudio = data && (data.platform === 'win32' || data.platform === 'darwin');
  const audioReady = !!data && (!desktopAudio || Object.prototype.hasOwnProperty.call(data, 'audio_latency_ms'));
  const audioRate = (data && data.audio_srate) || 48000;
  const latencySource = (s.audio_metrics && s.audio_metrics.source) || (data && data.audio_latency_source);

  // boost off = état NORMAL (LED grise, pas d'alerte orange) — le détail suffit à inciter avant de jouer
  const govState = gov === 'performance' ? 'ok' : 'idle';

  // les états live (wsUp/running/osc) redeviennent verts d'eux-mêmes -> on relâche le busy
  useEffect(() => { if (wsUp) setBusy(b => b.bridge ? { ...b, bridge: false } : b); }, [wsUp]);
  useEffect(() => { if (running) setBusy(b => b.reaper ? { ...b, reaper: false } : b); }, [running]);
  useEffect(() => { if (osc) setBusy(b => b.osc ? { ...b, osc: false } : b); }, [osc]);

  const act = (key, path) => async () => {
    setBusy(b => ({ ...b, [key]: true }));
    await post(path).catch(e => setPerf((e.body && e.body.error) || String(e)));
    setTimeout(() => setBusy(b => ({ ...b, [key]: false })), key === 'osc' || key === 'xruns' ? 1500 : 30000);  // filet
  };
  // ── EN DEUX TEMPS, comme « ⏻ Stop golem » : redémarrer REAPER ou le bridge coupe le son — un doigt qui glisse sur la
  // tuile ne doit pas le faire. Le premier appui arme (« restart — sure? », 3 s), le second agit. Trouvé par la tournée
  // des commandes (tools/check-ui.py --press, 2026-10-20) : restart postait sans question.
  const [arm, setArm] = useState(null);
  useEffect(() => { if (!arm) return; const t = setTimeout(() => setArm(null), 3000); return () => clearTimeout(t); }, [arm]);
  const armed = (key, path, label) => ({
    label: arm === key ? label.replace(/^[^\w]*/, '') + ' — sure?' : label, busy: busy[key],
    onClick: arm === key ? () => { setArm(null); act(key, path)(); } : () => setArm(key) });
  const setGov = async on => {
    setPerf('…');
    const r = await post('/api/perf-mode', { on }).catch(e => ({ ok: false, output: String(e) }));
    setPerf(r.ok ? '' : (r.hint || r.output || 'failed'));
    reload();
  };

  // ── buffer audio Reaper : applique + redémarre le moteur ; le retour vient du live (latency_ms/xruns)
  const [applying, setApplying] = useState(null);          // taille en cours d'application | null
  const bsize = data && data.audio_bsize;
  const eng = (data && data.engine) || {};
  const engName = eng.id && eng.id !== 'reaper' ? (eng.name || eng.id) : 'Reaper';
  const dspLoad = data && data.audio_dsp_load != null ? Math.round(data.audio_dsp_load) : null;
  const sizes = (data && data.audio_bsizes) || [64, 96, 128, 192, 256, 384, 512];
  // Windows : les tailles que le PILOTE ASIO accepte (bridge/asio_probe.py) ; null = on n'en sait rien, tout reste ouvert
  const okSizes = data && data.audio_bsizes_ok;
  const setBuf = async size => {
    if (!audioReady) { setPerf('Restart the golem desktop launcher to load audio controls'); return; }
    if (size === bsize || applying) return;
    setApplying(size);
    const r = await post('/api/audio-buffer', { size }).catch(e => ({ ok: false, error: (e.body && e.body.error) || String(e) }));
    if (!r.ok) { setApplying(null); setPerf(r.error || 'failed'); }
    // le Golem Engine change son buffer À CHAUD (aucune relance, docs/ardour-plan.md §7c) : rien à attendre
    else if (r.restarting === false) { setTimeout(() => { setApplying(null); reload(); }, 600); }
  };
  // ×2 / ×3 (ALSA, Golem Engine) : en deux temps, le moteur redémarre ; l'écran de chargement prend le relais
  const periods = data && data.audio_periods;
  const setPer = async n => {
    if (n === periods || applying) return;
    if (arm !== 'per' + n) { setArm('per' + n); return; }
    setArm(null); setPerf('');
    const r = await post('/api/audio-periods', { periods: n }).catch(e => ({ error: (e.body && e.body.error) || String(e) }));
    if (r.error) setPerf(r.error); else setTimeout(reload, 15000);
  };
  // fin de relance = la latence MESURÉE (hw_params ALSA) correspond à la théorique du nouveau buffer.
  useEffect(() => {
    if (!applying || desktopAudio) return;
    // la période que la carte a VRAIMENT ouverte (hw_params) ; la latence ne vaut plus 2 × buffer (2026-11-28)
    if (running && s.latency_period === applying) { setApplying(null); reload(); }
    const t = setTimeout(() => { setApplying(null); reload(); }, 45000);   // filet : ne jamais rester bloqué
    return () => clearTimeout(t);
  }, [applying, running, s.latency_period, desktopAudio]);
  useEffect(() => {
    if (!applying || !desktopAudio) return;
    const t = setInterval(async () => {
      try {
        const status = await fetch('/api/desktop/audio/status').then(r => r.json());
        if (status.phase === 'error') {
          setPerf(status.error || 'Audio configuration failed'); setApplying(null);
        } else if (status.phase === 'done') {
          const current = await fetch('/api/system').then(r => r.json());
          if (current.audio_bsize !== applying) setPerf(`${engName === 'Reaper' ? 'REAPER' : engName} opened ${current.audio_bsize || 'an unknown buffer'} instead of ${applying} samples`);
          setApplying(null); reload();
        }
      } catch (e) { setPerf(String(e)); setApplying(null); }
    }, 2000);
    return () => clearInterval(t);
  }, [applying, desktopAudio]);

  return html`
      <div class=${cls('pg-body dash2', (admin || power) && 'dash2-pc')}>
        ${/* LE DASHBOARD ALLÉGÉ (mockups/settings-nav.html, écran 2) : les MESURES de la machine en haut, ses COMMANDES
              ensuite. Les tuiles d'état que Health montre déjà (lien REAPER, pédalier, latence, dropouts) sont parties : leurs
              gestes sont les réparations de Health (resync, MIDI, buffer), le pédalier se ré-sonde dans Gear ▸ Pedalboard. */''}
        ${(() => { const disk = ((hf && hf.facts) || []).find(f => f.id === 'disk'); const v = (hf && hf.verdict) || {};
          return html`<div class="status-grid dash-meas">
          ${Tile('CPU', hp ? hp.cpu_pct + ' %' + (hp.temp_c ? ' · ' + Math.round(hp.temp_c) + ' °C' : '') : '…',
                 // 95 °C : là où un Ryzen ou un Core se bride de lui-même, et où le son décroche
                 !hp ? 'idle' : hp.cpu_pct >= 80 || hp.temp_c >= 95 ? 'bad' : hp.cpu_pct >= 55 || hp.temp_c >= 85 ? 'warn' : 'ok')}
          ${Tile('RAM', hp && hp.ram ? hp.ram.used_pct + ' % of ' + (hp.ram.total_mb / 1024).toFixed(0) + ' GB' : '…',
                 !hp || !hp.ram ? 'idle' : hp.ram.used_pct >= 90 ? 'bad' : hp.ram.used_pct >= 75 ? 'warn' : 'ok')}
          ${Tile('Disk', disk ? disk.text : '…', disk ? (disk.level === 'wait' ? 'idle' : disk.level) : 'idle')}
          ${Tile('Health', v.title ? v.title.replace(/\.$/, '') : '…', !v.level || v.level === 'wait' ? 'idle' : v.level,
                 { label: 'Health →', nav: true, onClick: () => go('system/sys/health') })}
          </div>`; })()}
        <div class="status-grid">
          ${/* UNE tuile Reaper (2026-09-08) : « Reaper process » (pid/RAM/uptime, sonde santé)
                et « Audio engine » (running + relance) disaient la même chose en deux cartes. */''}
          ${/* le moteur ACTIF (docs/ardour-plan.md §7c, A2.2) : REAPER garde son titre ; un autre moteur dit son nom et sa
                charge DSP (REAPER ne la publie pas) */''}
          ${Tile(engName,
                 running
                   ? (hp && hp.reaper && hp.reaper.running
                        ? `running · pid ${hp.reaper.pid} · ${hp.reaper.rss_mb / 1000 >= 1 ? (hp.reaper.rss_mb / 1000).toFixed(1) + ' GB' : hp.reaper.rss_mb + ' MB'}${hp.reaper.uptime_s != null ? ' · up ' + fmtUp(hp.reaper.uptime_s) : ''}${dspLoad != null ? ` · DSP ${dspLoad} %` : ''}`
                        : 'running')
                   : 'not running',
                 running ? 'ok' : 'bad',
                 running ? armed('reaper', '/api/system/reaper-restart', '↻ restart')
                   : { label: '▶ start', onClick: act('reaper', '/api/system/reaper-restart'), busy: busy.reaper })}
          ${Tile('golem service', wsUp ? 'bridge · connected live to this screen' : 'bridge · offline', wsUp ? 'ok' : 'bad',
                 desktopAudio ? null : armed('bridge', '/api/system/bridge-restart', '↻ restart'))}
          ${/* Windows aussi (2026-10-03) : le boost y est le plan d'alimentation « Performance » (bridge/desktop_power.py) */''}
          ${/* le mode performance SUIT golem (2026-11-17) : « Auto » dans la tuile — allumé tant que golem tourne, sauf sur
               batterie ; coupé, le boost redevient manuel. Plus de ligne à part : elle faisait défiler la page (2026-11-18) */''}
          ${!desktopAudio || data.platform === 'win32' ? Tile('CPU boost',
                 gov ? (gov === 'performance' ? (desktopAudio ? 'on · Performance power plan' : (pf && pf.auto ? 'on · automatic' : 'on · live ready'))
                       : (pf && pf.auto && pf.on_battery ? 'off · on battery' : 'off · turn on before playing')) : '…', govState,
                 gov ? { label: gov === 'performance' ? '↓ turn off' : '⚡ boost',
                         onClick: () => setGov(gov !== 'performance'), busy: perf === '…' } : null,
                 pf && pf.available ? { label: 'Auto', on: pf.auto, aria: 'Automatic: ' + (pf.auto ? 'on' : 'off'),
                         title: pf.auto ? 'golem keeps the boost on while it runs (never on battery) and gives it back when it stops — tap to make it manual'
                                        : 'manual — tap to let golem keep the boost on while it runs',
                         onClick: async () => { await post('/api/system/perf-auto', { on: !pf.auto }).catch(() => {}); reload(); } } : null) : ''}
        </div>
        ${perf && perf !== '…' ? html`<div class="dash-gov"><span class="perf-err" title=${perf}>✗ ${perf.includes('sudo') ? 'sudo not set up — run ./provision/setup-perf-sudo.sh once' : perf}</span></div>` : ''}

        <div class="dash-buf">
          <div class="dash-buf-head">
            <b>Audio buffer</b>
            <span class="muted" title=${desktopAudio ? null : LATENCY_WHY[s.latency_source] || null}>${lat != null ? html`Latency <b class="dash-lat">${desktopAudio ? lat + ' ms' : latencyLabel({ ...s, latency_ms: lat })}</b> ` : '— '}${desktopAudio ? 'of the device' : 'in to out'} · ${desktopAudio ? (latencySource === 'measured' ? 'measured with a cable' : latencySource === 'reaper' ? 'REAPER reports' : latencySource === 'driver' ? 'the driver reports' : 'nominal estimate') : s.latency_source === 'measured' ? 'measured with a cable' : s.latency_source === 'estimated' ? 'estimated' : 'buffers only'}${desktopAudio ? '' : ` · ${xr} dropout${xr === 1 ? '' : 's'}`}</span>
            ${periods ? html`<span class="dash-per" role="group" aria-label="Buffers in a row">${[[2, 'faster'], [3, 'safer']].map(([n, w]) => html`<button
              class=${cls('ro-inert', periods === n && 'on', arm === 'per' + n && 'arm')} aria-pressed=${periods === n} disabled=${!!applying} onClick=${() => setPer(n)}
              title=${n === 2 ? 'two buffers in a row: one cycle less latency. Some sound cards crackle or stop' : 'three buffers in a row: works with every sound card'}>${arm === 'per' + n ? 'Restart the sound?' : html`×${n} <small>${w}</small>`}</button>`)}</span>` : ''}
          </div>
          <div class="dash-buf-chips">
            ${sizes.map(sz => { const off = !!(okSizes && !okSizes.includes(sz) && sz !== bsize);
              return html`<button
              class=${cls('buf-chip ro-inert', sz === bsize && 'on', applying === sz && 'busy', off && 'buf-off')}
              disabled=${!!applying || !audioReady || off} onClick=${() => setBuf(sz)}
              title=${off ? `${(data && data.audio_driver) || 'Your audio driver'} does not offer ${sz} samples` : BUF_HINT[sz] || ''}>
              <b>${sz}</b><span>${(() => { const m = !desktopAudio && data && data.audio_latency_by_size && data.audio_latency_by_size[sz];
                return m ? latencyLabel({ latency_ms: m[0], latency_source: m[1] }) : (2 * sz / audioRate * 1000).toFixed(1) + ' ms'; })()}</span>
            </button>`; })}
          </div>
          <div class="dash-buf-hint">
            ${!audioReady && desktopAudio ? html`<span class="dash-hint">Restart the golem desktop launcher to load the audio controls.</span>`
              : applying ? html`<span class="dash-hint">⏳ applying ${applying} — audio engine restarting (~10 s)…</span>`
              : html`<span class="muted">${bsize ? `${bsize} smp — ${BUF_HINT[bsize] || ''}` : '…'}${!desktopAudio && xr > 0 ? (periods === 2 ? ' · ⚠ dropouts: choose ×3, or a bigger buffer' : ' · ⚠ dropouts: step the buffer UP') : ''}</span>`}
            ${!applying ? html`<${LatencySplit} split=${s.latency_split} />` : ''}
            ${/* LE PILOTE GARDE LA MAIN (2026-10-18) : sa latence ne suit pas le buffer demandé — le réglage vit dans son
                  panneau (Focusrite Control, ASIO Configuration de REAPER…), pas ici */''}
            ${desktopAudio && !applying && data && data.audio_driver_override ? html`<span class="dash-hint warn">
              ⚠ ${(data.audio_driver_override.driver ? esc(data.audio_driver_override.driver) + ' reports ' : 'Your audio driver reports ')
              + data.audio_driver_override.reported_ms} ms where ${bsize || 'this'} samples should give about ${data.audio_driver_override.expected_ms} ms:
              the driver keeps its own buffer. ${data.engine && data.engine.id !== 'reaper'
                ? 'Set it in the card’s control panel (Focusrite Control, UA Volt Control Panel…), turn off any “Safe Mode”, then restart golem.'
                : 'Set it in the card’s control panel (Focusrite Control, or REAPER ▸ Preferences ▸ Audio ▸ Device ▸ ASIO Configuration), turn off any “Safe Mode”, then restart REAPER from the Reaper tile.'}</span>` : ''}
          </div>
        </div>
        ${/* un golem dédié s'éteint de tout appareil appairé (docs/installer.md §4) : la rangée sans ses réglages d'admin */''}
        ${admin && data ? html`<${MachineRow} platform=${data.platform} acts=${acts} />` : power ? html`<div class="dash-pc">
          <div class="dash-pc-txt"><b>This golem</b><span class="muted">golem and its computer start and stop together.</span></div>${power}</div>` : ''}
      </div>`;
}

// ── sous-onglet Content : inventaire de la bibliothèque et du pédalier ───────
const Stat = (num, label, sub, state) => html`<div class=${cls('stat-card', state)}>
  <b class="stat-num">${num ?? '…'}</b>
  <div class="stat-lbl">${label}</div>
  ${sub ? html`<div class="stat-sub">${sub}</div>` : ''}
</div>`;

const fmtBytes = n => !n ? '—' : n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' kB'
  : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB';
const fmtDate = t => { try { return new Date(t * 1000).toLocaleString(); } catch { return ''; } };

// LA BARRE DE SETTINGS (mockups/settings-nav.html, validée le 2026-10-20) : System ne garde que la machine — ses
// commandes et ses mesures (Dashboard), son état et ses réparations (Health). Mode est un onglet de tête ; Audio
// Engine et Separation Engine vivent dans Engines, Storage et Factory dans Content (app/page-systeme.js redirige
// les anciennes adresses #/system/sys/…).
const SUB_TABS = [['dash', 'Dashboard'], ['health', 'Health'], ['cores', 'CPU cores'], ['display', 'Display']];

export function SystemPage({ rig, sub }) {
  // #/system/sys/health/<fait> : la ligne de Health qu'une puce de /live désigne (docs/assistant.md §3)
  const focus = sub && sub.startsWith('health/') ? sub.slice(7) : null;
  if (focus) sub = 'health';
  const valid = id => SUB_TABS.some(([tid]) => tid === id);
  const [tab, setTabRaw] = useState(sub && valid(sub) ? sub : 'dash');
  // deep-link vivant du SOUS-onglet : #/system/sys/health (puce de /live).
  // Un clic de sous-onglet ÉCRIT l'URL (source de vérité, comme les onglets du hub).
  useEffect(() => { if (sub && valid(sub)) setTabRaw(sub); }, [sub]);
  const setTab = id => { setTabRaw(id); go('system/sys/' + id); };
  // LA PLAQUE (2026-09-24, docs/connect.md §4.5) : le numéro à vie du golem, attribué par golem.fm à la
  // MACHINE — c'est le nom public du rack. Dans la ligne des onglets : le dashboard n'a pas une ligne libre.
  const { data: sys } = useAsync(() => fetch('/api/system').then(r => r.json()), []);
  const serial = (sys && sys.serial) || {};
  // ⏻ ARRÊTER GOLEM (docs/installer.md §4, 2026-10-06) : en server, il n'y a pas de fenêtre, donc pas
  // de ⏻ de coquille. L'APPAREIL PRINCIPAL seulement (admin, ou cet ordinateur) : le bridge refuse les
  // autres (/api/ui/quit est au palier admin, bridge/auth.py) — on ne leur montre donc pas le bouton.
  const { data: who } = useAsync(() => fetch('/api/auth/whoami').then(r => r.json()).catch(() => null), []);
  const canStop = !!(who && (who.local || (who.device && who.device.admin)));
  const [halt, setHalt] = useState(0);                 // 0 repos · 1 armé (« sure? ») · 2 arrêté
  useEffect(() => { if (halt !== 1) return; const t = setTimeout(() => setHalt(0), 3000); return () => clearTimeout(t); }, [halt]);
  const stopGolem = async () => {
    if (halt !== 1) { setHalt(1); return; }
    setHalt(2);
    await post('/api/ui/quit', { stop: true }).catch(() => null);   // le bridge meurt en répondant
  };
  // ── PASSER D'UN USAGE À L'AUTRE, dans les deux sens (docs/installer.md §4) ──────────────────────────────
  // Dans la fenêtre golem (la coquille device.html) : « Continue on a tablet », le MÊME panneau que son 📱, qui
  // ferme la fenêtre à la fin. Ailleurs (une tablette, un téléphone, un onglet) : « Show on this computer » rouvre
  // la fenêtre sur l'ordinateur — grisé, AVEC SA RAISON en clair, quand il n'a pas d'écran (ui.can_show).
  const tabletSheet = shellTabletSheet();
  const ui = (rig && rig.state && rig.state.ui) || {};
  const cs = ui.can_show || { ok: false, why: 'asking golem…' };
  const power = usePower();                             // éteindre / redémarrer l'ordinateur d'un golem dédié
  const [showMsg, setShowMsg] = useState('');
  useEffect(() => { if (!showMsg || showMsg === 'opening…') return; const t = setTimeout(() => setShowMsg(''), 6000); return () => clearTimeout(t); }, [showMsg]);
  const showHere = async () => {
    if (!cs.ok) { setShowMsg('✗ ' + cs.why); return; }
    setShowMsg('opening…');
    const r = await post('/api/ui/show', {}).catch(e => e.body || { ok: false, why: String(e) });
    setShowMsg(r.ok ? '✓ golem opened its window on the computer — the sound did not stop' : '✗ ' + (r.why || r.error || 'failed'));
  };
  // au même endroit que ⏻ Stop golem, qu'ils remplacent sur un golem dédié : l'arrêter sans éteindre l'ordinateur y
  // laissait une machine sans écran que rien ne relançait (retour du mainteneur, 2026-12-31)
  const powerBtns = [['restart', '↻ Restart golem'], ['shutdown', '⏻ Shut down golem']].map(([a, lb]) => html`
    <button class=${cls('sys-pc-btn sys-power', !power.can && 'off')} aria-disabled=${!power.can} title=${power.why || 'golem and its computer'}
      onClick=${() => power.can ? power.go(a) : setShowMsg('✗ ' + power.why)}>${lb}</button>`);
  return html`
    <div class="system pg-fit">
      <div class="sys-tabs sub-tabs">
        ${SUB_TABS.map(([id, label]) => { const dot = id === 'health' ? (healthDot((rig || {}).state) || {}).badge : null;
          return html`<button class=${cls('sys-tab', tab === id && 'on')} title=${dot ? 'something needs your attention in Health' : ''}
          onClick=${() => setTab(id)}>${label}${dot ? html`<i class=${'svc-dot ' + dot}></i>` : ''}</button>`; })}
        ${/* PROVISOIRE (2026-09-29) : un numéro rendu par un serveur qui n'est pas golem.fm (une base de
              dev) n'est pas gravé — il se montre grisé, avec son serveur, pour ne jamais passer pour le nom
              public du rack. */''}
        ${serial.name ? html`<span class=${cls('sys-plate', serial.conflict && 'bad', serial.provisional && 'prov')}
            title=${serial.provisional ? `provisional number from ${serial.server || 'a test server'} — only golem.fm issues this rack’s lifetime number`
                  : serial.conflict ? `golem.fm now answers ${serial.conflict} for this machine — the number kept here is ${serial.name}; tell golem.fm`
                                    : 'this rack’s lifetime number on golem.fm' + (serial.issued_at ? ' · issued ' + serial.issued_at.slice(0, 10) : '')}>
          ${serial.conflict ? '⚠ ' : ''}${serial.name}${serial.provisional ? html`<small> · test</small>` : ''}</span>` : ''}
      </div>
      ${power.confirmEl}${power.err ? html`<div class="sys-note bad">✗ ${power.err}</div>` : ''}
      ${showMsg && halt !== 2 ? html`<div class=${cls('sys-note', showMsg.startsWith('✗') && 'bad')}>${showMsg}</div>` : ''}
      ${halt === 2 ? html`<div class="sys-stopped">golem stopped — Reaper and the bridge are off. Start it again on the computer (the golem icon, or <code>golem server</code>).</div>` : ''}
      ${tab === 'cores' ? html`<${CpuCoresPanel} rig=${rig} />` : ''}
      ${tab === 'display' ? html`<${DisplayPanel} rig=${rig} />` : ''}
      ${tab === 'dash' ? html`<${DashboardPanel} rig=${rig} admin=${canStop} power=${power.show ? powerBtns : null} acts=${canStop ? html`
          ${tabletSheet ? html`<button class="sys-pc-btn" onClick=${() => tabletSheet()}
              title="the address and its QR for a tablet, then this window closes — golem keeps running">Continue on a tablet</button>`
            : power.show && !cs.ok ? '' : html`<button class=${cls('sys-pc-btn edit-only', !cs.ok && 'off')} aria-disabled=${!cs.ok}
              title=${cs.ok ? 'open the golem window on the computer — the sound does not stop' : cs.why} onClick=${showHere}>
              Show on this computer</button>`}
          ${power.show ? powerBtns : !power.known ? '' : html`<button class=${cls('sys-halt', halt === 1 && 'arm')} disabled=${halt === 2}
            title="stop golem: Reaper, the bridge and its windows — the sound stops" onClick=${stopGolem}>
            ${halt === 1 ? 'Stop golem — sure?' : halt === 2 ? 'stopping…' : '⏻ Stop golem'}</button>`}` : null} />`
      : tab === 'health' ? html`<${HealthPage} focus=${focus} />` : ''}
    </div>`;
}
