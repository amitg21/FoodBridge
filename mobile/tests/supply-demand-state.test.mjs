import assert from 'node:assert/strict';
import test from 'node:test';

import { ApiError } from '../services/api.ts';
import { createDonorOtpMemory } from '../services/donor-otp-memory.ts';
import { createMutationController, mutationIntent } from '../services/mutation-controller.ts';
import { createScopedPages, createScopedQuery } from '../services/scoped-query.ts';
import { createSession } from '../services/session.ts';
import { canChangeResource, supplyDemandAccess } from '../services/supply-demand-access.ts';
import { createOrganisationScope } from '../services/supply-demand-session.ts';
import { account, deferred, donation, end, foodRequest, id, membership, now, org, other, scope, site } from './supply-demand-fixtures.mjs';

const network = () => new ApiError('network', 'private fixture');
const denied = () => new ApiError('http', 'private fixture', 403, 'FORBIDDEN');
const missing = () => new ApiError('http', 'private fixture', 404, 'NOT_FOUND');

function scopeHarness() {
  let current = scope;
  const listeners = new Set();
  return {
    isCurrent: (candidate) => current === candidate,
    subscribeInvalidation: (listener) => { listeners.add(listener); return () => listeners.delete(listener); },
    change(next) { current = next; for (const listener of listeners) listener(); },
  };
}

function sessionHarness(owner = account()) {
  let snapshot = { status: 'signed-in', account: owner };
  const listeners = new Set();
  return {
    getSnapshot: () => snapshot,
    subscribe: (listener) => { listeners.add(listener); return () => listeners.delete(listener); },
    authorized: (dispatch) => dispatch('synthetic-token'),
    publish(next) { snapshot = next; for (const listener of listeners) listener(); },
  };
}

test('Home can refresh after a handover and clears stale totals when its scope changes', async () => {
  const manager = scopeHarness();
  const query = createScopedQuery(manager, null);
  const before = { completed_servings: 0, confirmed_pickups: 0 };
  const after = { completed_servings: 3, confirmed_pickups: 1 };
  await query.load(scope, 'home', async () => before);
  await query.load(scope, 'home', async () => { throw network(); });
  assert.deepEqual(query.getSnapshot().data, before);
  assert.equal(query.getSnapshot().readOnly, true);
  await query.load(scope, 'home', async () => after);
  assert.deepEqual(query.getSnapshot().data, after);
  assert.equal(query.getSnapshot().readOnly, false);
  const pending = deferred();
  const oldRead = query.load(scope, 'home', () => pending.promise);
  const next = { ...scope, accountId: site, epoch: 1 };
  manager.change(next);
  await query.load(next, 'home', async () => before);
  pending.resolve(after);
  await oldRead;
  assert.deepEqual(query.getSnapshot().data, before);
  await query.load(next, 'home', async () => { throw denied(); });
  assert.equal(query.getSnapshot().data, null);
  query.dispose();
});

test('backgrounding and uncertain connectivity hide the OTP until fresh status confirms the original receipt', async (t) => {
  const session = sessionHarness();
  let fail = false;
  const manager = createOrganisationScope(session, scope.apiScope, async () => {
    if (fail) throw network();
    return membership();
  });
  const memory = createDonorOtpMemory(manager.isCurrent);
  const detach = [manager.connect(), manager.subscribeInvalidation(memory.hide), manager.subscribeAccessChange(memory.hide)];
  t.after(() => { memory.clear(); for (const release of detach) release(); });
  const { scope: donor } = await manager.refresh();
  const receipt = { issuance_id: other, expires_at: end, code: '000049' };
  const status = { id, issuance_id: other, expires_at: end, state: 'CURRENT', attempt_limit_until: null };
  const now = Date.parse(end) - 30_000;
  memory.setForeground(true);
  const beforeBackground = memory.ticket(donor);
  memory.remember(donor, status, receipt, now, beforeBackground);
  assert.equal(memory.get(donor, id)?.issuance_id, other);
  memory.setForeground(false);
  assert.equal(memory.get(donor, id), undefined);
  memory.setForeground(true);
  memory.remember(donor, status, receipt, now, beforeBackground);
  memory.reconcile(donor, status, now, beforeBackground);
  assert.equal(memory.get(donor, id), undefined);
  memory.reconcile(donor, status, now, memory.ticket(donor));
  assert.equal(memory.get(donor, id), receipt);

  const beforeFailure = memory.ticket(donor);
  fail = true;
  await assert.rejects(manager.refresh(), { kind: 'network' });
  assert.equal(memory.get(donor, id), undefined);
  fail = false;
  await manager.refresh();
  memory.reconcile(donor, status, now, beforeFailure);
  assert.equal(memory.get(donor, id), undefined);
  memory.reconcile(donor, status, now, memory.ticket(donor));
  assert.equal(memory.get(donor, id), receipt);
});

