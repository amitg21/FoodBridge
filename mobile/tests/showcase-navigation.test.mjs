import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, relative } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const routerBuild = '../node_modules/expo-router/build/';
const { getRoutes } = require(routerBuild + 'getRoutes.js');
const { getReactNavigationConfig } = require(routerBuild + 'getReactNavigationConfig.js');
const { getStateFromPath } = require(routerBuild + 'fork/getStateFromPath.js');
const { getLayoutAnchor } = require(routerBuild + 'layoutAnchor.js');
const { StackRouter } = require(routerBuild + 'react-navigation/routers/StackRouter.js');
const { TabRouter } = require(routerBuild + 'react-navigation/routers/TabRouter.js');
const { isActionHandled } = require(routerBuild + 'react-navigation/routers/utils.js');
const mobile = fileURLToPath(new URL('../', import.meta.url));
const app = join(mobile, 'app');
const showcase = 'app/(app)/(showcase)/';
const Navigator = Object.assign(() => null, { Protected: () => null, Screen: () => null });

function loadModule(code, resolve) {
  const exports = {};
  new Function('require', 'exports', code)(resolve, exports);
  return exports;
}

function readComponent(path, resolve) {
  const { outputText } = ts.transpileModule(readFileSync(join(mobile, path), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  });
  return loadModule(outputText, resolve);
}

const navigationPolicy = readComponent('services/role-navigation.ts', (name) =>
  name === 'expo-router' ? { isActionHandled } : require(name),
);

function readLayout(path, role) {
  return readComponent(path, (name) => {
    if (name === 'expo-router') return { Stack: Navigator };
    if (name === 'expo-router/js-tabs') return { Tabs: Navigator };
    if (name.endsWith('/role-navigation')) return navigationPolicy;
    if (name.endsWith('/role-bottom-bar')) return { RoleBottomBar: () => null };
    if (name.endsWith('/session-provider')) {
      return { useSession: () => ({ state: { status: 'signed-in', account: { id: role, role } } }) };
    }
    if (name.endsWith('/theme')) return { colors: {} };
    if (name === 'expo-status-bar' || name.endsWith('/session')) return {};
    return require(name);
  });
}

const routerOptions = { routeGetIdList: {}, routeParamList: {} };
const back = { type: 'GO_BACK' };
const navigate = (name, type = 'NAVIGATE') => ({ type, payload: { name } });
const active = (state) => state.routes[state.index ?? state.routes.length - 1];

function begin(type, routeNames) {
  const name = routeNames[0];
  return { key: type, type, index: 0, routeNames, routes: [{ key: name, name }] };
}

const donations = 'donations/index';
const history = 'donations/history';
const browse = 'browse/index';
const pickups = 'pickups/index';
const homeTab = 'home';

test('entry redirects after restore and when an auth transition returns focus to the entry screen', () => {
  let status;
  let focused;
  let previousDependencies;
  let pendingEffect;
  const paths = [];
  const router = { replace: (path) => paths.push(path) };
  const { default: EntryScreen } = readComponent('app/index.tsx', (name) => {
    if (name === 'expo-router') return { useIsFocused: () => focused, useRouter: () => router };
    if (name === 'react') return { useEffect(effect, dependencies) {
      if (!previousDependencies || dependencies.some((value, index) => !Object.is(value, previousDependencies[index]))) {
        pendingEffect = effect;
      }
      previousDependencies = dependencies;
    } };
    if (name.endsWith('/session-provider')) return { useSession: () => ({ state: { status } }) };
    if (name.endsWith('/form')) return { Brand: 'Brand', Busy: 'Busy', Copy: 'Copy', Screen: 'Screen' };
    return require(name);
  });

  for (const [nextStatus, nextFocus, path] of [
    ['restoring', true, undefined],
    ['signed-in', true, '/home'],
    ['signed-out', false, undefined],
    ['signed-out', true, '/login'],
    ['signed-in', false, undefined],
    ['signed-in', true, '/home'],
    ['signed-in', true, undefined],
  ]) {
    status = nextStatus;
    focused = nextFocus;
    const entry = EntryScreen();
    assert.equal(entry.type, 'Screen');
    assert.equal(entry.props.children[2].props.label,
      status === 'restoring' ? 'Restoring your session…' : 'Opening FoodBridge…');
    pendingEffect?.();
    pendingEffect = undefined;
    assert.deepEqual(paths.splice(0), path ? [path] : []);
  }
});

