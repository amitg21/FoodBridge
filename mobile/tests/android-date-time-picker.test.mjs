import assert from 'node:assert/strict';
import { createRequire, registerHooks } from 'node:module';
import test from 'node:test';

const source = new URL('../services/android-date-time-picker.ts', import.meta.url).href;
const stub = 'data:text/javascript,' + encodeURIComponent(`
export const Platform = { OS: 'android' };
export const modules = new Map();
export const TurboModuleRegistry = { get: (name) => modules.get(name) };
`);
const registration = registerHooks({
  resolve(specifier, context, next) {
    if (specifier === 'react-native' && context.parentURL === source) return { url: stub, shortCircuit: true };
    return next(specifier, context);
  },
});
const { openAndroidPicker, dismissAndroidPicker } = await import(source);
registration.deregister();
const { modules } = await import(stub);

test('standalone Android declares the same date and time picker version as Expo Go', () => {
  const require = createRequire(import.meta.url);
  const picker = '@react-native-community/datetimepicker';
  const manifest = require('../package.json');
  const expoModules = require('expo/bundledNativeModules.json');
  assert.ok(expoModules[picker]);
  assert.equal(manifest.dependencies[picker], expoModules[picker]);
});

test('picker opens the SDK 58 calendar and clock with the confirmed wall time payload', async () => {
  const seed = Date.UTC(2026, 11, 7, 14, 30);
  const calls = [];
  for (const [mode, name, action] of [
    ['date', 'RNCDatePicker', 'dateSetAction'],
    ['time', 'RNCTimePicker', 'timeSetAction'],
  ]) {
    modules.set(name, {
      async open(options) { calls.push([name, options]); return { action, timestamp: seed, utcOffset: 0 }; },
      async dismiss() { calls.push([name, 'dismiss']); },
    });
    assert.equal(await openAndroidPicker(mode, seed), seed);
    await dismissAndroidPicker(mode);
  }
  const expected = { value: seed, display: 'default', timeZoneName: 'UTC' };
  assert.deepEqual(calls, [
    ['RNCDatePicker', expected], ['RNCDatePicker', 'dismiss'],
    ['RNCTimePicker', expected], ['RNCTimePicker', 'dismiss'],
  ]);
});

test('cancelled, unsupported and unexpected native results never select a time', async () => {
  const seed = Date.UTC(2026, 11, 7);
  modules.delete('RNCTimePicker');
  await assert.rejects(openAndroidPicker('time', seed), /unavailable/);
  modules.set('RNCTimePicker', { open: async () => ({ action: 'dismissedAction' }) });
  assert.equal(await openAndroidPicker('time', seed), undefined);
  modules.set('RNCTimePicker', { open: async () => ({ action: 'timeSetAction', timestamp: seed, utcOffset: 60 }) });
  await assert.rejects(openAndroidPicker('time', seed), /Invalid native selection/);
});
