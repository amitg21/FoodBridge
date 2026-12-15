import assert from 'node:assert/strict';
import test from 'node:test';

import { ApiError, createApiClient } from '../services/api.ts';
import { createDonationsApi } from '../services/donations-api.ts';
import { donationStatus } from '../services/donation-display.ts';
import { createDonorOtpMemory } from '../services/donor-otp-memory.ts';
import { createFoodRequestsApi } from '../services/food-requests-api.ts';
import { createHomeApi } from '../services/home-api.ts';
import { createLocationsApi } from '../services/locations-api.ts';
import { canPresentPickupCode, createReservationsApi, validPickupCode } from '../services/reservations-api.ts';
import { createMutationController } from '../services/mutation-controller.ts';
import { createSupplyDemandTransport } from '../services/supply-demand-api.ts';
import { supplyDemandError } from '../services/supply-demand-errors.ts';
import { donation, donationInput, end, foodRequest, id, org, other, prepared, requestInput, scope, site } from './supply-demand-fixtures.mjs';

const key = 'synthetic-key';
const bundleItems = [{ name: 'Fictional lunch', category: 'COOKED_VEG' }, { name: 'Bread', category: null }];
const bundle = {
  id, donor_org_id: org, location_id: site, items: bundleItems, listing_kind: 'SYNTHETIC',
  lifecycle: 'OPEN', status: 'AVAILABLE', legacy_listing: false,
  deadline_elapsed: false, collection_deadline: end, created_at: prepared, updated_at: prepared,
};
const malformed = { name: 'ApiError', kind: 'invalid-response' };
const page = (items, limit = 20, offset = 0, total = items.length) => ({ items, limit, offset, total });
const createHeaders = (resource) => ({ Location: `/api/v1/${resource}/${id}`, 'Idempotency-Replayed': 'false' });
const submit = (intent) => createMutationController({
  isCurrent: (candidate) => candidate === scope,
  subscribeInvalidation: () => () => undefined,
}, () => key).submit(intent);

async function execute(intent) {
  const result = await submit(intent);
  assert.equal(result.status, 'succeeded');
  return result.result;
}

async function rejectMalformed(intent) {
  const result = await submit(intent);
  assert.equal(result.error?.code, 'invalid-response');
}

function fixture() {
  const calls = [];
  let response;
  const fetcher = async (url, options) => {
    calls.push({ url, ...options });
    return response;
  };
  const session = { authorized: (current, dispatch) => {
    assert.equal(current, scope);
    return dispatch('synthetic-token');
  } };
  const transport = createSupplyDemandTransport(scope.apiScope, { development: true, fetcher }, session);
  return {
    calls,
    respond(body, status = 200, headers) { response = Response.json(body, { status, headers }); },
    donations: createDonationsApi(transport),
    home: createHomeApi(transport),
    requests: createFoodRequestsApi(transport),
    locations: createLocationsApi(transport),
    reservations: createReservationsApi(transport),
  };
}

test('Home reads the current organisation through a typed private GET', async () => {
  const f = fixture();
  const body = { role: 'DONOR', confirmed_pickups: 2,
    activity: { active_pickups: 0, active_listings: 0 }, server_time: prepared };
  const noStore = { 'Cache-Control': 'no-store' };
  f.respond({ ...body, private_address: 'Fixture only' }, 200, noStore);
  assert.deepEqual(await f.home(scope, 'DONOR'), body);
  assert.deepEqual(f.calls.map(({ url, method, headers }) => [url, method, headers.get('Authorization')]),
    [[`${scope.apiScope}/users/me/home`, 'GET', 'Bearer synthetic-token']]);
  const recipient = { ...body, role: 'RECIPIENT',
    confirmed_pickups: 0, activity: { active_pickups: 0 } };
  f.respond(recipient, 200, noStore);
  assert.deepEqual(await f.home(scope, 'RECIPIENT'), recipient);
  f.respond(recipient, 200, noStore);
  await assert.rejects(f.home(scope, 'DONOR'), malformed);
  f.respond({ ...body, confirmed_pickups: -1 }, 200, noStore);
  await assert.rejects(f.home(scope, 'DONOR'), malformed);
  f.respond(body);
  await assert.rejects(f.home(scope, 'DONOR'), malformed);
});

