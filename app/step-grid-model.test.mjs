// SPDX-License-Identifier: GPL-3.0-or-later
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { GRIDS, gridIds, bit, toggle, clampLen, valueAt, interval } from './step-grid-model.mjs';

test('the grid takes the steps, masks and values of its pedal', () => {
  assert.ok(gridIds('arpeggiator').has('s16') && gridIds('arpeggiator').has('ties'));
  assert.ok(!gridIds('killswitch').has('s1') && gridIds('killswitch').has('pattern'));
  assert.equal(gridIds('delay').size, 0);
  assert.deepEqual(GRIDS['seq-filter'].rows.map(r => r[0]), ['pattern', 'accent', 'slide']);
});

test('bit i-1 is step i', () => {
  assert.equal(bit(0b101, 1), 1);
  assert.equal(bit(0b101, 2), 0);
  assert.equal(toggle(0, 3, 'accent'), 4);
  assert.equal(toggle(65535, 16, 'accent'), 32767);
});

test('the firing mask keeps at least one step', () => {
  assert.equal(toggle(1, 1, 'pattern'), 1);
  assert.equal(toggle(0, 1, 'accent'), 1);
  assert.equal(toggle(1, 1, 'accent'), 0);
});

test('length and values are bounded and snapped', () => {
  assert.equal(clampLen(0), 1);
  assert.equal(clampLen(40), 16);
  assert.equal(valueAt(0, { min: -24, max: 24 }), 24);
  assert.equal(valueAt(0.5, { min: -24, max: 24 }), 0);
  assert.equal(valueAt(1.2, { min: -48, max: 48 }), -48);
});

test('intervals read like the pedal', () => {
  assert.equal(interval(7), 'P5');
  assert.equal(interval(12), '8va');
  assert.equal(interval(-5), '−P4');
  assert.equal(interval(19), '19');
  assert.equal(interval(24), '2 oct');
});