test('the original account can revalidate its own OTP after switching, and confirmed access loss removes it', async (t) => {
  const original = account();
  const alternate = { ...original, id: site };
  const session = sessionHarness(original);
  let verification = 'VERIFIED';
  const manager = createOrganisationScope(session, scope.apiScope, async () => membership('DONOR', 'OWNER', verification));
  const memory = createDonorOtpMemory(manager.isCurrent);
  const detach = [manager.connect(), manager.subscribeInvalidation(memory.hide), manager.subscribeAccessChange(memory.hide),
    manager.subscribeMembership((accountId, confirmed) => memory.retainOrganisation(
      accountId, confirmed?.organisation.verification_status === 'VERIFIED' ? confirmed.organisation.id : undefined,
    ))];
  t.after(() => { memory.clear(); for (const release of detach) release(); });
  const { scope: donor } = await manager.refresh();
  const receipt = { issuance_id: other, expires_at: end, code: '000049' };
  const status = { id, issuance_id: other, expires_at: end, state: 'CURRENT', attempt_limit_until: null };
  const now = Date.parse(end) - 30_000;
  memory.setForeground(true);
  const beforeSwitch = memory.ticket(donor);
  memory.remember(donor, status, receipt, now, beforeSwitch);
  session.publish({ status: 'signed-out' });
  assert.equal(memory.get(donor, id), undefined);
  session.publish({ status: 'signed-in', account: alternate });
  const { scope: switched } = await manager.refresh();
  memory.remember(donor, status, receipt, now, beforeSwitch);
  memory.reconcile(switched, status, now, memory.ticket(switched));
  assert.equal(memory.get(donor, id), undefined);
  assert.equal(memory.get(switched, id), undefined);

  const alternateStatus = { ...status, issuance_id: site };
  memory.remember(switched, alternateStatus, { ...receipt, issuance_id: site }, now, memory.ticket(switched));
  session.publish({ status: 'signed-in', account: original });
  const { scope: returned } = await manager.refresh();
  assert.notEqual(returned, donor);
  assert.equal(memory.get(returned, id), undefined);
  memory.reconcile(returned, status, now, beforeSwitch);
  assert.equal(memory.get(returned, id), undefined);
  memory.reconcile(returned, status, now, memory.ticket(returned));
  assert.equal(memory.get(returned, id), receipt);
  assert.equal(memory.get(switched, id), undefined);

  verification = 'SUSPENDED';
  await manager.refresh();
  assert.equal(memory.get(returned, id), undefined);
  verification = 'VERIFIED';
  await manager.refresh();
  memory.reconcile(returned, status, now, memory.ticket(returned));
  assert.equal(memory.get(returned, id), undefined);
  session.publish({ status: 'signed-in', account: alternate });
  const { scope: alternateReturned } = await manager.refresh();
  memory.reconcile(alternateReturned, alternateStatus, now, memory.ticket(alternateReturned));
  assert.equal(memory.get(alternateReturned, id)?.issuance_id, site);
});