test('pickup clients submit keyed mutations and only decode precise details from an active detail', async () => {
  const f = fixture();
  const row = { id, donation_id: other, items: bundleItems, organisation_name: 'Synthetic organisation',
    legacy_pickup: false, status: 'ACTIVE', expires_at: end, created_at: prepared, ended_at: null };
  const pickup = { label: 'Fictional library', address: 'Fictional entrance' };
  f.respond({ id, lifecycle: 'ACTIVE', created_at: prepared, pickup }, 201, createHeaders('reservations'));
  const { receipt, replayed } = await execute(f.reservations.reserve(scope, other));
  assert.deepEqual(receipt, { id, lifecycle: 'ACTIVE', created_at: prepared });
  assert.equal(replayed, false);
  assert.equal(f.calls[0].headers.get('Idempotency-Key'), key);
  assert.deepEqual(JSON.parse(f.calls[0].body), { donation_id: other });
  f.respond(page([{ ...row, pickup }]));
  assert.deepEqual((await f.reservations.list(scope, 'active', {}, other)).items, [row]);
  f.respond(page([{ ...row, pickup }]));
  await assert.rejects(f.reservations.list(scope, 'active', {}, id), malformed);
  f.respond({ ...row, pickup });
  assert.deepEqual((await f.reservations.detail(scope, id)).pickup, pickup);
  f.respond({ ...row, status: 'EXPIRED', ended_at: end, pickup });
  await assert.rejects(f.reservations.detail(scope, id), malformed);
  f.respond({ id, lifecycle: 'CANCELLED', cancelled_at: prepared }, 200, { 'Idempotency-Replayed': 'true' });
  assert.equal((await execute(f.reservations.cancel(scope, id))).replayed, true);
});

test('OTP issue replies must match current authorised status before displaying digits', async () => {
  const f = fixture();
  const result = { id, issuance_id: other, issued_at: prepared, expires_at: end, code: '000049' };
  const current = { ...result, state: 'CURRENT', server_time: prepared, issue_limit_until: null, attempt_limit_until: null };
  delete current.code;
  f.respond(result, 200, { 'Idempotency-Replayed': 'false' });
  const issued = await f.reservations.issueOtp(scope, id, null, key, () => {});
  assert.equal(issued.code, '000049');
  assert.deepEqual(JSON.parse(f.calls.at(-1).body), { expected_issuance_id: null });
  f.respond(current);
  const status = await f.reservations.otpStatus(scope, id);
  assert.equal(canPresentPickupCode(issued, status, Date.parse(prepared)), true);
  assert.equal(canPresentPickupCode(issued, { ...status, issuance_id: id }, Date.parse(prepared)), false);
  assert.equal(canPresentPickupCode(issued, { ...status, state: 'INVALIDATED' }, Date.parse(prepared)), false);
  assert.equal(canPresentPickupCode(issued, status, Date.parse(end)), false);
  f.respond(result, 200, { 'Idempotency-Replayed': 'true' });
  await assert.rejects(f.reservations.issueOtp(scope, id, null, key, () => {}), malformed);
  f.respond({ ...result, code: null }, 200, { 'Idempotency-Replayed': 'true' });
  const replay = await f.reservations.issueOtp(scope, id, null, key, () => {});
  assert.equal(canPresentPickupCode(replay, status, Date.parse(prepared)), false);
});

