import assert from 'node:assert/strict';
import test from 'node:test';

import { codes, contractText, donationCreate, donationDetail, donationPatch, donationSummary, foodRequestDetail, storageCodes } from '../services/supply-demand-contracts.ts';
import {
  buildDonationCreate, buildDonationPatch, buildFoodRequestCreate, buildFoodRequestPatch,
  comparePatchFields, distanceThousandths, servingQuantity,
} from '../services/supply-demand-form-policy.ts';
import {
  canonicalTimestamp, compareTimestamps, deviceLocalOffsets, deviceLocalTimestamp, timestampFromFields,
} from '../services/supply-demand-time.ts';
import { donation, donationInput, end, foodRequest, now, other, prepared, requestInput } from './supply-demand-fixtures.mjs';

const donationDraft = { ...donationInput, total_servings: '20' };
const requestDraft = { ...requestInput, requested_servings: '20', capacity_servings: '12', max_distance_km: '99999.999' };

test('donation create can omit preparation and read projections distinguish unknown from missing', () => {
  const { preparation_at: _preparation, ...unknown } = donationDraft;
  assert.equal(buildDonationCreate(unknown, now).preparation_at, null);
  assert.equal(donationCreate({ ...donationInput, preparation_at: null }).preparation_at, null);
  assert.equal(donationSummary({ ...donation, preparation_at: null }).preparation_at, null);
  assert.equal(donationDetail({ ...donation, preparation_at: null }).preparation_at, null);
  assert.throws(() => donationDetail({ ...donation, preparation_at: undefined }));
  assert.throws(() => buildDonationCreate({ ...unknown, collection_deadline: now.toISOString() }, now));
  assert.throws(() => buildDonationCreate({ ...unknown, safety: { ...unknown.safety, attested: false } }, now));
});

test('donation PATCH distinguishes clearing from omission and requires fresh attestation', () => {
  const unknown = { ...donation, preparation_at: null };
  const attested = { attested: true };
  assert.deepEqual(buildDonationPatch(donation, { total_servings: '25' }, now), { total_servings: 25 });
  assert.throws(() => buildDonationPatch(donation, { preparation_at: null }, now), /fresh donor declaration/);
  const clear = { preparation_at: null, safety: attested };
  assert.deepEqual(buildDonationPatch(donation, clear, now), clear);
  assert.deepEqual(donationPatch(clear), clear);
  assert.equal(buildDonationPatch(unknown, clear, now), null);
  assert.deepEqual(buildDonationPatch(unknown, { preparation_at: prepared, safety: attested }, now),
    { preparation_at: prepared, safety: attested });
  assert.throws(() => buildDonationPatch(unknown, { preparation_at: end, safety: attested }, now));
});

test('strict servings respect signed integer bounds without coercing punctuation or Unicode digits', () => {
  assert.equal(servingQuantity('1'), 1);
  assert.equal(servingQuantity('2147483647'), 2147483647);
  for (const value of ['', '0', '2147483648', '1.0', '1e2', '+1', '-1', '1,000', '１', '1\n', ' 1']) {
    assert.throws(() => servingQuantity(value), RangeError);
  }
});

test('distance keeps exact thousandths until validation and serializes both bounds as numbers', () => {
  assert.equal(distanceThousandths('0.001'), 1);
  assert.equal(distanceThousandths('99999.999'), 99999999);
  assert.equal(distanceThousandths('3.4'), 3400);
  for (const value of ['1.0000', '0.0009', '100000', '0', '-1', 'NaN', 'Infinity', '1e0', '1,2', '1\n', '9'.repeat(1000)]) {
    assert.throws(() => distanceThousandths(value), RangeError);
  }
  for (const input of ['0.001', '99999.999']) {
    const payload = buildFoodRequestCreate({ ...requestDraft, max_distance_km: input }, now);
    assert.ok(JSON.stringify(payload).includes(`"max_distance_km":${input}`));
  }
  assert.throws(() => buildFoodRequestCreate({ ...requestDraft, capacity_servings: '21' }, now));
});