test('expired, superseded and invalidated OTPs are removed on revalidation', (t) => {
  const memory = createDonorOtpMemory((candidate) => candidate === scope);
  t.after(memory.clear);
  memory.setForeground(true);
  const receipt = { issuance_id: other, expires_at: end, code: '000049' };
  const status = { id, issuance_id: other, expires_at: end, state: 'CURRENT', attempt_limit_until: null };
  const now = Date.parse(end) - 30_000;
  for (const update of [{ issuance_id: site }, { state: 'INVALIDATED' }, { state: 'EXPIRED' }]) {
    memory.remember(scope, status, receipt, now, memory.ticket(scope));
    memory.reconcile(scope, { ...status, ...update }, now, memory.ticket(scope));
    assert.equal(memory.get(scope, id), undefined);
  }
  memory.remember(scope, status, receipt, now, memory.ticket(scope));
  memory.reconcile(scope, status, Date.parse(end), memory.ticket(scope));
  memory.reconcile(scope, status, now, memory.ticket(scope));
  assert.equal(memory.get(scope, id), undefined);
});

for (const role of ['DONOR', 'RECIPIENT']) {
  test(`${role} access separates member reads, owner writes and pending location creation`, () => {
    for (const status of ['PENDING', 'VERIFIED', 'REJECTED', 'SUSPENDED']) {
      const owner = supplyDemandAccess(account(role), membership(role, 'OWNER', status), true);
      const member = supplyDemandAccess(account(role), membership(role, 'MEMBER', status), true);
      const read = role === 'DONOR' ? 'canReadDonations' : 'canReadRequests';
      const write = role === 'DONOR' ? 'canWriteDonations' : 'canWriteRequests';
      assert.equal(owner[read], true);
      assert.equal(member[read], true);
      assert.equal(owner[write], status === 'VERIFIED' || (role === 'DONOR' && status === 'PENDING'));
      assert.equal(member.canDiscoverRecipients, role === 'DONOR' && ['PENDING', 'VERIFIED'].includes(status));
      assert.equal(member[write], false);
      assert.equal(owner.canCreateLocation, ['PENDING', 'VERIFIED'].includes(status));
      assert.equal(member.canCreateLocation, false);
    }
    assert.equal(supplyDemandAccess(account(role), null, true).canOnboard, true);
    assert.equal(supplyDemandAccess(account(role), membership(role === 'DONOR' ? 'RECIPIENT' : 'DONOR'), true).canReadLocations, false);
    assert.equal(supplyDemandAccess(account(role), membership(role), false).canCreateLocation, false);
  });
}

test('mobile workflow access excludes administrators, collectors and signed-out sessions', () => {
  for (const actor of [account('ADMIN'), account('COLLECTOR'), null]) {
    assert.ok(Object.values(supplyDemandAccess(actor, membership(), true)).every((value) => !value));
  }
});

test('edit or cancel requires current scope, zero counters and an OPEN unelapsed resource', () => {
  const donor = supplyDemandAccess(account(), membership(), true);
  assert.equal(canChangeResource(donor, org, donation, true, now), true);
  assert.equal(canChangeResource(donor, other, donation, true, now), false);
  assert.equal(canChangeResource(donor, org, donation, false, now), false);
  assert.equal(canChangeResource(donor, org, donation, true, new Date('2035-01-03')), false);
  for (const change of [{ lifecycle: 'CLOSED' }, { deadline_elapsed: true }, { reserved_servings: 1 }, { completed_servings: 1 }]) {
    assert.equal(canChangeResource(donor, org, { ...donation, ...change }, true, now), false);
  }
  const recipient = supplyDemandAccess(account('RECIPIENT'), membership('RECIPIENT'), true);
  assert.equal(canChangeResource(recipient, org, { ...foodRequest, availability_not_started: true }, true, now), true);
  assert.equal(canChangeResource(recipient, org, foodRequest, true, new Date('2035-01-02T09:00:00.655Z')), false);
});

