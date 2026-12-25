// SPDX-License-Identifier: GPL-3.0-or-later
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { learner } from './leveler-model.mjs';

test('five seconds of singing give the mean loudness as target', () => {
  const l = learner();
  for (let t = 0; t <= 5.2; t += 0.1) l.feed({ state: 1, loud: -21 + (t > 2.5 ? 1 : 0) }, t);
  assert.equal(l.progress(), 1);
  assert.ok(Math.abs(l.done() - -20.5) <= 0.1);
});

test('pauses do not count', () => {
  const l = learner();
  for (let t = 0; t < 10; t += 0.1) l.feed({ state: t % 2 < 1 ? 1 : 0, loud: -20 }, t);
  assert.equal(l.done(), null);
  assert.ok(l.progress() > 0.8 && l.progress() < 1);
});

test('a gap in the readings is not counted as singing', () => {
  const l = learner();
  l.feed({ state: 1, loud: -20 }, 0);
  l.feed({ state: 1, loud: -20 }, 30);
  assert.ok(l.progress() <= 0.1);
});

test('the target stays in the parameter range', () => {
  const l = learner({ min: -30, max: -10 });
  for (let t = 0; t <= 6; t += 0.1) l.feed({ state: 1, loud: -4 }, t);
  assert.equal(l.done(), -10);
});
