import assert from 'node:assert/strict';
import { test } from 'node:test';

import { createAuthApi } from '../services/auth-api.ts';
import { authMessage, credentialsFields, organisationMode, verificationLabels } from '../services/form-policy.ts';
import { locationAssignment, review } from '../services/geography-contracts.ts';

const url = 'http://127.0.0.1:8000/api/v1';
const id = '11111111-1111-4111-8111-111111111111';
const account = { id, email: 'donor+test@example.invalid', display_name: 'Synthetic Donor', role: 'DONOR' };
const pair = { access_token: 'fixture.header.signature', refresh_token: 'A'.repeat(43), token_type: 'bearer', expires_in: 900 };
const organisation = { id, name: 'Synthetic Pantry', type: 'DONOR', verification_status: 'PENDING', verification_version: 0, verified_at: null };

test('real location writes need only a pin and discovery decodes the approved coarse marker', () => {
  const pin = { source: 'real', latitude: 23.256123, longitude: 77.412345 };
  const primary = { city_id: 'real', area_id: 'real-5662-12870', area_label: 'Approximate map area',
    marker: { latitude: 23.25, longitude: 77.41 } };
  assert.deepEqual(locationAssignment(pin), pin);
  assert.deepEqual(review({ review_state: 'APPROVED', verification_version: 2, primary }).primary, primary);
  assert.notEqual(primary.marker.longitude, pin.longitude);
});

test('administrator review reads only coarse queue data and sends versioned approval', async () => {
  const item = { id, name: organisation.name, type: 'RECIPIENT', verification_status: 'PENDING', verification_version: 1,
    submitted_at: '2026-12-12T12:00:00Z', primary: { city_id: 'lake-city', area_id: 'lake-west', area_label: 'West Landing' } };
  const approval = { action: 'APPROVE', reason: 'REVIEW_COMPLETED', expected_status: 'PENDING', expected_version: 1 };
  const api = createAuthApi(url, { development: true, fetcher: async (path, options) => {
    assert.equal(options.headers.get('Authorization'), `Bearer ${pair.access_token}`);
    if (path.endsWith('verification-queue?limit=20&offset=0')) {
      return Response.json({ items: [{ ...item, address_private: 'private fixture' }], next_offset: null });
    }
    assert.equal(path, `${url}/organisations/${id}/verify`);
    assert.equal(options.method, 'POST');
    assert.equal(options.headers.get('Idempotency-Key'), 'approval-fixture');
    assert.deepEqual(JSON.parse(options.body), approval);
    return Response.json({ id, verification_status: 'VERIFIED', verification_version: 2 });
  } });
  const page = await api.verificationQueue(pair.access_token);
  assert.deepEqual(page, { items: [item], nextOffset: null });
  assert.equal(await api.approveOrganisation(pair.access_token, page.items[0], 'approval-fixture'), id);
  const invalid = createAuthApi(url, { development: true, fetcher: async () => Response.json({ items: [], next_offset: 40 }) });
  await assert.rejects(invalid.verificationQueue(pair.access_token), { kind: 'invalid-response' });
  const donorQueue = createAuthApi(url, { development: true, fetcher: async () =>
    Response.json({ items: [{ ...item, type: 'DONOR' }], next_offset: null }) });
  await assert.rejects(donorQueue.verificationQueue(pair.access_token), { kind: 'invalid-response' });
});

test('registration and login send the exact backend fields and decode successful results', async () => {
  const registration = { email: account.email, display_name: account.display_name, password: 'synthetic password only', role: 'DONOR' };
  const login = { email: registration.email, password: registration.password };
  const calls = [];
  const api = createAuthApi(url, { development: true, fetcher: async (path, options) => {
    calls.push({ path, body: JSON.parse(options.body), authorization: options.headers.get('Authorization') });
    return Response.json(path.endsWith('/register') ? { ...account, unexpected: 'ignored' } : pair);
  } });
  assert.deepEqual(await api.register(registration), account);
  assert.deepEqual(await api.login(login), pair);
  assert.deepEqual(calls, [
    { path: url + '/auth/register', body: registration, authorization: null },
    { path: url + '/auth/login', body: login, authorization: null },
  ]);
});

test('logout accepts only an empty success and sends refresh token with bearer authorization', async () => {
  const api = createAuthApi(url, { development: true, fetcher: async (path, options) => {
    assert.equal(path, url + '/auth/logout');
    assert.equal(options.headers.get('Authorization'), 'Bearer ' + pair.access_token);
    assert.deepEqual(JSON.parse(options.body), { refresh_token: pair.refresh_token });
    return new Response(null, { status: 204 });
  } });
  assert.equal(await api.logout(pair.access_token, pair.refresh_token), undefined);
  const invalid = createAuthApi(url, { development: true, fetcher: async () => Response.json(null) });
  await assert.rejects(async () => invalid.logout(pair.access_token, pair.refresh_token), { kind: 'invalid-response' });
});

test('credentials never reach insecure non-loopback or release HTTP hosts', async () => {
  for (const [baseUrl, development] of [[url, false], ['http://192.168.1.10:8000/api/v1', true]]) {
    const api = createAuthApi(baseUrl, { development, fetcher: async () => assert.fail('unexpected HTTP request') });
    await assert.rejects(async () => api.login({ email: account.email, password: 'fixture' }), { kind: 'configuration' });
  }
  const api = createAuthApi('https://example.invalid/api/v1', { development: false, fetcher: async (_path, options) => {
    assert.equal(options.redirect, 'error');
    return Response.json(pair);
  } });
  assert.deepEqual(await api.login({ email: account.email, password: 'fixture' }), pair);
});