test('one scoped query rejects late results after supersession, scope change or disposal', async () => {
  const session = scopeHarness();
  const query = createScopedQuery(session, null);
  const old = deferred();
  const first = query.load(scope, id, () => old.promise);
  await query.load(scope, site, async () => 'recent');
  old.resolve('outdated');
  await first;
  assert.equal(query.getSnapshot().data, 'recent');
  const switched = deferred();
  const pending = query.load(scope, site, () => switched.promise);
  session.change({ ...scope, apiScope: 'different' });
  switched.resolve('private');
  await pending;
  assert.equal(query.getSnapshot().data, null);
  session.change(scope);
  const disposed = deferred();
  const final = query.load(scope, site, () => disposed.promise);
  query.dispose();
  disposed.reject(network());
  await final;
  assert.equal(query.getSnapshot().data, null);
});

test('page controllers deduplicate UUIDs, use server totals, and reset offsets on refresh and filter changes', async () => {
  const pages = createScopedPages(scopeHarness(), 2);
  const calls = [];
  const a = { id };
  const b = { id: other };
  const c = { id: site };
  const read = async (limit, offset) => {
    calls.push(offset);
    return { items: offset === 0 ? [a, b] : [b, c], offset, limit, total: 7 };
  };
  await pages.load(scope, 'OPEN', read);
  assert.equal(pages.getSnapshot(), pages.getSnapshot());
  await pages.loadMore();
  assert.deepEqual(pages.getSnapshot().items, [a, b, c]);
  assert.equal(pages.getSnapshot().total, 7);
  assert.equal(pages.getSnapshot().nextOffset, 4);
  await pages.refresh();
  await pages.load(scope, 'CANCELLED', read);
  assert.deepEqual(calls, [0, 2, 0, 0]);
  assert.deepEqual(pages.getSnapshot().items, [a, b]);
});

test('pagination stops at the supported offset and exposes loading and empty states', async () => {
  const pages = createScopedPages(scopeHarness(), 100);
  const calls = [];
  const first = deferred();
  const load = pages.load(scope, 'all', (limit, offset) => {
    calls.push(offset);
    const page = { limit, offset, total: 20000, items: Array.from({ length: 100 }, (_, n) => ({ id: String(n + offset) })) };
    return offset ? Promise.resolve(page) : first.promise;
  });
  assert.equal(pages.getSnapshot().status, 'loading');
  first.resolve({ limit: 100, offset: 0, total: 20000, items: Array.from({ length: 100 }, (_, n) => ({ id: String(n) })) });
  await load;
  for (let index = 0; index < 102; index += 1) await pages.loadMore();
  assert.equal(calls.at(-1), 10000);
  assert.equal(pages.getSnapshot().nextOffset, null);
  await pages.load(scope, 'empty', async () => ({ items: [], limit: 100, offset: 0, total: 0 }));
  assert.equal(pages.getSnapshot().status, 'empty');
});

test('a stale scope cannot replace the current page reader', async () => {
  const session = scopeHarness();
  const pages = createScopedPages(session, 1);
  const replacement = { ...scope, accountId: site };
  session.change(replacement);
  const calls = [];
  await pages.load(replacement, 'current', async (limit, offset) => {
    calls.push(offset);
    return { limit, offset, total: 2, items: [{ id: offset === 0 ? id : other }] };
  });
  await pages.load(scope, 'stale', async () => assert.fail('stale reader dispatched'));
  await pages.loadMore();
  assert.deepEqual(calls, [0, 1]);
  assert.deepEqual(pages.getSnapshot().items.map((item) => item.id), [id, other]);
});

test('transport failures retain same-scope stale reads and permission failures clear data', async () => {
  const query = createScopedQuery(scopeHarness(), null);
  await query.load(scope, id, async () => donation);
  await query.load(scope, id, async () => { throw network(); });
  assert.equal(query.getSnapshot().status, 'stale');
  assert.equal(query.getSnapshot().readOnly, true);
  assert.equal(query.getSnapshot().data, donation);
  for (const rejection of [denied, missing]) {
    await query.load(scope, id, async () => { throw rejection(); });
    assert.equal(query.getSnapshot().status, 'error');
    assert.equal(query.getSnapshot().data, null);
  }
});

