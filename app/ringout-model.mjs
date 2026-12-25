// SPDX-License-Identifier: GPL-3.0-or-later
// Le RING OUT de l'anti-larsen (golem-fx 0.8.5, README de gfx-suppressor « As coded » §4-5) — la logique, sans écran.
// Les meters du plugin (lus par /api/meters/read) donnent six crans liveN_{hz,cut,w,kind} ; kind = 4 = un cran COLLANT,
// celui que le ring out a trouvé. On le recopie dans la banque Fixed (fixN_*), qui est un réglage du bloc : la salle
// apprise, gardée avec la lane. Un emplacement Fixed est LIBRE quand sa coupe est 0 (« ring out again » écrit 0).
export const SLOTS = 6;
export const STICKY = 4;

// les crans collants des meters, du plus grave au plus aigu : [{hz, cut, w}]
export function stickyNotches(vals) {
  const out = [];
  for (let i = 1; i <= SLOTS; i++) {
    const v = vals || {};
    if (Math.round(v[`live${i}_kind`]) === STICKY && v[`live${i}_hz`] > 0)
      out.push({ hz: v[`live${i}_hz`], cut: v[`live${i}_cut`] || 0, w: v[`live${i}_w`] || 0 });
  }
  return out.sort((a, b) => a.hz - b.hz);
}

// la banque Fixed telle que le bloc la porte : [{slot, hz, cut, w}] des emplacements occupés
export function fixedBank(params) {
  const p = params || {};
  const out = [];
  for (let i = 1; i <= SLOTS; i++) if ((p[`fix${i}_cut`] || 0) > 0 && (p[`fix${i}_hz`] || 0) > 0)
    out.push({ slot: i, hz: p[`fix${i}_hz`], cut: p[`fix${i}_cut`], w: p[`fix${i}_w`] });
  return out;
}

// les écritures qui recopient `notches` dans les emplacements libres, dans l'ordre que demande golem-fx (w, hz, cut :
// la coupe en dernier, le cran ne s'ouvre qu'une fois placé). Un cran déjà dans la banque (même fréquence à 1 % près)
// n'est pas recopié. Rend {writes: [[id, valeur]], kept, skipped}.
export function planKeep(params, notches) {
  const p = params || {};
  const have = fixedBank(p);
  const free = [];
  for (let i = 1; i <= SLOTS; i++) if (!((p[`fix${i}_cut`] || 0) > 0 && (p[`fix${i}_hz`] || 0) > 0)) free.push(i);
  const writes = [];
  let kept = 0, skipped = 0;
  for (const n of notches || []) {
    if (have.some(h => Math.abs(h.hz - n.hz) <= n.hz * 0.01)) continue;
    const slot = free.shift();
    if (!slot) { skipped++; continue; }
    writes.push([`fix${slot}_w`, Math.round(n.w)], [`fix${slot}_hz`, Math.round(n.hz)],
                [`fix${slot}_cut`, Math.round(n.cut * 10) / 10]);
    kept++;
  }
  return { writes, kept, skipped };
}

// oublier la salle : chaque coupe Fixed à 0
export function planForget() {
  return Array.from({ length: SLOTS }, (_, i) => [`fix${i + 1}_cut`, 0]);
}
