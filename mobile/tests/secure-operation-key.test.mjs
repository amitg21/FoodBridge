import assert from 'node:assert/strict';
import { createRequire, registerHooks } from 'node:module';
import test from 'node:test';

import { createMutationController, mutationIntent } from '../services/mutation-controller.ts';
import { id, scope } from './supply-demand-fixtures.mjs';

const source = new URL('../services/secure-operation-key.ts', import.meta.url).href;
const fixture = (code) => `data:text/javascript,${encodeURIComponent(code)}`;
const expo = fixture(`
export const native = { value: null, lookups: [] };
export function requireOptionalNativeModule(name) {
  native.lookups.push(name);
  return native.value;
}
`);
const reactNative = fixture("export const Platform = { OS: 'android' };");
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL === source && specifier === 'expo') return { url: expo, shortCircuit: true };
    if (context.parentURL === source && specifier === 'react-native') return { url: reactNative, shortCircuit: true };
    return next(specifier, context);
  },
});
const { generateOperationKey } = await import(source);
hooks.deregister();
const { native } = await import(expo);
const { Platform } = await import(reactNative);

test('standalone Android declares and locks the SDK-matched Expo Crypto module', () => {
  const require = createRequire(import.meta.url);
  const moduleName = 'expo-crypto';
  const recommended = require('expo/bundledNativeModules.json')[moduleName];
  const pinned = require('../package.json').dependencies[moduleName];
  const { packages } = require('../package-lock.json');
  assert.ok(recommended);
  assert.equal(pinned, recommended.replace(/^~/, ''));
  assert.equal(packages[''].dependencies[moduleName], pinned);
  assert.equal(packages[`node_modules/${moduleName}`].version, pinned);
});

test('production key source calls the Android ExpoCrypto module and supplies its UUID to the controller', async () => {
  native.lookups.length = 0;
  native.value = { randomUUID: () => id };
  const controller = createMutationController({ isCurrent: () => true, subscribeInvalidation: () => () => {} }, generateOperationKey);
  const intent = mutationIntent(scope, 'donations', 'create', '/donations', '{}', async (_body, key) => key);
  assert.deepEqual(await controller.submit(intent), { status: 'succeeded', result: id });
  assert.deepEqual(native.lookups, ['ExpoCrypto']);
});

test('missing, malformed and throwing native sources fail closed before dispatch', async () => {
  for (const crypto of [null, {}, { randomUUID: () => false }, { randomUUID: () => id.replace('-41cb', '-11cb') },
    { randomUUID: () => { throw new Error('synthetic native failure'); } }]) {
    native.value = crypto;
    const controller = createMutationController({ isCurrent: () => true, subscribeInvalidation: () => () => {} }, generateOperationKey);
    const intent = mutationIntent(scope, 'requests', 'cancel', '/requests', '{}', async () => assert.fail('unexpected dispatch'));
    assert.equal((await controller.submit(intent)).status, 'rejected');
  }
});

test('web cannot resolve the Android-only native key source', () => {
  Platform.OS = 'web';
  native.value = { randomUUID: () => id };
  native.lookups.length = 0;
  try {
    assert.throws(generateOperationKey, /Secure operation keys are unavailable/);
    assert.deepEqual(native.lookups, []);
  } finally {
    Platform.OS = 'android';
  }
});