test('organisation refresh preserves the current scope and rejects old identities', async () => {
  const session = sessionHarness();
  let answer = async () => membership();
  const manager = createOrganisationScope(session, scope.apiScope, () => answer());
  const detach = manager.connect();
  const first = (await manager.refresh()).scope;
  assert.equal((await manager.refresh()).scope, first);
  const old = deferred();
  answer = () => old.promise;
  const pending = manager.refresh();
  session.publish({ status: 'signed-out' });
  session.publish({ status: 'signed-in', account: { ...account(), id: site } });
  answer = async () => membership();
  const replacement = (await manager.refresh()).scope;
  old.resolve(membership());
  await assert.rejects(pending, { name: 'Error' });
  assert.equal(replacement.accountId, site);
  await assert.rejects(manager.authorized(first, () => assert.fail('stale dispatch')));
  answer = async () => membership('DONOR', 'OWNER', 'VERIFIED', other);
  assert.notEqual((await manager.refresh()).scope, replacement);
  detach();
  assert.equal(manager.current(), null);
});

test('stale membership prevents dispatch and a same-membership refresh preserves the operation scope', async () => {
  const session = sessionHarness();
  let answer = async () => membership();
  const manager = createOrganisationScope(session, scope.apiScope, () => answer());
  const detach = manager.connect();
  const current = (await manager.refresh()).scope;
  answer = async () => { throw network(); };
  await assert.rejects(manager.refresh());
  await assert.rejects(manager.authorized(current, () => assert.fail('stale dispatch'), 'donations'), { status: 403 });
  answer = async () => membership();
  assert.equal((await manager.refresh()).scope, current);
  assert.equal(await manager.authorized(current, async () => 1, 'donations'), 1);
  detach();
});

const key = 'synthetic-injected-key';
const transient = [
  network, () => new ApiError('timeout', 'fixture'), () => new ApiError('invalid-response', 'fixture'),
  () => new ApiError('http', 'fixture', 503, 'DEPENDENCY_UNAVAILABLE'),
];
function intent(send, { body = '{"total_servings":20}', kind = 'create', workflow = 'donations', owner = scope } = {}) {
  return mutationIntent(owner, workflow, kind, `/${workflow}`, body, send);
}

test('same-organisation role loss blocks writes without forgetting an ambiguous operation', async () => {
  const session = sessionHarness();
  let role = 'OWNER';
  const manager = createOrganisationScope(session, scope.apiScope, async () => membership('DONOR', role));
  const detach = manager.connect();
  const current = (await manager.refresh()).scope;
  const mutations = createMutationController(manager, () => key);
  const calls = [];
  const submit = intent((body, operationKey) => manager.authorized(current, async () => {
    calls.push([body, operationKey]);
    if (calls.length === 1) throw network();
    return id;
  }, 'donations'), { owner: current });
  assert.equal((await mutations.submit(submit)).status, 'ambiguous');
  role = 'MEMBER';
  assert.equal((await manager.refresh()).scope, current);
  await assert.rejects(manager.authorized(current, () => assert.fail('member write'), 'donations'), { status: 403 });
  assert.equal(mutations.pendingIntent('donations', current), submit);
  assert.equal((await mutations.submit(submit)).status, 'blocked');
  role = 'OWNER';
  await manager.refresh();
  assert.equal((await mutations.retry(submit)).status, 'succeeded');
  assert.deepEqual(calls, [[submit.body, key], [submit.body, key]]);
  detach();
});

test('locks an intent synchronously before asynchronous generation and fails closed without a provider', async () => {
  const gate = deferred();
  let dispatches = 0;
  const submit = intent(async () => ++dispatches);
  const unavailable = createMutationController(scopeHarness());
  assert.equal((await unavailable.submit(submit)).status, 'rejected');
  const broken = createMutationController(scopeHarness(), async () => { throw new Error('fixture'); });
  assert.equal((await broken.submit(submit)).status, 'rejected');
  assert.equal(dispatches, 0);
  const mutations = createMutationController(scopeHarness(), () => gate.promise);
  const inFlight = mutations.submit(submit);
  assert.equal((await mutations.submit(submit)).status, 'blocked');
  assert.equal(dispatches, 0);
  gate.resolve(key);
  assert.equal((await inFlight).status, 'succeeded');
  assert.equal(dispatches, 1);
});