test('foreground reopening confirms cached OTP with a status read and uses no issuance allowance', async (t) => {
  const f = fixture();
  const memory = createDonorOtpMemory((candidate) => candidate === scope);
  t.after(memory.clear);
  memory.setForeground(true);
  const result = { id, issuance_id: other, issued_at: prepared, expires_at: end, code: '000049' };
  const { code: _digits, ...metadata } = result;
  const status = { ...metadata, state: 'CURRENT', server_time: prepared, issue_limit_until: null, attempt_limit_until: null };
  const now = Date.parse(end) - 30_000;
  f.respond(result, 200, { 'Idempotency-Replayed': 'false' });
  const issued = await f.reservations.issueOtp(scope, id, null, key, () => {});
  f.respond(status);
  memory.remember(scope, await f.reservations.otpStatus(scope, id), issued, now, memory.ticket(scope));
  const getDisplay = (fresh) => fresh && canPresentPickupCode(memory.get(scope, id) ?? {}, fresh, now);

  assert.equal(getDisplay(undefined), undefined);
  f.respond(status);
  const reopened = await f.reservations.otpStatus(scope, id);
  memory.reconcile(scope, reopened, now, memory.ticket(scope));
  assert.equal(getDisplay(reopened), true);
  assert.deepEqual(f.calls.map(({ method }) => method), ['POST', 'GET', 'GET']);

  f.respond({ error: { code: 'RESERVATION_STATE_CONFLICT' } }, 409);
  await assert.rejects(f.reservations.otpStatus(scope, id), { status: 409 });
  memory.discard(scope, id);
  assert.equal(getDisplay(reopened), false);
});

test('donor list supplies view filtering to the server for every page', async () => {
  const f = fixture();
  const reserved = { ...bundle, status: 'RESERVED' };
  const collected = { ...bundle, id: other, lifecycle: 'CLOSED', status: 'COMPLETED' };
  f.respond(page([reserved], 1, 0, 2));
  const active = await f.donations.list(scope, { view: 'active', limit: 1, offset: 0 });
  f.respond(page([{ ...reserved, id: site }], 1, 1, 2));
  const next = await f.donations.list(scope, { view: 'active', limit: 1, offset: 1 });
  f.respond(page([collected], 1, 0, 1));
  const history = await f.donations.list(scope, { view: 'history', limit: 1, offset: 0 });
  assert.deepEqual(f.calls.map(({ url }) => Object.fromEntries(new URL(url).searchParams)),
    [{ view: 'active', limit: '1', offset: '0' }, { view: 'active', limit: '1', offset: '1' },
      { view: 'history', limit: '1', offset: '0' }]);
  assert.deepEqual([active.total, next.total, history.total], [2, 2, 1]);
  assert.equal(donationStatus(active.items[0]), 'Awaiting pickup');
  assert.equal(donationStatus(next.items[0]), 'Awaiting pickup');
  assert.equal(donationStatus(history.items[0]), 'Completed');
  assert.equal(history.items[0].lifecycle, 'CLOSED');
});

test('donation display derives states from authoritative counters, lifecycle and expiry', () => {
  assert.equal(donationStatus({ ...donation, completed_servings: 3 }), 'Open');
  assert.equal(donationStatus({ ...donation, deadline_elapsed: true, reserved_servings: 5 }), 'Expired');
  assert.equal(donationStatus({ ...donation, lifecycle: 'EXPIRED' }), 'Expired');
  assert.equal(donationStatus({ ...donation, lifecycle: 'CANCELLED', deadline_elapsed: true }), 'Cancelled');
  assert.equal(donationStatus({ ...donation, lifecycle: 'CLOSED' }), 'Closed');
});

