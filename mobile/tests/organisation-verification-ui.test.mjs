import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { Children, isValidElement } from 'react';
import ts from 'typescript';

import { colors } from '../constants/theme.ts';
import { ApiError } from '../services/api.ts';
import { isOrganisationRole } from '../services/auth-api.ts';
import { authMessage, organisationMode, verificationLabels } from '../services/form-policy.ts';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../app/(app)/home.tsx', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
});

function elements(children) {
  return Children.toArray(children).flatMap((child) =>
    isValidElement(child) ? [child, ...elements(child.props.children)] : [],
  );
}

function organisationScreen(role, membershipRole = 'OWNER', manage = true) {
  const account = { id: 'test-account', role, display_name: 'Synthetic Test Account' };
  const requests = [];
  const api = {
    ownOrganisation() {
      const request = Promise.withResolvers();
      requests.push(request);
      return request.promise;
    },
  };
  const session = { authorized: (request) => request('synthetic-token') };
  const slots = [];
  let cursor = 0;
  let focusEffect;
  const modules = {
    'expo-router': {
      Redirect: 'Redirect',
      useFocusEffect: (effect) => { focusEffect = effect; },
      useLocalSearchParams: () => ({ manage: manage ? '1' : undefined }),
      useRouter: () => ({ push() {} }),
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
    '../../components/primary-location': { PrimaryLocation: 'PrimaryLocation' },
    '../../constants/theme': { colors },
    '../../services/auth-api': { isOrganisationRole },
    '../../services/form-policy': { authMessage, organisationMode, verificationLabels },
    '../../services/session-provider': { useSession: () => ({ account, api, session, state: { status: 'signed-in', account } }) },
  };
  const exports = {};
  new Function('require', 'exports', outputText)((id) => modules[id] ?? require(id), exports);
  const panel = elements(exports.default()).find(({ type }) => typeof type === 'function');
  const render = () => {
    cursor = 0;
    return elements(panel.type(panel.props));
  };
  render();

  return {
    render,
    requests,
    focus: () => focusEffect(),
    async resolve(status, index = requests.length - 1, reviewState = 'SUBMITTED') {
      const request = requests[index];
      request.resolve({
        membership_role: membershipRole,
        organisation: { id: 'test-organisation', type: role, name: 'Synthetic Test Organisation',
          verification_status: status, verification_version: index + 1 },
        location_review: { review_state: reviewState, verification_version: index + 1, primary: null },
      });
      await request.promise;
    },
  };
}

const refresh = 'Refresh verification status';
const findButton = (nodes, label) => nodes.find(({ type, props }) => type === 'Button' && props.label === label);
const findBadge = (nodes) => nodes.find(({ props }) => props.accessibilityLabel === 'Organisation verified');

test('unsubmitted organisations see setup instructions ahead of administrator review', async () => {
  const screen = organisationScreen('RECIPIENT');
  screen.focus();
  await screen.resolve('PENDING', 0, 'NOT_SUBMITTED');
  const nodes = screen.render();
  assert.ok(nodes.some(({ type, props }) => type === 'Message' && props.children === 'Verification setup required'));
  assert.equal(nodes.find(({ type }) => type === 'PrimaryLocation').props.membership.location_review.review_state, 'NOT_SUBMITTED');
});

for (const [role, membership] of [['DONOR', 'OWNER'], ['RECIPIENT', 'MEMBER']]) {
  test(role + ' sees the accessible green Verified checkmark without a manual status refresh', async () => {
    const screen = organisationScreen(role, membership);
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
    assert.equal(Boolean(findButton(nodes, 'Save name')), membership === 'OWNER');
  });
}

test('focus replaces a verified status with the latest decision and restores manual refresh', async () => {
  const screen = organisationScreen('DONOR');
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

test('automatic verified entry keeps the donor and recipient launch routes', async () => {
  for (const [role, href] of [['DONOR', '/donations'], ['RECIPIENT', '/browse']]) {
    const screen = organisationScreen(role, 'OWNER', false);
    screen.focus();
    await screen.resolve('VERIFIED');
    assert.equal(screen.render().find(({ type }) => type === 'Redirect').props.href, href);
  }
});
