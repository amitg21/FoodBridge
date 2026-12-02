import assert from 'node:assert/strict';
import { test } from 'node:test';

import { ApiError } from '../services/api.ts';
import { createSession, navigationAccess } from '../services/session.ts';

const account = { id: 'synthetic-id', role: 'DONOR', email: 'synthetic@example.invalid', display_name: 'Synthetic User' };
const pair = (letter) => ({ access_token: 'access-' + letter, refresh_token: letter.repeat(43), token_type: 'bearer', expires_in: 900 });
const credentials = { email: account.email, password: 'synthetic password only' };
const unauthorized = () => new ApiError('http', 'Invalid credentials fixture', 401);

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((pass, fail) => { resolve = pass; reject = fail; });
  return { promise, resolve, reject };
}

function fixture(token = null) {
  const calls = [];
  let stored = token;
  const storage = {
    read: async () => stored,
    write: async (value) => { calls.push(['write', value]); stored = value; },
    clear: async () => { calls.push(['clear']); stored = null; },
  };
  const api = {
    login: async () => pair('A'),
    currentUser: async () => account,
    refresh: async (value) => { calls.push(['refresh', value]); return pair('B'); },
    logout: async (access, refresh) => { calls.push(['logout', access, refresh]); },
  };
  return { calls, storage, api, session: createSession(api, storage), stored: () => stored };
}

test('restoration protects both route groups until refresh, account lookup, and persistence complete', async () => {
  const { api, session, calls, stored } = fixture(pair('A').refresh_token);
  const profile = deferred();
  const started = deferred();
  api.currentUser = async (access) => { assert.equal(access, 'access-B'); started.resolve(); return profile.promise; };
  assert.deepEqual(navigationAccess(session.getSnapshot()), { auth: false, app: false });
  const restore = session.restore();
  assert.equal(session.restore(), restore);
  await started.promise;
  assert.equal(stored(), null);
  assert.deepEqual(navigationAccess(session.getSnapshot()), { auth: false, app: false });
  profile.resolve(account);
  await restore;
  assert.deepEqual(navigationAccess(session.getSnapshot()), { auth: false, app: true });
  assert.deepEqual(session.getSnapshot(), { status: 'signed-in', account });
  assert.deepEqual(calls, [['clear'], ['refresh', pair('A').refresh_token], ['write', pair('B').refresh_token]]);
  assert.doesNotMatch(JSON.stringify(session.getSnapshot()), /access-|refresh_token|password/);
});

test('missing, invalid, expired, and inaccessible credentials leave protected routes unavailable', async () => {
  for (const kind of ['missing', 'invalid', 'expired', 'read error']) {
    const { api, storage, session, calls, stored } = fixture(kind === 'missing' ? null : kind === 'invalid' ? 'bad' : pair('A').refresh_token);
    if (kind === 'expired') api.refresh = async () => { throw unauthorized(); };
    if (kind === 'read error') storage.read = async () => { throw new Error('native diagnostic fixture'); };
    await session.restore();
    assert.deepEqual(navigationAccess(session.getSnapshot()), { auth: true, app: false });
    assert.equal(stored(), null);
    assert.equal(calls.filter(([action]) => action === 'write').length, 0);
    assert.doesNotMatch(JSON.stringify(session.getSnapshot()), /native diagnostic/);
  }
});

test('rotation is single-flight and waiting requests wait for the SecureStore write', async () => {
  const { api, storage, session, calls, stored } = fixture();
  await session.login(credentials);
  const writing = deferred();
  const release = deferred();
  const write = storage.write;
  storage.write = async (value) => { writing.resolve(); await release.promise; await write(value); };
  const used = [];
  const send = async (access) => {
    used.push(access);
    if (access === 'access-A') throw unauthorized();
    assert.equal(stored(), pair('B').refresh_token);
    return access;
  };
  const requests = [session.authorized(send), session.authorized(send)];
  await writing.promise;
  requests.push(session.authorized(send));
  assert.equal(stored(), null);
  assert.deepEqual(used, ['access-A', 'access-A']);
  release.resolve();
  assert.deepEqual(await Promise.all(requests), Array(3).fill('access-B'));
  assert.equal(calls.filter(([action]) => action === 'refresh').length, 1);
  assert.equal(JSON.stringify(calls).includes(credentials.password), false);
  assert.equal(typeof api.refresh, 'function');
});

test('rotation updates the signed-in profile before waiting requests resume', async () => {
  const { api, session, stored } = fixture();
  await session.login(credentials);
  const updated = { ...account, role: 'RECIPIENT', display_name: 'Updated Synthetic User' };
  api.currentUser = async (access) => {
    assert.equal(access, 'access-B');
    assert.equal(stored(), null);
    return updated;
  };

  await session.authorized(async (access) => {
    if (access === 'access-A') throw unauthorized();
    assert.deepEqual(session.getSnapshot(), { status: 'signed-in', account: updated });
    assert.equal(stored(), pair('B').refresh_token);
  });
});

