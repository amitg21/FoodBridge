import assert from 'node:assert/strict';
import test from 'node:test';

import { locationOptions, needsLocationPage } from '../services/location-picker-policy.ts';
import { createScopedPages } from '../services/scoped-query.ts';
import { scope } from './supply-demand-fixtures.mjs';

const first = { id: '57956300-a495-48b7-ad9f-4442b035ec01', label: 'Fictional Pantry' };
const second = { id: '57956300-a495-48b7-ad9f-4442b035ec02', label: 'Fictional Pantry' };
const hall = { id: '57956300-a495-48b7-ad9f-4442b035ec03', label: 'Fictional Hall' };

test('the selector searches labels and IDs while retaining unique IDs for identical labels', () => {
  const entries = [first, second, hall];
  assert.deepEqual(locationOptions(entries, '  PaNtRy ').map(({ disambiguator }) => disambiguator), [first.id, second.id]);
  assert.deepEqual(locationOptions(entries, second.id.toUpperCase()), [{ ...second, disambiguator: second.id }]);
  assert.deepEqual(locationOptions(entries, 'hall'), [{ ...hall, disambiguator: undefined }]);
  assert.deepEqual(locationOptions(entries, 'different'), []);
});

test('search and the existing pickup location can resolve on later pages and reload after creation', async () => {
  const session = { isCurrent: (value) => value === scope, subscribeInvalidation: () => () => {} };
  const pages = createScopedPages(session, 1);
  let saved = [first, second, hall];
  const read = async (limit, offset) => ({
    limit, offset, items: saved.slice(offset, offset + limit), total: saved.length,
  });

  await pages.load(scope, 'locations', read);
  let { items } = pages.getSnapshot();
  assert.equal(needsLocationPage(items, '', '', items.length), false);
  assert.equal(needsLocationPage(items, first.id, 'hall', 0), true);
  assert.equal(needsLocationPage(items, hall.id, '', items.length), true);
  await pages.loadMore();
  assert.deepEqual(locationOptions(pages.getSnapshot().items, 'pantry').map(({ disambiguator }) => disambiguator),
    [first.id, second.id]);
  await pages.loadMore();
  ({ items } = pages.getSnapshot());
  assert.deepEqual(locationOptions(items, 'hall').map(({ id }) => id), [hall.id]);
  assert.equal(needsLocationPage(items, hall.id, 'hall', 1), false);

  const created = { id: '57956300-a495-48b7-ad9f-4442b035ec04', label: 'New fictional site' };
  saved = [created, ...saved];
  await pages.refresh();
  assert.deepEqual(pages.getSnapshot().items, [created]);
  assert.equal(pages.getSnapshot().readOnly, false);
  pages.dispose();
});

test('refresh errors keep the location results read-only until a successful retry', async () => {
  const session = { isCurrent: (value) => value === scope, subscribeInvalidation: () => () => {} };
  const pages = createScopedPages(session, 1);
  let unavailable = false;
  await pages.load(scope, 'locations', async (limit, offset) => {
    if (unavailable) throw new Error('Synthetic connection failure');
    return { limit, offset, items: [first], total: 1 };
  });

  unavailable = true;
  await pages.refresh();
  assert.equal(pages.getSnapshot().readOnly, true);
  assert.equal(pages.getSnapshot().status, 'stale');
  assert.ok(pages.getSnapshot().error);

  unavailable = false;
  await pages.refresh();
  assert.equal(pages.getSnapshot().readOnly, false);
  assert.equal(pages.getSnapshot().error, undefined);
  pages.dispose();
});