test('verification retains only scoped recovery identity and completed details reject private fields', async () => {
  const f = fixture();
  for (const invalid of ['000049\n', '１２３４５６', '00049', 49]) assert.equal(validPickupCode(invalid), false);
  f.respond({ id, lifecycle: 'COMPLETED', completed_at: prepared }, 200, { 'Idempotency-Replayed': 'true' });
  const receipt = await f.reservations.verifyOtp(scope, id, other, '000049', key,
    () => f.reservations.rememberOtpVerification(scope, id, { issuanceId: other, key }));
  assert.equal(receipt.replayed, true);
  assert.deepEqual(JSON.parse(f.calls.at(-1).body), { issuance_id: other, code: '000049' });
  assert.deepEqual(f.reservations.otpRecovery(scope, id), { issuanceId: other, key });
  assert.equal(f.reservations.otpRecovery({ ...scope }, id), undefined);
  f.reservations.clearOtpRecovery(scope, id, key);
  assert.equal(f.reservations.otpRecovery(scope, id), undefined);
  const row = { id, donation_id: other, items: bundleItems, organisation_name: 'Synthetic organisation',
    legacy_pickup: false, status: 'COMPLETED', expires_at: end, created_at: prepared, ended_at: prepared };
  f.respond({ ...row, pickup: null });
  assert.equal((await f.reservations.detail(scope, id)).status, 'COMPLETED');
  f.respond({ ...row, pickup: { label: 'Fictional', address: 'Fictional' } });
  await assert.rejects(f.reservations.detail(scope, id), malformed);
});

test('showcase posts an ordered item list and discovers only the safe listing projection', async () => {
  const f = fixture();
  f.respond({ id, lifecycle: 'OPEN', created_at: prepared }, 201, createHeaders('donations'));
  const input = { items: bundleItems, location_id: site, collection_deadline: end };
  await execute(f.donations.postFood(scope, input));
  assert.deepEqual(JSON.parse(f.calls[0].body), input);
  assert.equal(new URL(f.calls[0].url).pathname, '/api/v1/donations/synthetic');
  assert.equal(f.calls[0].headers.get('Idempotency-Key'), key);
  const row = {
    id, items: input.items, donor_display_name: 'Fictional donor', collection_deadline: input.collection_deadline,
    geography: { city_id: 'lake-city', area_id: 'lake-west', area_label: 'West Landing',
      marker: { latitude: 23.25, longitude: 77.35 }, distance_band: '0–5 km' },
  };
  const geographic = { city_id: 'lake-city', mode: 'nearby', origin: 'area', origin_area_id: 'lake-west', radius_km: 5 };
  f.respond(page([{ ...row, address_private: 'Fictional address', latitude: 0, safety: {} }], 1));
  assert.deepEqual((await f.donations.discover(scope, { ...geographic, limit: 1, category: 'COOKED_VEG' })).items, [row]);
  assert.equal(new URL(f.calls[1].url).searchParams.get('category'), 'COOKED_VEG');
  assert.equal(new URL(f.calls[1].url).searchParams.get('origin_area_id'), 'lake-west');
  f.respond({ ...row, items: [] });
  await assert.rejects(f.donations.discoverOne(scope, id, geographic), malformed);
  f.respond({ ...row, id: other });
  await assert.rejects(f.donations.discoverOne(scope, id, geographic), malformed);
  assert.equal(new URL(f.calls.at(-1).url).searchParams.get('radius_km'), '5');
  const photo = '/9j/';
  f.respond({ id, lifecycle: 'OPEN', created_at: prepared }, 201, createHeaders('donations'));
  await execute(f.donations.postFood(scope, input, photo));
  assert.deepEqual(JSON.parse(f.calls.at(-1).body), { ...input, photo_base64: photo });
  f.respond({ ...row, photo_base64: photo });
  assert.equal((await f.donations.discoverOne(scope, id, geographic)).photo_base64, photo);
});

test('owner reads handle whole donations with no serving fields and reject missing declared metadata', async () => {
  const f = fixture();
  const synthetic = bundle;
  f.respond(synthetic);
  const record = await f.donations.detail(scope, id);
  assert.deepEqual(record.items, bundleItems);
  assert.equal('total_servings' in record, false);
  f.respond(synthetic);
  await execute(f.donations.editFood(scope, id, { items: bundleItems }));
  assert.deepEqual(JSON.parse(f.calls[1].body), { items: bundleItems });
  f.respond({ ...synthetic, listing_kind: 'DECLARED' });
  await assert.rejects(f.donations.detail(scope, id), malformed);
});

