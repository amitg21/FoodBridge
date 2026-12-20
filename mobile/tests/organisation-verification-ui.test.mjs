import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { setImmediate } from 'node:timers/promises';
import { Children, isValidElement } from 'react';
import ts from 'typescript';

import { colors } from '../constants/theme.ts';
import { ApiError } from '../services/api.ts';
import { isOrganisationRole } from '../services/auth-api.ts';
import { authMessage, organisationMode, recipientVerification, verificationLabels } from '../services/form-policy.ts';
import { isDonorActive, supplyDemandAccess } from '../services/supply-demand-access.ts';

const require = createRequire(import.meta.url);
function readComponent(path, modules) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  });
  const exports = {};
  new Function('require', 'exports', outputText)((id) => modules[id] ?? require(id), exports);
  return exports;
}

function elements(children) {
  return Children.toArray(children).flatMap((child) =>
    isValidElement(child) ? [child, ...elements(child.props.children)] : [],
  );
}

function organisationScreen(role, membershipRole = 'OWNER') {
  const account = { id: 'test-account', role, display_name: 'Synthetic Test Account' };
  const requests = [];
  const paths = [];
  const creates = [];
  const renames = [];
  const organisation = (name, status, index) => ({ id: 'test-organisation', type: role, name,
    verification_status: status, verification_version: index + 1 });
  const api = {
    ownOrganisation() {
      const request = Promise.withResolvers();
      requests.push(request);
      return request.promise;
    },
    async createOrganisation(access, name, type) {
      creates.push({ access, name, type });
      return organisation(name, 'PENDING', 0);
    },
    async renameOrganisation(access, id, name) {
      renames.push({ access, id, name });
      return organisation(name, 'VERIFIED', 0);
    },
  };
  const session = { authorized: (request) => request('synthetic-token') };
  const slots = [];
  let cursor = 0;
  let focusEffect;
  const modules = {
    'expo-router': {
      useFocusEffect: (effect) => { focusEffect = effect; },
      useRouter: () => ({ push: (path) => paths.push(path) }),
    },
    react: {
      useState(initial) {
        const index = cursor++;
        if (!(index in slots)) slots[index] = initial;
        return [slots[index], (value) => { slots[index] = value; }];
      },
      useRef(initial) {
        const index = cursor++;
        return slots[index] ??= { current: initial };
      },
      useCallback: (callback) => callback,
    },
    'react-native': { StyleSheet: { create: (styles) => styles }, Text: 'Text' },
    '../../components/form': { Busy: 'Busy', Button: 'Button', Card: 'Card', Copy: 'Copy', Field: 'Field',
      Heading: 'Heading', Message: 'Message', Screen: 'Screen' },
    '../../constants/theme': { colors },
    '../../services/auth-api': { isOrganisationRole },
    '../../services/form-policy': { authMessage, organisationMode, recipientVerification },
    '../../services/session-provider': { useSession: () => ({ account, api, session, state: { status: 'signed-in', account } }) },
  };
  const screen = readComponent('../app/(app)/manage-organisation.tsx', modules).default();
  const panel = elements(screen).find(({ type }) => typeof type === 'function');
  const render = () => {
    cursor = 0;
    return elements(panel.type(panel.props));
  };
  render();

  return {
    render,
    requests,
    paths,
    creates,
    renames,
    focus: () => focusEffect(),
    async resolveEmpty() {
      const request = requests.at(-1);
      request.resolve(null);
      await request.promise;
    },
    async resolve(status, index = requests.length - 1, reviewState = 'SUBMITTED') {
      const request = requests[index];
      request.resolve({
        membership_role: membershipRole,
        organisation: organisation('Synthetic Test Organisation', status, index),
        location_review: { review_state: reviewState, verification_version: index + 1, primary: null },
      });
      await request.promise;
    },
  };
}

const refresh = 'Refresh verification status';
const findButton = (nodes, label) => nodes.find(({ type, props }) => type === 'Button' && props.label === label);
const findBadge = (nodes) => nodes.find(({ props }) => props.accessibilityLabel === 'Organisation verified');

test('donor and recipient setup use the registered name without asking for it again', async () => {
  for (const [role, createButton] of [['DONOR', 'Create donor profile'], ['RECIPIENT', 'Create organisation']]) {
    const screen = organisationScreen(role);
    screen.focus();
    await screen.resolveEmpty();
    const nodes = screen.render();
    assert.ok(nodes.some(({ type, props }) => type === 'Copy' && props.children === 'Synthetic Test Account'));
    assert.equal(nodes.some(({ type }) => type === 'Field'), false);
    findButton(nodes, createButton).props.onPress();
    await setImmediate();
    assert.deepEqual(screen.creates, [{ access: 'synthetic-token', name: 'Synthetic Test Account', type: role }]);
    assert.ok(findButton(screen.render(), 'Set location'));
    assert.equal(screen.render().some(({ type }) => type === 'Field'), false);
  }
});

