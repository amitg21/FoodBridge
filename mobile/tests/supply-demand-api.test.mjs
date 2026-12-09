import assert from 'node:assert/strict';
import test from 'node:test';

import { ApiError, createApiClient } from '../services/api.ts';
import { createDonationsApi } from '../services/donations-api.ts';
import { createFoodRequestsApi } from '../services/food-requests-api.ts';
import { createLocationsApi } from '../services/locations-api.ts';
import { createReservationsApi } from '../services/reservations-api.ts';
import { createMutationController } from '../services/mutation-controller.ts';
import { createSupplyDemandTransport } from '../services/supply-demand-api.ts';
import { supplyDemandError } from '../services/supply-demand-errors.ts';
import { donation, donationInput, end, foodRequest, id, org, other, prepared, requestInput, scope, site } from './supply-demand-fixtures.mjs';

const key = 'synthetic-key';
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
    requests: createFoodRequestsApi(transport),
    locations: createLocationsApi(transport),
    reservations: createReservationsApi(transport),
  };
}

test('pickup clients submit keyed mutations and only decode precise details from an active detail', async () => {
  const f = fixture();
  const row = { id, donation_id: other, food_name: 'Fictional lunch', organisation_name: 'Synthetic organisation',
    servings: 3, status: 'ACTIVE', expires_at: end, created_at: prepared, ended_at: null };
  const pickup = { label: 'Fictional library', address: 'Fictional entrance' };
  f.respond({ id, lifecycle: 'ACTIVE', created_at: prepared, pickup }, 201, createHeaders('reservations'));
  const { receipt, replayed } = await execute(f.reservations.reserve(scope, other, 3));
  assert.deepEqual(receipt, { id, lifecycle: 'ACTIVE', created_at: prepared });
  assert.equal(replayed, false);
  assert.equal(f.calls[0].headers.get('Idempotency-Key'), key);
  assert.deepEqual(JSON.parse(f.calls[0].body), { donation_id: other, servings: 3 });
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

test('showcase posts exactly five fields and discovers only the safe listing projection', async () => {
  const f = fixture();
  f.respond({ id, lifecycle: 'OPEN', created_at: prepared }, 201, createHeaders('donations'));
  const { safety: _declaration, preparation_at: _preparation, ...input } = donationInput;
  await execute(f.donations.postFood(scope, input));
  assert.deepEqual(JSON.parse(f.calls[0].body), input);
  assert.equal(new URL(f.calls[0].url).pathname, '/api/v1/donations/synthetic');
  assert.equal(f.calls[0].headers.get('Idempotency-Key'), key);
  const row = {
    id, food_name: input.food_name, category: input.category, donor_display_name: 'Fictional donor',
    available_servings: input.total_servings, collection_deadline: input.collection_deadline,
  };
  f.respond(page([{ ...row, address_private: 'Fictional address', latitude: 0, safety: {} }], 1));
  assert.deepEqual((await f.donations.discover(scope, { limit: 1, category: row.category })).items, [row]);
  assert.equal(new URL(f.calls[1].url).searchParams.get('category'), row.category);
  f.respond({ ...row, available_servings: 0 });
  await assert.rejects(f.donations.discoverOne(scope, id), malformed);
  f.respond({ ...row, id: other });
  await assert.rejects(f.donations.discoverOne(scope, id), malformed);
});

test('owner reads represent absent synthetic metadata and reject missing declared metadata', async () => {
  const f = fixture();
  const synthetic = { ...donation, listing_kind: 'SYNTHETIC', preparation_at: null, safety: null };
  f.respond(synthetic);
  assert.equal((await f.donations.detail(scope, id)).safety, null);
  f.respond(synthetic);
  await execute(f.donations.editFood(scope, id, { food_name: synthetic.food_name }));
  assert.deepEqual(JSON.parse(f.calls[1].body), { food_name: synthetic.food_name });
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
