import assert from 'node:assert/strict';
import test from 'node:test';

import { createMutationController, mutationIntent } from '../services/mutation-controller.ts';
import { createScopedPages, createScopedQuery } from '../services/scoped-query.ts';
import {
  displayLocalTime, localSelectionStatus, pickerSelection, rebaseDonationEdit, rebaseRequestEdit, recoveryTarget,
  requireSelectedTime, resolvePreparation, resolveTime, reviewPatch, routeRecordId, seedForSelection,
} from '../services/workflow-screen-policy.ts';
import { deferred, donation, end, foodRequest, id, now, prepared, scope, site } from './supply-demand-fixtures.mjs';

const currentScope = { isCurrent: (value) => value === scope, subscribeInvalidation: () => () => {} };

function inTimeZone(zone, check) {
  const previous = process.env.TZ;
  process.env.TZ = zone;
  try { check(); } finally {
    if (previous === undefined) delete process.env.TZ;
    else process.env.TZ = previous;
  }
}

test('calendar and clock selections resolve in the device zone without truncating an unchanged instant', () => {
  inTimeZone('Asia/Kolkata', () => {
    const day = Date.UTC(2035, 0, 1);
    const selection = pickerSelection(day, Date.UTC(2035, 0, 8, 13, 30));
    assert.deepEqual(selection, { date: '2035-01-01', time: '13:30' });
    assert.equal(seedForSelection(undefined, prepared), Date.UTC(2035, 0, 1, 13, 30));
    assert.equal(resolveTime(selection, prepared), prepared);
    assert.equal(resolveTime(undefined, prepared), prepared);
    assert.equal(resolveTime(selection), '2035-01-01T08:00:00.000000Z');
    assert.equal(displayLocalTime(prepared), '1 Jan 2035, 1:30 PM');
  });
});

test('calendar and clock preserve ambiguous and skipped local times until validation', () => {
  inTimeZone('America/New_York', () => {
    const repeated = pickerSelection(Date.UTC(2026, 10, 1), Date.UTC(2026, 10, 1, 1, 30));
    assert.deepEqual(localSelectionStatus(repeated).offsets, ['-05:00', '-04:00']);
    assert.throws(() => resolveTime(repeated), /valid local date and time/);
    assert.equal(resolveTime({ ...repeated, offset: '-04:00' }), '2026-11-01T05:30:00.000000Z');
    assert.equal(resolveTime({ ...repeated, offset: '-05:00' }, '2026-11-01T06:30:09.123456Z'),
      '2026-11-01T06:30:09.123456Z');
    assert.throws(() => resolveTime({ date: '2026-03-08', time: '02:30' }), /valid local date and time/);
  });
});

test('an untouched picker has no instant and cannot supply required publication times', () => {
  assert.equal(resolveTime(), undefined);
  assert.throws(() => requireSelectedTime('a pickup deadline'), /Choose a pickup deadline/);
  assert.equal(resolveTime(prepared), prepared);
  assert.equal(resolvePreparation(), null);
  assert.equal(resolvePreparation(undefined, prepared), prepared);
  assert.equal(resolvePreparation(null, prepared), null);
});

test('deep links and pending recovery use only valid UUIDs and expected resource paths', () => {
  assert.equal(routeRecordId(id.toUpperCase()), id);
  for (const value of [undefined, null, [id], 'not-a-uuid', `${id}/edit`]) assert.equal(routeRecordId(value), null);
  assert.equal(recoveryTarget({ route: `/donations/${id}`, workflow: 'donations', kind: 'patch' }), id);
  assert.equal(recoveryTarget({ route: `/requests/${id}/cancel`, workflow: 'requests', kind: 'cancel' }), id);
  for (const route of [`/requests/${id}/cancel/extra`, `/donations/${id}/cancel`, `/requests/${id}`, '/requests']) {
    assert.equal(recoveryTarget({ route, workflow: 'requests', kind: 'cancel' }), null);
  }
});