test('unsubmitted organisations see setup instructions ahead of administrator review', async () => {
  const screen = organisationScreen('RECIPIENT');
  screen.focus();
  await screen.resolve('PENDING', 0, 'NOT_SUBMITTED');
  const nodes = screen.render();
  assert.ok(nodes.some(({ type, props }) => type === 'Message' && props.children === 'Verification setup required'));
  findButton(nodes, 'Set location').props.onPress();
  assert.deepEqual(screen.paths, ['/primary-location']);
});

for (const membership of ['OWNER', 'MEMBER']) {
  test('verified recipient ' + membership + ' sees an accessible badge without manual refresh', async () => {
    const screen = organisationScreen('RECIPIENT', membership);
    screen.focus();
    assert.deepEqual(screen.render().filter(({ type }) => type === 'Busy').map(({ props }) => props.label),
      ['Loading your organisation\u2026']);
    await screen.resolve('VERIFIED');
    const nodes = screen.render();
    const badge = findBadge(nodes);
    assert.equal(badge.props.children.join(''), '\u2713 Verified');
    assert.equal(badge.props.accessibilityLiveRegion, 'polite');
    assert.equal(badge.props.style.backgroundColor, colors.soft);
    assert.equal(badge.props.style.color, colors.primaryDark);
    assert.equal(findButton(nodes, refresh), undefined);
    assert.equal(Boolean(findButton(nodes, 'Edit organisation name')), membership === 'OWNER');
    assert.equal(nodes.some(({ type }) => type === 'Field'), false);
  });
}

test('focus replaces a verified status with the latest decision and restores manual refresh', async () => {
  const screen = organisationScreen('RECIPIENT');
  const blur = screen.focus();
  await screen.resolve('VERIFIED');
  assert.ok(findBadge(screen.render()));
  blur();

  const blurPending = screen.focus();
  blurPending();
  screen.focus();
  await screen.resolve('SUSPENDED');
  await screen.resolve('VERIFIED', 1);
  let nodes = screen.render();
  assert.equal(findBadge(nodes), undefined);
  assert.ok(nodes.some(({ type, props }) => type === 'Message' && props.children === 'Suspended'));

  for (const status of ['REJECTED', 'PENDING', 'VERIFIED']) {
    findButton(nodes, refresh).props.onPress();
    await screen.resolve(status);
    nodes = screen.render();
    const label = verificationLabels[status].title;
    if (status === 'VERIFIED') assert.ok(findBadge(nodes));
    else assert.ok(nodes.some(({ type, props }) => type === 'Message' && props.children === label));
  }
  assert.equal(findButton(nodes, refresh), undefined);
});

test('a failed verification lookup replaces the badge with a connection error and retry', async () => {
  const screen = organisationScreen('RECIPIENT');
  const blur = screen.focus();
  await screen.resolve('VERIFIED');
  blur();
  screen.focus();
  const request = screen.requests.at(-1);
  request.reject(new ApiError('network', 'Connection lost.'));
  await request.promise.catch(() => {});

  const failed = screen.render();
  assert.equal(findBadge(failed), undefined);
  assert.ok(failed.some(({ type, props }) => type === 'Message' && props.tone === 'error' &&
    props.children === 'FoodBridge is unavailable. Check the connection and try again.'));
  findButton(failed, 'Retry organisation lookup').props.onPress();
  await screen.resolve('VERIFIED');
  assert.ok(findBadge(screen.render()));
});

test('donor management always links to Location without verification controls', async () => {
  for (const status of ['PENDING', 'VERIFIED', 'REJECTED', 'SUSPENDED']) {
    const screen = organisationScreen('DONOR');
    screen.focus();
    await screen.resolve(status);
    const nodes = screen.render();
    assert.equal(findBadge(nodes), undefined);
    assert.equal(findButton(nodes, refresh), undefined);
    assert.ok(findButton(nodes, 'Edit organisation name'));
    assert.ok(nodes.every(({ props }) => !/verification/i.test(String(props.children))));
    findButton(nodes, 'View location').props.onPress();
    assert.deepEqual(screen.paths, ['/primary-location']);
  }
});

test('an existing owner can explicitly edit the organisation name', async () => {
  const screen = organisationScreen('RECIPIENT');
  screen.focus();
  await screen.resolve('VERIFIED');
  findButton(screen.render(), 'Edit organisation name').props.onPress();
  const field = screen.render().find(({ type }) => type === 'Field');
  assert.equal(field.props.label, 'Organisation name');
  assert.equal(field.props.value, 'Synthetic Test Organisation');
  field.props.onChangeText('Updated Test Organisation');
  findButton(screen.render(), 'Save name').props.onPress();
  await setImmediate();
  assert.deepEqual(screen.renames, [{ access: 'synthetic-token', id: 'test-organisation', name: 'Updated Test Organisation' }]);
  assert.equal(screen.render().some(({ type }) => type === 'Field'), false);
});

