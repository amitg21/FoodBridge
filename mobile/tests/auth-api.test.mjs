import assert from 'node:assert/strict';
import { test } from 'node:test';

import { createAuthApi } from '../services/auth-api.ts';
import { authMessage, credentialsFields, organisationMode, verificationLabels } from '../services/form-policy.ts';

const url = 'http://127.0.0.1:8000/api/v1';
const id = '11111111-1111-4111-8111-111111111111';
const account = { id, email: 'donor+test@example.invalid', display_name: 'Synthetic Donor', role: 'DONOR' };
const pair = { access_token: 'fixture.header.signature', refresh_token: 'A'.repeat(43), token_type: 'bearer', expires_in: 900 };
const organisation = { id, name: 'Synthetic Pantry', type: 'DONOR', verification_status: 'PENDING', verification_version: 0, verified_at: null };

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
  assert.ok(credentialsFields('not-email', 'short', true).email);
  assert.ok(credentialsFields('donor@example.invalid', 'short', true).password);
});
