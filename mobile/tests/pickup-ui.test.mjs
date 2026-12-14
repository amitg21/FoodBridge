import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { setImmediate } from 'node:timers/promises';
import test from 'node:test';
import { Children, isValidElement } from 'react';
import ts from 'typescript';

const require = createRequire(import.meta.url);

function component(path, modules) {
  const exports = {};
  const { outputText } = ts.transpileModule(readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  });
  new Function('require', 'exports', outputText)((name) => {
    if (name in modules) return modules[name];
    return name.startsWith('.') ? {} : require(name);
  }, exports);
  return exports;
}

function elements(children) {
  return Children.toArray(children).flatMap((child) =>
    isValidElement(child) ? [child, ...elements(child.props.children)] : [],
  );
}

test('the donation shows the code controls inline only for fresh, active and writable pickups', () => {
  const now = Date.parse('2035-01-01T12:00:00Z');
  const item = { id: 'pickup', organisation_name: 'Neighbourhood Pantry', expires_at: '2035-01-01T12:30:00Z', status: 'ACTIVE' };
  const { DonationPickups } = component('../components/pickups.tsx', {
    'expo-router': {},
    react: { Fragment: 'Fragment', useCallback: (fn) => fn, useEffect() {} },
    'react-native': {},
    './form': { Button: 'Button', Copy: 'Copy', Heading: 'Heading' },
    './pickup-otp': { PickupOtp: 'PickupOtp' },
    './use-workflow': { useWorkflowPages: ({ snapshot }) => ({ snapshot }) },
    './workflow-fields': { readable: (value) => value },
    '../services/workflow-screen-policy': { displayLocalTime: (value) => value },
  });
  function render(items, { fresh = true, writable = true, time = now, category = 'active' } = {}) {
    const view = { lookup: { fresh }, access: { canWriteDonations: writable }, supplyDemand: {},
      snapshot: { readOnly: false, status: items.length ? 'ready' : 'empty', items } };
    return elements(DonationPickups({ view, donationId: 'donation', category, now: time }));
  }
  const visible = render([item]);
  assert.equal(visible.find(({ type }) => type === 'PickupOtp')?.props.id, 'pickup');
  assert.equal(visible.some(({ type }) => type === 'ListingRow'), false);
  const empty = render([]);
  assert.ok(empty.some(({ type, props }) => type === 'Copy' && props.children === 'No upcoming pickup.'));
  for (const nodes of [empty, render([item], { fresh: false }), render([item], { writable: false }),
    render([item], { time: Date.parse(item.expires_at) }), render([item], { category: 'history' })]) {
    assert.equal(nodes.some(({ type }) => type === 'PickupOtp'), false);
  }
});

test('Directions opens Google Maps once with a fresh authorised target and drops a response after access changes', async () => {
  let current = true;
  let reads = 0;
  let response = Promise.withResolvers();
  const opened = [];
  const { PickupDirections } = component('../components/pickup-directions.tsx', {
    react: { useRef: (value) => ({ current: value }), useState: (value) => [value, () => {}], useEffect: (effect) => effect() },
    'react-native': { Linking: { openURL: async (url) => { opened.push(url); } } },
    './form': { Button: 'Button', Message: 'Message' },
  });
  const view = { scope: {}, ticket: () => () => current, supplyDemand: { reservations: { directions() {
    reads += 1;
    return response.promise;
  } } } };
  const expiresAt = new Date(Date.now() + 60_000).toISOString();
  const { props: { onPress } } = elements(PickupDirections({ id: 'pickup', view, expiresAt })).find(({ type }) => type === 'Button');

  onPress();
  onPress();
  assert.equal(reads, 1);
  response.resolve({ destination: { latitude: 23.25, longitude: 77.41 } });
  await setImmediate();
  assert.deepEqual(opened, ['https://www.google.com/maps/dir/?api=1&destination=23.25%2C77.41']);

  response = Promise.withResolvers();
  onPress();
  current = false;
  response.resolve({ destination: { latitude: 23.25, longitude: 77.41 } });
  await setImmediate();
  assert.equal(opened.length, 1);

  current = true;
  response = Promise.withResolvers();
  onPress();
  response.resolve({ destination: null, private_pin: { latitude: 1, longitude: 2 } });
  await setImmediate();
  assert.equal(opened.length, 1);
});