test('rotation ends the session if the replacement access token resolves to a different account', async () => {
  const { api, session, calls, stored } = fixture();
  await session.login(credentials);
  api.currentUser = async () => ({ ...account, id: 'different-synthetic-id' });

  await assert.rejects(session.authorized(async (access) => {
    assert.equal(access, 'access-A');
    throw unauthorized();
  }), /session ended/i);

  assert.equal(stored(), null);
  assert.equal(session.getSnapshot().status, 'signed-out');
  assert.deepEqual(calls.filter(([action]) => action === 'write'), [['write', pair('A').refresh_token]]);
  assert.ok(calls.some(([action, access]) => action === 'logout' && access === 'access-B'));
});

test('a queued request rejected with the replacement token never starts a second rotation', async () => {
  const { api, session, calls, stored } = fixture();
  await session.login(credentials);
  const refreshing = deferred();
  const replacement = deferred();
  const finishOriginal = deferred();
  api.refresh = async (value) => {
    calls.push(['refresh', value]);
    refreshing.resolve();
    return replacement.promise;
  };
  const original = assert.rejects(session.authorized(async (access) => {
    if (access === 'access-A') throw unauthorized();
    return finishOriginal.promise;
  }), /session ended/i);
  await refreshing.promise;
  const queued = assert.rejects(session.authorized(async (access) => {
    assert.equal(access, 'access-B');
    throw unauthorized();
  }), { status: 401 });
  replacement.resolve(pair('B'));
  await queued;
  finishOriginal.resolve();
  await original;

  assert.equal(calls.filter(([action]) => action === 'refresh').length, 1);
  assert.equal(session.getSnapshot().status, 'signed-out');
  assert.equal(stored(), null);
});

test('logout during the refreshed profile lookup discards the replacement token', async () => {
  const { api, session, calls, stored } = fixture();
  await session.login(credentials);
  const checkingProfile = deferred();
  const profile = deferred();
  api.currentUser = async () => {
    checkingProfile.resolve();
    return profile.promise;
  };
  const request = assert.rejects(session.authorized(async (access) => {
    assert.equal(access, 'access-A');
    throw unauthorized();
  }), /session ended/i);
  await checkingProfile.promise;
  await session.logout();
  profile.resolve(account);
  await request;

  assert.equal(session.getSnapshot().status, 'signed-out');
  assert.equal(stored(), null);
  assert.deepEqual(calls.filter(([action]) => action === 'write'), [['write', pair('A').refresh_token]]);
  assert.ok(calls.some(([action, access]) => action === 'logout' && access === 'access-B'));
});

test('a timeout during rotation ends the session and the previous refresh token is never retried', async () => {
  const { api, session, calls, stored } = fixture();
  await session.login(credentials);
  api.refresh = async (value) => {
    calls.push(['refresh', value]);
    assert.equal(stored(), null);
    throw new ApiError('timeout', 'ambiguous fixture');
  };
  await assert.rejects(session.authorized(async () => { throw unauthorized(); }), /renewal could not be confirmed/);
  await assert.rejects(session.authorized(async () => assert.fail('request after sign-out')));
  assert.equal(calls.filter(([action]) => action === 'refresh').length, 1);
  assert.equal(stored(), null);
});

test('a storage write failure after the server rotates revokes the successor and clears local state', async () => {
  const { storage, session, calls, stored } = fixture();
  await session.login(credentials);
  storage.write = async () => { throw new Error('native diagnostic fixture'); };
  await assert.rejects(session.authorized(async () => { throw unauthorized(); }), /Secure storage/);
  assert.deepEqual(calls.at(-1), ['clear']);
  assert.ok(calls.some(([action, access]) => action === 'logout' && access === 'access-B'));
  assert.equal(stored(), null);
});

test('logout and subsequent login prevent a late refresh from resurrecting the old session', async () => {
  const { api, session, calls, stored } = fixture();
  await session.login(credentials);
  const pending = deferred();
  const started = deferred();
  api.refresh = async () => { started.resolve(); return pending.promise; };
  const oldRequest = assert.rejects(session.authorized(async () => { throw unauthorized(); }), /session ended/i);
  await started.promise;
  await session.logout();
  assert.equal(stored(), null);
  assert.deepEqual(navigationAccess(session.getSnapshot()), { auth: true, app: false });
  api.login = async () => pair('C');
  await session.login(credentials);
  pending.resolve(pair('B'));
  await oldRequest;
  assert.equal(stored(), pair('C').refresh_token);
  assert.equal(await session.authorized(async (access) => access), 'access-C');
  assert.ok(calls.some(([action, access]) => action === 'logout' && access === 'access-B'));
});

test('authorization failures do not rotate and a second 401 ends the session without a loop', async () => {
  const { session, calls } = fixture();
  await session.login(credentials);
  await assert.rejects(session.authorized(async () => { throw new ApiError('http', 'denied', 403); }), { status: 403 });
  assert.equal(calls.filter(([action]) => action === 'refresh').length, 0);
  await assert.rejects(session.authorized(async () => { throw unauthorized(); }), { status: 401 });
  assert.equal(calls.filter(([action]) => action === 'refresh').length, 1);
  assert.equal(session.getSnapshot().status, 'signed-out');
});

test('logout announces storage deletion failure and removes in-memory authorization immediately', async () => {
  const { storage, session } = fixture();
  await session.login(credentials);
  storage.clear = async () => { throw new Error('native failure'); };
  await session.logout();
  assert.match(session.getSnapshot().notice, /could not be cleared/);
  await assert.rejects(session.authorized(async () => assert.fail('protected request after logout')));
});
