// SPDX-License-Identifier: GPL-3.0-or-later
// Le LEARN du leveler (golem-fx gfx-leveler README §5.2, 2026-12-25) — la logique, sans écran. Pendant que le chanteur
// chante une phrase à sa distance normale, on lit le meter `loud` (LUFS) pendant 5 s CUMULÉES de `state` = 1 (voix
// détectée), et `target` = cette sonie. `output` n'est jamais écrit : le niveau de la lane reste à son gain.
export const LEARN_S = 5;

// un apprentissage : feed(vals, t) à chaque lecture des meters ; done = la cible apprise (arrondie au dixième), ou null
export function learner(range = { min: -40, max: -6 }) {
  let sung = 0, last = null, sum = 0, n = 0;
  return {
    feed(vals, t) {
      const on = vals && Math.round(vals.state) === 1 && Number.isFinite(vals.loud) && vals.loud > -70;
      if (on && last !== null) sung += Math.min(t - last, 0.5);     // un trou de lecture ne compte pas pour du chant
      last = on ? t : null;
      if (on) { sum += vals.loud; n++; }
      return this.progress();
    },
    progress() { return Math.min(1, sung / LEARN_S); },
    done() {
      if (sung < LEARN_S || !n) return null;
      const v = Math.round((sum / n) * 10) / 10;
      return Math.max(range.min, Math.min(range.max, v));
    },
  };
}
