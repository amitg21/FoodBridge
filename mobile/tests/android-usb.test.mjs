import assert from 'node:assert/strict';
import test from 'node:test';

import { syncAndroid } from '../scripts/start-android-usb.mjs';

const list = ['reverse', '--list'];
const metro = ['reverse', 'tcp:8081', 'tcp:8081'];
const api = ['reverse', 'tcp:8000', 'tcp:8000'];
const launch = ['shell', 'am', 'start', '-W', '-a', 'android.intent.action.VIEW', '-d', 'exp://127.0.0.1:8081', '-p', 'host.exp.exponent'];
const mapped = 'UsbFfs tcp:8081 tcp:8081\r\nUsbFfs tcp:8000 tcp:8000\r\n';

function device(mappings, launchResult = 'Status: ok\r\n') {
  const calls = [];
  const adb = async (...args) => {
    calls.push(args);
    if (args[1] === '--list') return mappings;
    return args[0] === 'shell' ? launchResult : '';
  };
  return { adb, calls };
}

test('a fresh USB connection adds both forwards and opens the exact Expo Go URL', async () => {
  const { adb, calls } = device('');
  assert.equal(await syncAndroid(adb, false), true);
  assert.deepEqual(calls, [list, metro, api, launch]);
});

test('a healthy connection opens once and then leaves the current screen alone', async () => {
  const { adb, calls } = device(mapped);
  assert.equal(await syncAndroid(adb, false), true);
  assert.equal(await syncAndroid(adb, true), false);
  assert.deepEqual(calls, [list, launch, list]);
});

test('a missing or incorrect mapping is repaired before reopening the app', async () => {
  const { adb, calls } = device('UsbFfs tcp:8081 tcp:8080\nUsbFfs tcp:8000 tcp:8000');
  assert.equal(await syncAndroid(adb, true), true);
  assert.deepEqual(calls, [list, metro, launch]);
});

test('a failed Android launch is surfaced for retry', async () => {
  const { adb } = device(mapped, 'Error: Activity not started');
  await assert.rejects(syncAndroid(adb, false), /Expo Go could not open/);
});