test('donation edits rebase only the user intent and preserve concurrent declaration and timestamp fields', () => {
  const latest = { ...donation, food_name: 'Another fictional dish', collection_deadline: end.replace('654321', '654322') };
  assert.deepEqual(rebaseDonationEdit(donation, latest, { total_servings: '21' }, now), { total_servings: 21 });
  assert.equal(rebaseDonationEdit(donation, { ...latest, total_servings: 21 }, { total_servings: '21' }, now), null);
  assert.throws(() => rebaseDonationEdit(donation, latest, { food_name: 'Synthetic soup' }, now), RangeError);
  assert.throws(() => rebaseDonationEdit(donation, latest, { food_name: 'Synthetic soup', safety: { attested: true } }, now),
    /Review current details/);
});

test('request edits preserve unrelated concurrent changes and recheck merged bounds', () => {
  const latest = { ...foodRequest, requested_servings: 15, urgency: 'LOW' };
  assert.deepEqual(rebaseRequestEdit(foodRequest, latest, { max_distance_km: '0.001' }, now), { max_distance_km: 0.001 });
  assert.throws(() => rebaseRequestEdit(foodRequest, latest, { capacity_servings: '16' }, now));
  assert.equal(rebaseRequestEdit(foodRequest, latest, { requested_servings: '15' }, now), null);
});

test('reconciliation compares only intentional PATCH fields and never returns submitted values', () => {
  const changes = { total_servings: 22, location_id: site, safety: { attested: true, handling_declaration: 'Synthetic update' } };
  assert.deepEqual(reviewPatch({ kind: 'patch', body: JSON.stringify(changes) }, donation), [
    { field: 'total_servings', matches: false },
    { field: 'location_id', matches: true },
    { field: 'safety.handling_declaration', matches: false },
  ]);
});

test('pausing a hidden screen retains only its last accepted read and ignores the in-flight response', async () => {
  const query = createScopedQuery(currentScope, null);
  await query.load(scope, id, async () => donation);
  const request = deferred();
  const loading = query.load(scope, id, () => request.promise);
  query.pause();
  request.resolve({ ...donation, food_name: 'Late fixture' });
  await loading;
  assert.equal(query.getSnapshot().data, donation);
  assert.equal(query.getSnapshot().readOnly, true);
  assert.equal(query.getSnapshot().status, 'stale');
});

test('a screen opened while a mutation is pending can observe its settled state', async () => {
  const mutations = createMutationController(currentScope, () => 'synthetic-key');
  assert.equal(mutations.state('donations'), mutations.state('donations'));
  const reply = deferred();
  const pending = mutations.submit(mutationIntent(scope, 'donations', 'create', '/donations', '{}', () => reply.promise));
  const statuses = [mutations.state('donations').status];
  const unsubscribe = mutations.subscribe(() => statuses.push(mutations.state('donations').status));
  reply.resolve({ id });
  await pending;
  unsubscribe();
  assert.deepEqual(statuses, ['sending', 'succeeded']);
});

test('a page store connects on mount and clears the prior scope after reconnecting', async () => {
  const listeners = new Set();
  const session = {
    isCurrent: currentScope.isCurrent,
    subscribeInvalidation(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
  const pages = createScopedPages(session, 1, false);
  assert.equal(listeners.size, 0);
  const disconnect = pages.connect();
  disconnect();
  assert.equal(listeners.size, 0);
  const disconnectAgain = pages.connect();
  await pages.load(scope, 'OPEN', async (limit, offset) => ({ limit, offset, total: 2, items: [{ id }] }));
  for (const invalidate of listeners) invalidate();
  assert.deepEqual(pages.getSnapshot().items, []);
  assert.equal(pages.getSnapshot().identity, undefined);
  assert.equal(pages.loadMore(), undefined);
  disconnectAgain();
});