function createTabs(role) {
  const layout = readLayout(showcase + '_layout.tsx', role).default();
  const { backBehavior, UNSTABLE_router, children } = layout.props;
  const routes = children.filter(({ props }) => props.guard).map(({ props }) => props.children.props.name);
  const base = TabRouter({ backBehavior });
  const tabs = { ...base, ...UNSTABLE_router(base) };
  let state = begin('tab', routes);
  const dispatch = (action) => {
    const result = tabs.getStateForAction(state, action, routerOptions);
    if (isActionHandled(result)) state = result.state;
    return isActionHandled(result);
  };
  return { layout, routes, dispatch, getState: () => state, seed: (restored) => { state = restored; },
    canGoBack: () => isActionHandled(tabs.getStateForAction(state, back, routerOptions)) };
}

const installedBackButton = readFileSync(new URL(
  '../node_modules/expo-router/build/fork/useBackButton.native.js', import.meta.url,
), 'utf8');
function androidBack(tabs) {
  const listeners = new Set();
  let cleanup;
  const { useBackButton: mountBack } = loadModule(installedBackButton, (name) => ({
    react: { useEffect: (effect) => { cleanup = effect(); } },
    'react-native': { BackHandler: { addEventListener(event, callback) {
      assert.equal(event, 'hardwareBackPress');
      listeners.add(callback);
      return { remove: () => listeners.delete(callback) };
    } } },
    '../react-navigation/native': { CommonActions: { goBack: () => back } },
  })[name]);
  mountBack({ current: { canGoBack: tabs.canGoBack, dispatchSync: tabs.dispatch } });
  return { press: () => [...listeners].reverse().some((callback) => callback()),
    count: () => listeners.size, remove: () => cleanup() };
}

for (const [role, visits] of [
  ['DONOR', [donations, history, 'profile']],
  ['DONOR', ['profile', history, donations]],
  ['DONOR', ['profile']],
  ['DONOR', [history]],
  ['RECIPIENT', ['profile']],
  ['RECIPIENT', [browse, pickups, 'profile']],
  ['RECIPIENT', ['profile', pickups, browse]],
]) {
  test(role + ' Back follows ' + visits.join(' → ') + ' in reverse, then exits from the role root', () => {
    const tabs = createTabs(role);
    const hardware = androidBack(tabs);
    assert.equal(hardware.count(), 1);
    assert.equal(hardware.press(), false);
    for (const name of visits) assert.equal(tabs.dispatch(navigate(name, 'JUMP_TO')), true);
    assert.equal(active(tabs.getState()).name, visits.at(-1));
    for (const previous of [homeTab, ...visits.slice(0, -1)].reverse()) {
      assert.equal(hardware.press(), true);
      assert.equal(active(tabs.getState()).name, previous);
    }
    assert.equal(hardware.press(), false);
    hardware.remove();
    assert.equal(hardware.count(), 0);
  });
}

test('revisits are deduplicated, and tapping the role home clears tab history', () => {
  const tabs = createTabs('DONOR');
  for (const name of [history, 'profile', history, history]) tabs.dispatch(navigate(name));
  assert.equal(tabs.getState().history.length, 3);
  assert.equal(tabs.dispatch(back), true);
  assert.equal(active(tabs.getState()).name, 'profile');
  tabs.dispatch(navigate(homeTab));
  assert.equal(tabs.getState().history.length, 1);
  assert.equal(tabs.dispatch(back), false);
  tabs.dispatch(navigate(history));
  assert.equal(tabs.dispatch(back), true);
  assert.equal(active(tabs.getState()).name, homeTab);
});

test('a cold secondary entry or stale previous tab falls back to the current role home', () => {
  const donor = createTabs('DONOR');
  donor.seed({ ...begin('tab', donor.routes), routes: [{ key: 'direct', name: history }] });
  assert.equal(donor.dispatch(back), true);
  assert.equal(active(donor.getState()).name, homeTab);
  const recipient = createTabs('RECIPIENT');
  recipient.seed({ ...begin('tab', [...recipient.routes, history]), index: 1,
    routes: [{ key: 'old-donor', name: history }, { key: 'direct', name: 'profile' }],
    history: [{ type: 'route', key: 'old-donor' }, { type: 'route', key: 'direct' }] });
  assert.equal(recipient.dispatch(back), true);
  assert.equal(active(recipient.getState()).name, homeTab);
});

