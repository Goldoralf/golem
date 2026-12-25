// SPDX-License-Identifier: GPL-3.0-or-later
// LA GRILLE DE PAS (2026-12-25) commune à trois pédales golem-fx — gfx-arp README §5.3, gfx-seqfilter §5.2,
// gfx-killswitch §4 : `steps` colonnes (1 – 16), une valeur par colonne (s1 … s16 ; aucune sur le Killswitch), des
// rangées de bascules qui lisent et écrivent des masques de 16 bits (bit i − 1 = pas i), et la tête de lecture sur le
// meter `step` (1 – 16, 0 = rien) quand la pédale le publie. La logique, sans écran.
export const GRIDS = {
  arpeggiator: { values: { min: -24, max: 24, unit: 'st' }, length: 'steps', meter: 'step',
                 rows: [['pattern', 'Gate'], ['ties', 'Tie'], ['accent', 'Accent']],
                 custom: { id: 'figure', value: 'Custom' } },
  'seq-filter': { values: { min: -48, max: 48, unit: 'st' }, length: 'steps', meter: 'step',
                  rows: [['pattern', 'Fire'], ['accent', 'Accent'], ['slide', 'Slide']] },
  killswitch: { values: null, length: 'steps', meter: null, rows: [['pattern', 'Gate'], ['accent', 'Accent']] },
};
export const N = 16;

// les ids de paramètres que la grille prend en charge pour ce type (retirés de la liste ordinaire du groupe)
export function gridIds(type) {
  const g = GRIDS[type];
  if (!g) return new Set();
  const ids = [g.length, ...g.rows.map(r => r[0])];
  if (g.values) for (let i = 1; i <= N; i++) ids.push('s' + i);
  return new Set(ids);
}

export const bit = (mask, i) => ((Number(mask) || 0) >> (i - 1)) & 1;

// le masque avec le pas i basculé ; `pattern` (les pas qui jouent) garde au moins un pas : golem-fx le borne à 1
export function toggle(mask, i, id) {
  const m = (Number(mask) || 0) ^ (1 << (i - 1));
  return id === 'pattern' && (m & 0xffff) === 0 ? Number(mask) : m & 0xffff;
}

// la longueur, bornée à 1 – 16
export const clampLen = n => { const v = Number(n); return Number.isFinite(v) ? Math.max(1, Math.min(N, Math.round(v))) : N; };

// la valeur d'une colonne depuis une position verticale (0 = haut, 1 = bas), au demi-ton
export function valueAt(frac, { min, max }) {
  const f = Math.max(0, Math.min(1, frac));
  return Math.round(max - f * (max - min));
}

// l'intervalle lu (P5, M3, 8va…) : ce que gfx-arp affiche sous chaque colonne
const NAMES = ['0', 'm2', 'M2', 'm3', 'M3', 'P4', 'TT', 'P5', 'm6', 'M6', 'm7', 'M7'];
export function interval(st) {
  const v = Math.round(Number(st) || 0);
  if (v === 0) return '0';
  const a = Math.abs(v), oct = Math.floor(a / 12), r = a % 12;
  const s = r === 0 ? (oct === 1 ? '8va' : oct + ' oct') : (oct ? oct * 12 + r + '' : NAMES[r]);
  return (v < 0 ? '−' : '') + s;
}
