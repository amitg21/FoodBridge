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

test('owners edit the primary location beside its saved preview and members only preview it', async () => {
  const original = { label: 'Community centre', point: { latitude: 17.423456, longitude: 78.456789 } };
  const newPoint = { latitude: 17.425678, longitude: 78.456789 };
  const slots = [];
  let cursor = 0;
  let saved = original;
  const submissions = [];
  const { PrimaryLocation } = component('../components/primary-location.tsx', {
    'expo-router': { useFocusEffect() {} },
    react: {
      useCallback: (fn) => fn,
      useState(initial) {
        const index = cursor++;
        if (!(index in slots)) slots[index] = initial;
        return [slots[index], (value) => { slots[index] = value; }];
      },
      useRef(initial) {
        const index = cursor++;
        return slots[index] ??= { current: initial };
      },
    },
    'react-native': {},
    '../services/session-provider': { useSession: () => ({
      api: { submitOrganisationLocation(_access, _id, body) { submissions.push(body); } },
      session: { authorized: (request) => request('test-token') },
    }) },
    '../services/secure-operation-key': { generateOperationKey: () => 'location-change' },
    './form': { Button: 'Button', Checks: 'Checks', Copy: 'Copy', Field: 'Field',
      Heading: 'Heading', Message: 'Message', SectionLabel: 'SectionLabel' },
    './geography-fields': { PickupLocationPicker: 'Picker' },
    './geography-map': { GeographyMap: 'Map' },
  });
  function render(role = 'OWNER') {
    cursor = 0;
    return elements(PrimaryLocation({ saved, membership: {
      organisation: { id: 'org-id', type: 'RECIPIENT', verification_status: 'VERIFIED', verification_version: 2 },
      membership_role: role, location_review: { review_state: 'APPROVED', primary: { marker: original.point } },
    }, refreshed: async () => { saved = { label: 'New location', point: newPoint }; } }));
  }
  const control = (nodes, type) => nodes.find((entry) => entry.type === type)?.props;
  const button = (nodes, label) => nodes.find((entry) => entry.type === 'Button' && entry.props.label === label)?.props;

  let nodes = render('MEMBER');
  assert.deepEqual(control(nodes, 'Map').pin, { point: original.point, label: original.label });
  assert.equal(button(nodes, 'Change primary location'), undefined);
  assert.equal(button(nodes, 'Pickup places'), undefined);
  button(render(), 'Change primary location').onPress();
  nodes = render();
  assert.equal(control(nodes, 'Map'), undefined);
  assert.deepEqual(control(nodes, 'Picker').initialPoint, original.point);
  assert.equal(control(nodes, 'Field').value, original.label);
  assert.equal(button(nodes, 'Confirm location').disabled, true);
  button(nodes, 'Cancel location changes').onPress();
  assert.deepEqual(control(render(), 'Map').pin.point, original.point);

  button(render(), 'Change primary location').onPress();
  nodes = render();
  const fixture = { source: 'real', ...newPoint };
  control(nodes, 'Picker').onChange({ fixture, point: newPoint });
  control(nodes, 'Field').onChangeText('New location');
  button(render(), 'Confirm location').onPress();
  await setImmediate();
  assert.deepEqual(submissions, [{ fixture, expected_verification_version: 2, label: 'New location', publish_coarse_area: false }]);
  assert.deepEqual(control(render(), 'Map').pin, { point: newPoint, label: 'New location' });
  button(render(), 'Change primary location').onPress();
  assert.equal(button(render(), 'Confirm location').disabled, true);
});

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
