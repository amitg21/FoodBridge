import assert from 'node:assert/strict';
import test from 'node:test';

import { canShowPickupDetails, pickupDisplayAddress } from '../services/pickup-policy.ts';

test('pickup details disappear at the deadline, on stale access and during mutation recovery', () => {
  const expiry = '2035-01-01T12:00:00Z';
  const before = Date.parse(expiry) - 1;
  assert.equal(canShowPickupDetails(true, true, false, expiry, before), true);
  assert.equal(canShowPickupDetails(false, true, false, expiry, before), false);
  assert.equal(canShowPickupDetails(true, false, false, expiry, before), false);
  assert.equal(canShowPickupDetails(true, true, true, expiry, before), false);
  assert.equal(canShowPickupDetails(true, true, false, expiry, before + 1), false);
});

test('pickup details keep real address text and hide stored pin and fixture placeholders', () => {
  assert.equal(pickupDisplayAddress('Collect at the east entrance'), 'Collect at the east entrance');
  assert.equal(pickupDisplayAddress('Simulated pickup at the selected pin.'), undefined);
  assert.equal(pickupDisplayAddress('Simulated pickup at the selected real pin.'), undefined);
  assert.equal(pickupDisplayAddress('Fictional location fixture'), undefined);
});