for (const [resource, input, record, filter, editable] of [
  ['donations', donationInput, donation, { category: 'COOKED_VEG' }, { total_servings: 22 }],
  ['requests', requestInput, foodRequest, { urgency: 'HIGH' }, { capacity_servings: 13 }],
]) {
  test(`${resource} sends all five methods with scoped projections and immutable receipts`, async () => {
    const f = fixture();
    const client = f[resource];
    const create = client.create(scope, input);
    f.respond({ id, lifecycle: 'OPEN', created_at: prepared }, 201, createHeaders(resource));
    assert.equal('send' in create, false);
    const created = await execute(create);
    assert.deepEqual(created, { receipt: { id, lifecycle: 'OPEN', created_at: prepared }, replayed: false });
    assert.equal(Object.isFrozen(created.receipt), true);
    assert.deepEqual(JSON.parse(f.calls[0].body), input);
    if (resource === 'requests') assert.match(f.calls[0].body, /"max_distance_km":99999\.999/);

    f.respond(page([{ ...record, address_private: 'synthetic unprojected data' }], 1));
    const list = await client.list(scope, { limit: 1, lifecycle: 'OPEN', ...filter });
    assert.equal(list.total, 1);
    assert.equal('address_private' in list.items[0], false);
    if (resource === 'donations') assert.equal('handling_declaration' in list.items[0].safety, false);
    const url = new URL(f.calls[1].url);
    assert.deepEqual(Object.fromEntries(url.searchParams), {
      limit: '1', offset: '0', lifecycle: 'OPEN', ...filter,
    });
    f.respond(record);
    assert.equal((await client.detail(scope, id)).id, id);
    f.respond(resource === 'donations' ? { ...record, ...editable, available_servings: 22 } :
      { ...record, ...editable, remaining_capacity_servings: 13 });
    await execute(client.patch(scope, id, editable));
    assert.deepEqual(JSON.parse(f.calls[3].body), editable);

    f.respond({ id, lifecycle: 'CANCELLED', cancelled_at: prepared }, 200, { 'Idempotency-Replayed': 'true' });
    assert.equal((await execute(client.cancel(scope, id))).replayed, true);
    assert.equal(f.calls[4].body, '{}');
    assert.deepEqual(f.calls.map((call) => call.method), ['POST', 'GET', 'GET', 'PATCH', 'POST']);
    assert.deepEqual(f.calls.map((call) => new URL(call.url).pathname), [
      `/api/v1/${resource}`, `/api/v1/${resource}`, `/api/v1/${resource}/${id}`,
      `/api/v1/${resource}/${id}`, `/api/v1/${resource}/${id}/cancel`,
    ]);
    f.calls.forEach((call, index) => {
      assert.equal(call.headers.get('Authorization'), 'Bearer synthetic-token');
      assert.equal(call.headers.get('Accept'), 'application/json');
      assert.equal(call.headers.get('Content-Type'), [1, 2].includes(index) ? null : 'application/json');
      assert.equal(call.headers.get('Idempotency-Key'), [0, 4].includes(index) ? key : null);
      assert.equal(call.redirect, 'error');
      assert.equal(call.credentials, 'omit');
    });
  });

  test(`${resource} rejects bad statuses, missing headers, and mismatched receipt identities`, async () => {
    const f = fixture();
    const client = f[resource];
    const create = client.create(scope, input);
    for (const [status, headers] of [
      [200, createHeaders(resource)], [201, {}],
      [201, { ...createHeaders(resource), Location: `https://example.invalid/${id}` }],
      [201, { ...createHeaders(resource), Location: `/api/v1/${resource}/${other}` }],
      [201, { ...createHeaders(resource), 'Idempotency-Replayed': 'TRUE' }],
    ]) {
      f.respond({ id, lifecycle: 'OPEN', created_at: prepared }, status, headers);
      await rejectMalformed(create);
    }
    assert.ok(f.calls.every((call) => call.url.startsWith(scope.apiScope)));
    const cancel = client.cancel(scope, id);
    f.respond({ id: other, lifecycle: 'CANCELLED', cancelled_at: prepared }, 200, { 'Idempotency-Replayed': 'true' });
    await rejectMalformed(cancel);
    f.respond({ id, lifecycle: 'CANCELLED', cancelled_at: prepared });
    await rejectMalformed(cancel);
    assert.throws(() => client.patch(scope, id, { lifecycle: 'CANCELLED' }));
    assert.throws(() => client.detail(scope, '../../auth'));
  });

  test(`${resource} rejects foreign detail, invalid list scope, and inconsistent pagination`, async () => {
    const f = fixture();
    const client = f[resource];
    const field = resource === 'requests' ? 'recipient_org_id' : 'donor_org_id';
    f.respond({ ...record, id: other });
    await assert.rejects(client.detail(scope, id), malformed);
    f.respond({ ...record, [field]: other });
    await assert.rejects(client.detail(scope, id), malformed);
    f.respond(page([{ ...record, [field]: other }]));
    await assert.rejects(client.list(scope), malformed);
    f.respond(page([record], 20, 0, 10));
    await assert.rejects(client.list(scope), malformed);
    f.respond(page([record, record]));
    await assert.rejects(client.list(scope), malformed);
  });
}