for (const failure of transient) {
  test(`ambiguous ${failure().kind} retains the original intent and same key through explicit retry`, async () => {
    const calls = [];
    let generated = 0;
    const mutations = createMutationController(scopeHarness(), () => { generated += 1; return key; });
    const submit = intent(async (body, value) => {
      calls.push([body, value]);
      if (calls.length === 1) throw failure();
      return id;
    });
    assert.equal((await mutations.submit(submit)).status, 'ambiguous');
    const next = intent(async () => assert.fail(), { body: '{"total_servings":22}' });
    assert.equal((await mutations.retry(next)).status, 'blocked');
    assert.equal((await mutations.submit(next)).status, 'blocked');
    assert.equal(await mutations.finishReviewed('donations', scope), false);
    assert.equal((await mutations.retry(mutations.pendingIntent('donations', scope))).status, 'succeeded');
    assert.deepEqual(calls, [[submit.body, key], [submit.body, key]]);
    assert.equal(generated, 1);
  });
}

test('later definitive rejection leaves an earlier outcome uncertain until reconciliation', async () => {
  const mutations = createMutationController(scopeHarness(), () => key);
  let attempts = 0;
  const submit = intent(async () => { throw ++attempts === 1 ? network() : denied(); });
  assert.equal((await mutations.submit(submit)).status, 'ambiguous');
  assert.equal((await mutations.retry(submit)).status, 'reconcile');
  assert.equal(mutations.finishReviewed('donations', scope), false);
  assert.equal(await mutations.readForReconciliation('donations', scope, async () => donation), donation);
  assert.equal(mutations.finishReviewed('donations', scope), true);
});

test('replay fails conservatively for expired, unavailable and discontinuous clocks', async () => {
  for (const tick of [
    { wall: 23 * 3600000, monotonic: 23 * 3600000 },
    { wall: 50, monotonic: NaN }, { wall: -1, monotonic: 1 },
    { wall: 200000, monotonic: 50 }, { wall: 1, monotonic: -1 },
  ]) {
    let time = { wall: 0, monotonic: 0 };
    const mutations = createMutationController(scopeHarness(), () => key, () => time);
    let attempts = 0;
    const send = intent(async () => { attempts += 1; throw network(); });
    assert.equal((await mutations.submit(send)).status, 'ambiguous');
    time = tick;
    assert.equal((await mutations.retry(send)).status, 'reconcile');
    assert.equal(attempts, 1);
  }
});

test('a keyed retry that crosses the replay budget while waiting to dispatch requires reconciliation', async () => {
  const ready = deferred();
  let tick = 0;
  let attempts = 0;
  const mutations = createMutationController(scopeHarness(), () => key, () => ({ wall: tick, monotonic: tick }));
  const submit = intent(async (_body, _key, check) => {
    if (attempts++ === 0) throw network();
    await ready.promise;
    check();
    assert.fail('expired request dispatched');
  });
  assert.equal((await mutations.submit(submit)).status, 'ambiguous');
  const retry = mutations.retry(submit);
  tick = 23 * 3600000;
  ready.resolve();
  assert.equal((await retry).status, 'reconcile');
  assert.equal(mutations.finishReviewed('donations', scope), false);
});

test('failed detail after a successful receipt retries the GET alone', async () => {
  const mutations = createMutationController(scopeHarness(), () => key);
  let posts = 0;
  const submit = intent(async () => { posts += 1; return { id, lifecycle: 'OPEN' }; });
  assert.equal((await mutations.submit(submit)).status, 'succeeded');
  assert.equal(mutations.finishReviewed('donations', scope), false);
  await assert.rejects(mutations.readAfterSuccess(submit, async () => { throw network(); }));
  assert.equal(mutations.finishReviewed('donations', scope), false);
  const read = await mutations.readAfterSuccess(submit, async (receipt) => {
    assert.equal(receipt.id, id);
    return { id, lifecycle: 'CANCELLED', cancelled_at: end };
  });
  assert.equal(read.lifecycle, 'CANCELLED');
  assert.equal((await mutations.retry(submit)).status, 'blocked');
  assert.equal(mutations.finishReviewed('donations', scope), true);
  assert.equal(posts, 1);
});