test('timestamp validation preserves microseconds and supports explicit offsets', () => {
  assert.equal(timestampFromFields('2028-02-29', '12:30', '+05:30'), '2028-02-29T07:00:00.000000Z');
  assert.equal(canonicalTimestamp('2035-01-01T23:59:59.1-04:00'), '2035-01-02T03:59:59.100000Z');
  assert.equal(compareTimestamps(prepared, '2035-01-01T13:30:00.123456+05:30'), 0);
  assert.equal(compareTimestamps(prepared, '2035-01-01T08:00:00.123457Z'), -1);
  for (const bad of [
    '2027-02-29T12:00:00Z', '2035-04-31T00:00:00Z', '2035-01-01T24:00:00Z',
    '2035-01-01T00:60:00Z', '2035-01-01T00:00:60Z', '2035-01-01T00:00:00.1234567Z',
    '2035-01-01T00:00:00+24:00', '2035-01-01T00:00:00-01:60', '2035-01-01T00:00:00',
    '9999-12-31T23:59:59-01:00', '1000-01-01T00:00:00+01:00',
  ]) assert.throws(() => canonicalTimestamp(bad), RangeError);
});

test('device-local DST gap and repeated hour require a real local offset', () => {
  const original = process.env.TZ;
  process.env.TZ = 'America/New_York';
  try {
    assert.deepEqual(deviceLocalOffsets('2026-03-08', '02:30'), []);
    assert.throws(() => deviceLocalTimestamp('2026-03-08', '02:30', '-05:00'));
    assert.deepEqual(deviceLocalOffsets('2026-11-01', '01:30'), ['-05:00', '-04:00']);
    assert.throws(() => deviceLocalTimestamp('2026-11-01', '01:30'));
    assert.throws(() => deviceLocalTimestamp('2026-11-01', '01:30', '+00:00'));
    assert.equal(deviceLocalTimestamp('2026-11-01', '01:30', '-04:00'), '2026-11-01T05:30:00.000000Z');
    assert.equal(deviceLocalTimestamp('2026-11-01', '01:30', '-05:00'), '2026-11-01T06:30:00.000000Z');
    assert.equal(deviceLocalTimestamp('2026-11-01', '09:00'), '2026-11-01T14:00:00.000000Z');
    assert.deepEqual(deviceLocalOffsets('2026-11-01', '01:30', () => NaN), []);
  } finally {
    if (original === undefined) delete process.env.TZ;
    else process.env.TZ = original;
  }
});

test('text uses code-point lengths and follows the backend control and trimming policy', () => {
  assert.equal(contractText('😀'.repeat(160), 160), '😀'.repeat(160));
  assert.equal(contractText('\u00a0é\u00a0', 160), 'é');
  assert.equal(contractText('\ufeffA', 160), '\ufeffA');
  assert.throws(() => contractText('😀'.repeat(161), 160));
  assert.throws(() => contractText('\tA\t', 160));
  assert.throws(() => contractText('A\nB', 160));
  assert.throws(() => contractText('\ud800', 160));
  assert.equal(contractText('\tSynthetic\t', 120, false), 'Synthetic');
});

test('declaration rules reject missing attestation and inconsistent or duplicate allergen codes', () => {
  assert.throws(() => buildDonationCreate({ ...donationDraft, safety: { ...donationDraft.safety, attested: false } }, now));
  const unknown = { ...donationDraft, safety: { ...donationDraft.safety, allergens_known: false } };
  assert.throws(() => buildDonationCreate(unknown, now));
  assert.equal(buildDonationCreate({ ...unknown, safety: { ...unknown.safety, allergen_codes: [] } }, now).safety.allergens_known, false);
  assert.throws(() => buildDonationCreate({ ...donationDraft, safety: { ...donationDraft.safety, allergen_codes: ['EGG', 'EGG'] } }, now));
  assert.deepEqual(codes(['CHILLED', 'AMBIENT'], storageCodes, 1), ['AMBIENT', 'CHILLED']);
  assert.throws(() => buildFoodRequestCreate({ ...requestDraft, accepted_categories: [] }, now));
  assert.throws(() => buildFoodRequestCreate({ ...requestDraft, supported_storage: ['frozen'] }, now));
  assert.deepEqual(buildFoodRequestCreate(requestDraft, now).excluded_allergens, []);
});

