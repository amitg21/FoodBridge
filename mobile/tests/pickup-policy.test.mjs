import assert from 'node:assert/strict';
import test from 'node:test';

import { canShowPickupDetails, servingQuantity } from '../services/pickup-policy.ts';

test('reserve validates quantities against the current availability', () => {
  assert.equal(servingQuantity('03', 3), 3);
  for (const invalid of ['', '0', '4', '1.5', '1e0', '+1', '-1', '1\n', '10000000000']) {
    assert.equal(servingQuantity(invalid, 3), null);
  }
  assert.equal(servingQuantity('2147483647', 2147483647), 2147483647);
});

test('pickup details disappear at the deadline, on stale access and during mutation recovery', () => {
  const expiry = '2035-01-01T12:00:00Z';
  const before = Date.parse(expiry) - 1;
  assert.equal(canShowPickupDetails(true, true, false, expiry, before), true);
  assert.equal(canShowPickupDetails(false, true, false, expiry, before), false);
  assert.equal(canShowPickupDetails(true, false, false, expiry, before), false);
  assert.equal(canShowPickupDetails(true, true, true, expiry, before), false);
  assert.equal(canShowPickupDetails(true, true, false, expiry, before + 1), false);
});