test('the next account starts with independent tabs and cannot return to a donor route', () => {
  const donor = createTabs('DONOR');
  donor.dispatch(navigate(history));
  assert.equal(donor.dispatch(navigate(browse)), false);
  const donorHardware = androidBack(donor);
  donorHardware.remove();
  assert.equal(donorHardware.press(), false);
  const recipient = createTabs('RECIPIENT');
  assert.notEqual(donor.layout.key, recipient.layout.key);
  assert.deepEqual(donor.routes, [homeTab, donations, history, 'profile']);
  assert.deepEqual(recipient.routes, [homeTab, browse, pickups, 'profile']);
  assert.equal(recipient.dispatch(navigate(history)), false);
  assert.equal(recipient.dispatch(back), false);
  const administrator = createTabs('ADMIN');
  assert.deepEqual(administrator.routes, [homeTab]);
  assert.equal(administrator.dispatch(back), false);

  const root = StackRouter({});
  const authenticated = { ...begin('stack', ['(app)', '(auth)']),
    routes: [{ key: '(app)', name: '(app)', state: donor.getState() }] };
  const signedOut = root.getStateForAction(authenticated, navigate('(auth)', 'REPLACE'), routerOptions).state;
  assert.deepEqual(signedOut.routes.map(({ name }) => name), ['(auth)']);
  assert.equal(root.getStateForAction(signedOut, back, routerOptions).state, undefined);
});

test('outer workflow screens preserve donor and recipient deep-link guards', () => {
  for (const role of ['DONOR', 'RECIPIENT']) {
    const { children } = readLayout('app/(app)/_layout.tsx', role).default().props;
    const protectedGroups = children.filter(({ type }) => type === Navigator.Protected);
    const donor = protectedGroups.find(({ props }) => Array.isArray(props.children));
    const manage = protectedGroups.find(({ props }) => props.children.props?.name === 'manage-organisation');
    const recipient = protectedGroups.find(({ props }) => props.children.props?.name === 'browse/[id]');
    const pickup = protectedGroups.find(({ props }) => props.children.props?.name === 'pickups/[id]');
    assert.deepEqual(donor.props.children.map(({ props }) => props.name),
      ['recipient-discovery/index', 'recipient-discovery/[id]', 'donations/new', 'donations/[id]/index', 'donations/[id]/edit']);
    assert.equal(donor.props.guard, role === 'DONOR');
    assert.equal(manage.props.guard, true);
    assert.equal(recipient.props.guard, role === 'RECIPIENT');
    assert.equal(pickup.props.guard, role === 'RECIPIENT');
  }
});

test('donation history, details, edit and post retain the expected stack predecessors', () => {
  const { anchor } = readLayout('app/(app)/_layout.tsx').unstable_settings;
  const detail = 'donations/[id]/index';
  const edit = 'donations/[id]/edit';
  const stack = StackRouter({ initialRouteName: anchor });
  const push = (state, name) => stack.getStateForAction(state, navigate(name, 'PUSH'), routerOptions).state;
  const pop = (state) => stack.getStateForAction(state, back, routerOptions).state;
  const home = begin('stack', [anchor, detail, edit, 'donations/new', 'browse/[id]', 'manage-organisation']);
  assert.equal(active(pop(push(home, 'donations/new'))).name, anchor);
  for (const tab of [donations, history]) {
    const tabs = createTabs('DONOR');
    tabs.dispatch(navigate(tab));
    const list = { ...home, routes: [{ ...home.routes[0], state: tabs.getState() }] };
    const opened = push(list, detail);
    assert.equal(active(pop(push(opened, edit))).name, detail);
    assert.equal(active(active(pop(opened)).state).name, tab);
  }
  assert.equal(active(pop(push(home, 'browse/[id]'))).name, anchor);
  const fromProfile = createTabs('DONOR');
  fromProfile.dispatch(navigate('profile'));
  const profile = { ...home, routes: [{ ...home.routes[0], state: fromProfile.getState() }] };
  assert.equal(active(active(pop(push(profile, 'manage-organisation'))).state).name, 'profile');
});