test('partial donation edits preserve microseconds and request attestation only for substantive changes', () => {
  assert.deepEqual(buildDonationPatch(donation, { location_id: other, total_servings: '22' }, now), { location_id: other, total_servings: 22 });
  assert.deepEqual(buildDonationPatch(donation, {
    preparation_at: '2035-01-01T13:30:00.123456+05:30', total_servings: '21',
  }, now), { total_servings: 21 });
  assert.equal(buildDonationPatch(donation, { food_name: ' Synthetic dish ', safety: { attested: true } }, now), null);
  assert.throws(() => buildDonationPatch(donation, { preparation_at: '2035-01-01T08:00:00.123457Z' }, now));
  assert.deepEqual(buildDonationPatch(donation, { food_name: 'Updated fixture', safety: { attested: true } }, now), {
    food_name: 'Updated fixture', safety: { attested: true },
  });
  assert.deepEqual(buildDonationPatch(donation, {
    safety: { allergens_known: false, allergen_codes: [], attested: true },
  }, now), { safety: { allergens_known: false, allergen_codes: [], attested: true } });
});

test('request patches merge capacity and availability and consider equal sets, distances and instants unchanged', () => {
  const current = { ...foodRequest, accepted_categories: ['FRESH_PRODUCE', 'COOKED_VEG'], max_distance_km: 5 };
  assert.equal(buildFoodRequestPatch(current, {
    accepted_categories: ['COOKED_VEG', 'FRESH_PRODUCE'],
    availability_start: '2035-01-01T13:30:00.123456+05:30', max_distance_km: '5.000',
  }, now), null);
  assert.throws(() => buildFoodRequestPatch(current, { requested_servings: '10' }, now));
  assert.throws(() => buildFoodRequestPatch(current, { availability_end: now.toISOString() }, now));
  assert.throws(() => buildFoodRequestPatch(current, { availability_end: '2035-01-04T01:00:00Z' }, new Date('2035-01-02T09:00:00.655Z')));
  assert.deepEqual(buildFoodRequestPatch(current, { requested_servings: '10', capacity_servings: '10' }, now), { requested_servings: 10, capacity_servings: 10 });
  assert.ok(buildFoodRequestCreate({ ...requestDraft, availability_start: '2035-01-01T13:00:00Z' }, now));
  assert.throws(() => buildDonationCreate({ ...donationDraft, preparation_at: '2035-01-01T13:00:00Z' }, now));
});

test('decoders accept historical detail and reject malformed counters, nested fields, flags and times', () => {
  assert.equal(donationDetail({ ...donation, deadline_elapsed: true }).deadline_elapsed, true);
  assert.equal(donationDetail({ ...donation, safety: { ...donation.safety, handling_declaration: null } }).safety.handling_declaration, null);
  assert.equal(foodRequestDetail({ ...foodRequest, availability_elapsed: true }).availability_elapsed, true);
  for (const invalid of [
    { ...donation, available_servings: 21 }, { ...donation, reserved_servings: -1 },
    { ...donation, deadline_elapsed: 'false' }, { ...donation, safety: {} },
    { ...donation, safety: { ...donation.safety, handling_declaration: undefined } },
  ]) assert.throws(() => donationDetail(invalid));
  for (const invalid of [
    { ...foodRequest, capacity_servings: 21 }, { ...foodRequest, remaining_capacity_servings: 11 },
    { ...foodRequest, max_distance_km: '1' }, { ...foodRequest, max_distance_km: 1.0001 },
    { ...foodRequest, availability_start: end }, { ...foodRequest, availability_not_started: true, availability_elapsed: true },
  ]) assert.throws(() => foodRequestDetail(invalid));
});

test('PATCH reconciliation compares submitted fields with current persisted fields', () => {
  assert.deepEqual(comparePatchFields({ total_servings: 22, preparation_at: prepared,
    safety: { attested: true, allergen_codes: ['EGG'], handling_declaration: 'Another fixture' } }, donation), [
    { field: 'total_servings', matches: false }, { field: 'preparation_at', matches: true },
    { field: 'safety.allergen_codes', matches: true }, { field: 'safety.handling_declaration', matches: false },
  ]);
});
