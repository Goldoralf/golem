// SPDX-License-Identifier: GPL-3.0-or-later
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { stickyNotches, fixedBank, planKeep, planForget } from './ringout-model.mjs';

const vals = { live1_hz: 2510, live1_cut: 12, live1_w: 60, live1_kind: 4,
               live2_hz: 812, live2_cut: 9, live2_w: 60, live2_kind: 4,
               live3_hz: 400, live3_cut: 3, live3_w: 60, live3_kind: 1 };

test('only sticky notches are kept, low to high', () => {
  assert.deepEqual(stickyNotches(vals).map(n => n.hz), [812, 2510]);
});

test('keep fills free slots in w, hz, cut order', () => {
  const r = planKeep({ fix1_hz: 300, fix1_cut: 6, fix1_w: 60 }, stickyNotches(vals));
  assert.equal(r.kept, 2);
  assert.deepEqual(r.writes.slice(0, 3), [['fix2_w', 60], ['fix2_hz', 812], ['fix2_cut', 9]]);
  assert.equal(r.writes[3][0], 'fix3_w');
});

test('a notch already in the bank is not copied twice', () => {
  const r = planKeep({ fix1_hz: 815, fix1_cut: 9 }, stickyNotches(vals));
  assert.equal(r.kept, 1);
  assert.equal(r.writes[1][1], 2510);
});

test('a full bank says how many were left out', () => {
  const full = {};
  for (let i = 1; i <= 6; i++) Object.assign(full, { [`fix${i}_hz`]: 100 * i, [`fix${i}_cut`]: 6 });
  const r = planKeep(full, stickyNotches(vals));
  assert.equal(r.kept, 0);
  assert.equal(r.skipped, 2);
});

test('forget writes every cut to zero', () => {
  assert.equal(planForget().length, 6);
  assert.deepEqual(fixedBank({ fix1_hz: 300, fix1_cut: 0 }), []);
});