test('network timeout and malformed auth or membership bodies fail closed', async () => {
  const timed = createAuthApi(url, { development: true, timeoutMs: 15,
    fetcher: async () => new Response(new ReadableStream()) });
  await assert.rejects(timed.refresh(pair.refresh_token), { kind: 'timeout' });
  const malformed = createAuthApi(url, { development: true, fetcher: async () => Response.json({ ...pair, refresh_token: 'invalid' }) });
  await assert.rejects(malformed.refresh(pair.refresh_token), { kind: 'invalid-response' });
  await assert.rejects(malformed.ownOrganisation(pair.access_token), { kind: 'invalid-response' });
  const offline = createAuthApi(url, { development: true, fetcher: async () => { throw new TypeError('offline'); } });
  await assert.rejects(offline.currentUser(pair.access_token), { kind: 'network' });
});

test('auth, authorization, and conflict errors preserve status and safe error codes', async () => {
  for (const [status, code] of [[401, 'INVALID_CREDENTIALS'], [403, 'FORBIDDEN'], [409, 'EMAIL_CONFLICT']]) {
    const api = createAuthApi(url, { development: true, fetcher: async () => Response.json(
      { error: { code, message: 'server diagnostic fixture' } }, { status },
    ) });
    await assert.rejects(api.currentUser(pair.access_token), (error) => {
      assert.equal(error.status, status);
      assert.equal(error.code, code);
      assert.doesNotMatch(authMessage(error), /server diagnostic/);
      return true;
    });
  }
});

test('onboarding uses server membership and status and omits private location fields', async () => {
  let body = null;
  const calls = [];
  const api = createAuthApi(url, { development: true, fetcher: async (path, options) => {
    calls.push([path, options.method ?? 'GET', options.body && JSON.parse(options.body)]);
    return Response.json(body);
  } });
  assert.equal(organisationMode(account, await api.ownOrganisation(pair.access_token)), 'onboard');
  for (const [status, message] of Object.entries(verificationLabels)) {
    body = { organisation: { ...organisation, verification_status: status, address_private: 'private fixture' }, membership_role: 'OWNER' };
    const membership = await api.ownOrganisation(pair.access_token);
    assert.equal(organisationMode(account, membership), 'owner');
    assert.equal(organisationMode(account, { ...membership, membership_role: 'MEMBER' }), 'member');
    assert.equal(organisationMode({ ...account, role: 'RECIPIENT' }, membership), 'unavailable');
    assert.equal(membership.organisation.verification_status, status);
    assert.equal(membership.organisation.verification_version, 0);
    assert.ok(message.title);
    assert.equal('address_private' in membership.organisation, false);
  }
  assert.equal(organisationMode({ ...account, role: 'ADMIN' }, null), 'staff');
  body = organisation;
  await api.createOrganisation(pair.access_token, organisation.name, 'DONOR');
  await api.renameOrganisation(pair.access_token, id, organisation.name);
  assert.deepEqual(calls.slice(-2), [
    [url + '/organisations', 'POST', { name: organisation.name, type: 'DONOR' }],
    [url + '/organisations/' + id, 'PATCH', { name: organisation.name }],
  ]);
});

test('organisation decoding accepts pre-0004 profiles and validates a supplied version', async () => {
  const { verification_version, ...legacy } = organisation;
  let profile = legacy;
  const api = createAuthApi(url, { development: true, fetcher: async () => Response.json(profile) });
  assert.deepEqual(await api.createOrganisation(pair.access_token, legacy.name, 'DONOR'), legacy);
  for (const version of [null, -1, 1.5, '1', true, 0x100000000]) {
    profile = { ...legacy, verification_version: version };
    await assert.rejects(api.renameOrganisation(pair.access_token, id, legacy.name), { kind: 'invalid-response' });
  }
  profile = { ...legacy, verification_version };
  assert.deepEqual(await api.renameOrganisation(pair.access_token, id, legacy.name), organisation);
});

test('form policies protect credential formats and preserve significant whitespace in passwords', () => {
  assert.equal(credentialsFields('donor+test@example.invalid', 'synthetic password ', true).password, undefined);
  assert.equal(credentialsFields('donor@example.invalid', 'Demo123 ', true).password, undefined);
  assert.ok(credentialsFields('not-email', 'short', true).email);
  assert.equal(credentialsFields('donor@example.invalid', 'seven77', true).password,
    'Use 8-128 characters without control characters.');
});

test('real place search encodes the query and keeps only public result labels and points', async () => {
  const point = { latitude: 23.5, longitude: 77.6 };
  const search = createAuthApi(url, { development: true, fetcher: async (path) => {
    assert.equal(path, `${url}/geography/place-search?query=West%20Landing%20%26%20Lake%20City`);
    return Response.json([{ label: 'Test area', point, address: 'unretained provider field' }]);
  } });
  assert.deepEqual(await search.placeSearch(pair.access_token, 'West Landing & Lake City'), [{ label: 'Test area', point }]);
});