function renderOrganisationDashboard(screen, type, status, data) {
  const account = { id: 'test-owner', role: type, display_name: 'Registration name', email: 'registered@example.test' };
  const organisation = { id: 'test-organisation', name: 'Test organisation', type, verification_status: status };
  const membership = status === null ? null :
    { organisation, membership_role: 'OWNER', location_review: { review_state: 'APPROVED' } };
  const view = { scope: { epoch: 1 }, lookup: { fresh: true, checked: true }, access: supplyDemandAccess(account, membership, true),
    supplyDemand: { scope: { membership: () => ({ value: membership }) } } };
  const form = Object.fromEntries(
    ['Busy', 'Button', 'Card', 'Checks', 'Copy', 'Field', 'Heading', 'Message', 'Screen', 'SectionLabel', 'Tag'].map((name) => [name, name]),
  );
  const workflow = { useWorkflowAccess: () => view, useWorkflowDetail: () => ({ data }) };
  const session = { useSession: () => ({ api: {}, session: {}, state: { status: 'signed-in', account } }) };
  const common = {
    'expo-router': { useRouter: () => ({}) },
    'react-native': { Pressable: 'Pressable', StyleSheet: { create: (styles) => styles }, Text: 'Text', View: 'View' },
    react: { useCallback: (fn) => fn, useRef: (current) => ({ current }), useState: (initial) => [initial, () => {}] },
  };
  if (screen === 'Home') {
    const { Home } = readComponent('../components/home.tsx', {
      ...common, './form': form, './use-workflow': workflow, './admin-verification': {}, './showcase': { ListingRow: 'ListingRow' },
      '../constants/theme': { colors, spacing: {} }, '../services/auth-api': { isOrganisationRole },
      '../services/donation-display': {}, '../services/form-policy': { recipientVerification },
      '../services/session-provider': session, '../services/supply-demand-access': { isDonorActive },
      '../services/workflow-screen-policy': {},
    });
    const page = elements(Home()).find(({ type }) => typeof type === 'function');
    const dashboard = page.type(page.props);
    return elements(dashboard.type(dashboard.props));
  }
  const { default: Profile } = readComponent('../app/(app)/(showcase)/profile.tsx', {
    ...common, '@expo/vector-icons/MaterialIcons': {}, '../../../components/form': form,
    '../../../components/use-workflow': workflow, '../../../constants/theme': { colors },
    '../../../services/form-policy': { recipientVerification }, '../../../services/session-provider': session,
  });
  const nodes = elements(Profile());
  if (!membership) return nodes;
  const panel = nodes.find(({ type }) => typeof type === 'function');
  return elements(panel.type(panel.props));
}

test('Home distinguishes the number of active pickups from the number of available listings', () => {
  const nodes = renderOrganisationDashboard('Home', 'DONOR', 'PENDING', {
    role: 'DONOR', activity: { active_pickups: 0, active_listings: 2 }, confirmed_pickups: 0,
  });
  assert.ok(nodes.some(({ type, props }) => type === 'Tag' && props.children.join('') === '0 active pickups'));
  assert.ok(nodes.some(({ type, props }) => type === 'Copy' && props.children === '2 donations available'));
});

test('Profile uses the registered email as the default for its single contact email field', () => {
  for (const email of [null, 'pickup@example.test']) {
    const nodes = renderOrganisationDashboard('Profile', 'RECIPIENT', 'VERIFIED', {
      name: 'Pickup contact', email, phone: null, share_phone: false,
    });
    assert.ok(nodes.some(({ props }) => props.label === 'Organisation name' && props.value === 'Test organisation'));
    assert.ok(nodes.some(({ props }) => props.label === 'Contact name' && props.value === 'Pickup contact'));
    assert.deepEqual(nodes.filter(({ props }) => /email/i.test(props.label ?? ''))
      .map(({ props }) => [props.label, props.value]), [['Email address', email ?? 'registered@example.test']]);
  }
});

test('Profile shows the registered organisation name and email before setup is complete', () => {
  const nodes = renderOrganisationDashboard('Profile', 'DONOR', null);
  assert.ok(nodes.some(({ props }) => props.label === 'Organisation name' && props.value === 'Registration name'));
  assert.ok(nodes.some(({ props }) => props.label === 'Email address' && props.value === 'registered@example.test'));
  assert.ok(findButton(nodes, 'Set up your profile'));
});

for (const screen of ['Home', 'Profile']) {
  test(screen + ' only exposes verification badges for recipient organisations', () => {
    for (const status of ['PENDING', 'VERIFIED', 'REJECTED', 'SUSPENDED']) {
      const donor = renderOrganisationDashboard(screen, 'DONOR', status);
      const text = donor.map(({ props }) => props.children).filter((value) => typeof value === 'string');
      assert.ok(text.every((value) => !/verif|approval|review/i.test(value)));
      assert.ok(donor.every(({ type }) => type !== 'Tag'));
      if (screen === 'Home') {
        assert.equal(Boolean(findButton(donor, 'Post food')), ['PENDING', 'VERIFIED'].includes(status));
      }
      const recipient = renderOrganisationDashboard(screen, 'RECIPIENT', status);
      assert.ok(recipient.some(({ type, props }) => type === 'Tag' &&
        (status === 'VERIFIED' ? props.children === 'Verified organisation' : Boolean(props.children))));
    }
  });
}