test('location client uses only collection and synthetic creation and keeps private fields out of state', async () => {
  const f = fixture();
  f.respond(page([{ id, label: 'Shared label' }, { id: other, label: 'Shared label' }]));
  assert.deepEqual((await f.locations.list(scope)).items, [{ id, label: 'Shared label' }, { id: other, label: 'Shared label' }]);
  const create = f.locations.createSynthetic(scope, ' Synthetic site ');
  const body = { organisation_id: org, label: 'Synthetic site', address_private: 'Fictional location fixture', latitude: 0, longitude: 0 };
  f.respond({ id: site, ...body }, 201);
  assert.deepEqual(await execute(create), { id: site, label: 'Synthetic site' });
  assert.deepEqual(JSON.parse(f.calls[1].body), body);
  assert.equal(f.calls[1].headers.has('Idempotency-Key'), false);
  f.respond({ id: site, ...body, organisation_id: other }, 201);
  await rejectMalformed(create);
});

test('transport accepts existing body-only and empty-response decoders and sanitizes thrown errors', async () => {
  let response;
  const client = createApiClient(scope.apiScope, { fetcher: async () => response });
  response = Response.json({ status: 'ok' }, { headers: { 'x-fixture': 'visible' } });
  assert.equal(await client.request('/health', (body, meta) => meta.headers.get('x-fixture') + ':' + body.status), 'visible:ok');
  response = new Response(null, { status: 204 });
  assert.equal(await client.request('/auth/logout', (value) => value), undefined);
  response = Response.json({});
  await assert.rejects(client.request('/requests', () => { throw new Error('private fixture'); }), (error) =>
    error instanceof ApiError && error.kind === 'invalid-response' && !error.message.includes('private'));
});

test('sanitized error policy uses approved codes at their expected statuses', () => {
  assert.equal(supplyDemandError(new ApiError('http', 'raw fixture', 409, 'OPEN_REQUEST_CONFLICT')).action, 'refresh-locations');
  assert.equal(supplyDemandError(new ApiError('http', 'raw fixture', 503, 'OPEN_REQUEST_CONFLICT')).code, 'unknown');
  assert.equal(supplyDemandError(new ApiError('http', 'raw fixture', 409, 'ARBITRARY_CODE')).message, 'The action could not be confirmed.');
});