test('a superseded receipt detail read cannot publish an older representation', async () => {
  const mutations = createMutationController(scopeHarness(), () => key);
  const submit = intent(async () => ({ id }));
  await mutations.submit(submit);
  const first = deferred();
  const old = mutations.readAfterSuccess(submit, () => first.promise);
  assert.equal(await mutations.readAfterSuccess(submit, async () => 'current'), 'current');
  first.resolve('stale');
  assert.equal(await old, undefined);
});

test('ambiguous PATCH and location POST require a current read and explicit review before another intent', async () => {
  for (const [kind, workflow] of [['patch', 'requests'], ['location', 'locations']]) {
    const mutations = createMutationController(scopeHarness(), () => assert.fail('unexpected key'));
    const submit = intent(async (_body, value) => {
      assert.equal(value, undefined);
      throw network();
    }, { kind, workflow });
    assert.equal((await mutations.submit(submit)).status, 'reconcile');
    assert.equal((await mutations.retry(submit)).status, 'blocked');
    assert.equal(mutations.finishReviewed(workflow, scope), false);
    const current = [{ id: site, label: 'Synthetic label' }];
    assert.equal(await mutations.readForReconciliation(workflow, scope, async () => current), current);
    assert.equal(mutations.finishReviewed(workflow, scope), true);
  }
});

test('logout and API scope change invalidate pending keys, late results and detail reads', async () => {
  const scopes = scopeHarness();
  const generation = deferred();
  const controller = createMutationController(scopes, () => generation.promise);
  const old = intent(async () => assert.fail('old request dispatched'));
  const inFlight = controller.submit(old);
  const newScope = { ...scope, epoch: 1, accountId: site, apiScope: 'another' };
  scopes.change(newScope);
  generation.resolve(key);
  assert.equal((await inFlight).status, 'obsolete');
  assert.equal(controller.pendingIntent('donations', scope), undefined);
  const dispatched = deferred();
  const current = intent(() => dispatched.promise, { owner: newScope });
  const mutation = controller.submit(current);
  await Promise.resolve();
  scopes.change(null);
  dispatched.resolve(id);
  assert.equal((await mutation).status, 'obsolete');
  assert.equal(controller.state('donations').status, 'idle');
});

test('concurrent access-token refresh reuses the serialized mutation and key', async () => {
  const first = { access_token: 'fixture-first', refresh_token: 'x'.repeat(43) };
  const next = { access_token: 'fixture-next', refresh_token: 'y'.repeat(43) };
  const rotation = deferred();
  let rotations = 0;
  const session = createSession({
    login: async () => first,
    refresh: async () => { rotations += 1; return rotation.promise; },
    currentUser: async () => account(),
    logout: async () => undefined,
  }, { clear: async () => {}, write: async () => {}, read: async () => null });
  await session.login({ email: 'fixture@example.invalid', password: 'fixture-only' });
  const manager = createOrganisationScope(session, scope.apiScope, async () => membership());
  const detach = manager.connect();
  const current = (await manager.refresh()).scope;
  const controller = createMutationController(manager, () => key);
  const calls = [];
  const submit = intent((body, value) => manager.authorized(current, async (token) => {
    calls.push([body, value, token]);
    if (token === first.access_token) throw new ApiError('http', 'fixture', 401, 'INVALID_CREDENTIALS');
    return id;
  }, 'donations'), { owner: current });
  const mutation = controller.submit(submit);
  const read = session.authorized(async (token) => {
    if (token === first.access_token) throw new ApiError('http', 'fixture', 401, 'INVALID_CREDENTIALS');
    return token;
  });
  rotation.resolve(next);
  assert.equal(await read, next.access_token);
  assert.equal((await mutation).status, 'succeeded');
  assert.deepEqual(calls, [[submit.body, key, first.access_token], [submit.body, key, next.access_token]]);
  assert.equal(rotations, 1);
  detach();
});