test('Expo resolves the same public paths, anchors donation deep links and emits no deprecated setting warning', (t) => {
  const warning = t.mock.method(console, 'warn', () => {});
  const context = (path) => path.endsWith('/_layout.tsx') ? readLayout('app/' + path) : { default: () => null };
  context.keys = () => readdirSync(app, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && entry.name.endsWith('.tsx'))
    .map((entry) => './' + relative(app, join(entry.parentPath, entry.name)).replaceAll('\\', '/'));
  const tree = getRoutes(context, { platform: 'android', skipGenerated: true });
  function readAnchors(node) {
    getLayoutAnchor(node);
    node.children.forEach(readAnchors);
  }
  readAnchors(tree);
  const config = getReactNavigationConfig(tree, false);
  const tabState = (path) => active(active(getStateFromPath(path, config)).state).state;

  assert.equal(active(tabState('/home')).name, homeTab);
  assert.equal(active(tabState('/profile')).name, 'profile');
  assert.equal(active(tabState('/browse')).name, browse);
  assert.equal(active(tabState('/pickups')).name, pickups);
  const pickupStack = active(getStateFromPath('/pickups/57956300-a495-48b7-ad9f-4442b035ec01', config)).state;
  assert.equal(active(pickupStack).name, 'pickups/[id]');
  assert.equal(active(tabState('/donations/history')).name, history);
  const appStack = active(getStateFromPath('/donations/57956300-a495-48b7-ad9f-4442b035ec01/edit', config)).state;
  assert.equal(active(appStack).name, 'donations/[id]/edit');
  const authenticated = tree.children.find(({ route }) => route === '(app)');
  assert.equal(getLayoutAnchor(authenticated), '(showcase)');
  assert.equal(getLayoutAnchor(authenticated.children.find(({ route }) => route === '(showcase)')), undefined);
  assert.equal(warning.mock.calls.some(({ arguments: args }) =>
    args.some((arg) => String(arg).includes('initialRouteName'))), false);
});

test('the shared bar follows the active route, declares accessible labels, and keeps role order', () => {
  const { colors } = readComponent('constants/theme.ts', require);
  const { RoleBottomBar } = readComponent('components/role-bottom-bar.tsx', (name) => {
    if (name === '@expo/vector-icons/MaterialIcons') return { default: 'MaterialIcon' };
    if (name === 'react-native') return { Pressable: 'Pressable', Text: 'Text', View: 'View',
      StyleSheet: { create: (styles) => styles, hairlineWidth: 1 } };
    if (name.endsWith('/theme')) return { colors };
    return require(name);
  });
  const routes = [browse, donations, 'profile', history, pickups, homeTab].map((name) => ({ key: name, name }));
  const calls = [];
  const props = { state: { index: 2, routes }, descriptors: {}, insets: { bottom: 24, left: 2, right: 3 },
    emitter: { emit: (event) => { calls.push(event.type); return { defaultPrevented: false }; } },
    navigateToTab: (key) => calls.push(key) };
  const donor = RoleBottomBar({ ...props, visibleTabs: navigationPolicy.roleTabs('DONOR') });
  const children = donor.props.children;
  assert.equal(donor.props.accessibilityRole, 'tablist');
  assert.equal(donor.props.style.at(-1).paddingBottom, 29);
  assert.deepEqual(children.map(({ props }) => props.accessibilityLabel), ['Home', 'Donations', 'History', 'Profile']);
  assert.deepEqual(children.map(({ props }) => props.accessibilityState.selected), [false, false, false, true]);
  assert.equal(children[3].props.children[0].props.style[1].backgroundColor, colors.soft);
  assert.equal(children[3].props.children[1].props.style[1].fontWeight, '700');
  children[3].props.onPress();
  children[2].props.onPress();
  assert.deepEqual(calls, ['tabPress', 'tabPress', history]);
  const recipient = RoleBottomBar({ ...props, state: { index: 0, routes }, visibleTabs: navigationPolicy.roleTabs('RECIPIENT') });
  assert.deepEqual(recipient.props.children.map(({ props }) => [props.accessibilityLabel, props.accessibilityState.selected]),
    [['Home', false], ['Browse', true], ['Pickups', false], ['Profile', false]]);
});
