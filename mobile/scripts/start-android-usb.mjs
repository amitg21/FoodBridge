import { execFile, spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { promisify } from 'node:util';

const mobile = fileURLToPath(new URL('../', import.meta.url));
const metroOrigin = 'http://127.0.0.1:8081';
const expoUrl = 'exp://127.0.0.1:8081';
const api = 'http://127.0.0.1:8000/api/v1';
const ports = ['tcp:8081', 'tcp:8000'];
const runFile = promisify(execFile);

export async function syncAndroid(adb, opened) {
  const mappings = (await adb('reverse', '--list')).trim().split(/\r?\n/).map((line) =>
    line.trim().split(/\s+/).slice(-2).join(' '));
  const missing = ports.filter((port) => !mappings.includes(`${port} ${port}`));
  for (const port of missing) await adb('reverse', port, port);

  if (opened && missing.length === 0) return false;
  const result = await adb('shell', 'am', 'start', '-W', '-a', 'android.intent.action.VIEW',
    '-d', expoUrl, '-p', 'host.exp.exponent');
  if (!/^Status: ok\s*$/m.test(result)) {
    throw new Error('Expo Go could not open. Install the SDK 58 Android version and unlock your phone.');
  }
  return true;
}

async function metroReady() {
  let response;
  try {
    response = await fetch(`${metroOrigin}/`, {
      headers: { 'expo-platform': 'android', 'expo-protocol-version': '0', Accept: 'application/expo+json' },
      signal: AbortSignal.timeout(4000),
    });
  } catch (error) {
    if (error.cause?.code === 'ECONNREFUSED') return false;
    throw error;
  }
  const manifest = response.ok ? await response.json().catch(() => null) : null;
  if (manifest?.extra?.expoClient?.slug !== 'foodbridge' ||
      !manifest.launchAsset?.url?.startsWith(`${metroOrigin}/`)) {
    throw new Error('Port 8081 is serving a different project or address. Stop the old Metro terminal and run this command again.');
  }
  return true;
}

async function start() {
  const executable = process.platform === 'win32' ? 'adb.exe' : 'adb';
  const sdkRoots = [process.env.ANDROID_HOME, process.env.ANDROID_SDK_ROOT];
  if (process.env.LOCALAPPDATA) sdkRoots.push(join(process.env.LOCALAPPDATA, 'Android', 'Sdk'));
  const adbPath = sdkRoots.filter(Boolean).map((root) => join(root, 'platform-tools', executable))
    .find((path) => existsSync(path)) ?? executable;
  const adb = async (...args) => {
    const { stdout } = await runFile(adbPath, ['-d', ...args], { timeout: 8000, windowsHide: true });
    return stdout;
  };
  const expo = join(mobile, 'node_modules', 'expo', 'bin', 'cli');
  if (!existsSync(expo)) throw new Error('Install FoodBridge’s locked mobile dependencies with npm ci from mobile/.');

  let metro;
  let metroError;
  let stopping = false;
  const stop = () => {
    stopping = true;
    metro?.kill();
  };
  process.once('SIGINT', stop);
  process.once('SIGTERM', stop);
  try {
    if (await metroReady()) {
      console.log('Using FoodBridge’s running Metro server on port 8081.');
    } else {
      metro = spawn(process.execPath, [expo, 'start', '--go', '--localhost', '--port', '8081', '--clear'], {
        cwd: mobile,
        stdio: 'inherit',
        env: { ...process.env, EXPO_PUBLIC_API_BASE_URL: api, EXPO_PACKAGER_PROXY_URL: metroOrigin, EXPO_OFFLINE: '1' },
      });
      metro.once('error', (error) => { metroError = error; });
      metro.once('exit', (code) => { metroError = new Error(`Metro stopped (exit ${code ?? 'signal'}).`); });
      for (let attempt = 0; !stopping; attempt += 1) {
        if (metroError) throw metroError;
        if (await metroReady()) break;
        if (attempt === 44) throw new Error('Metro did not start within 45 seconds. Check the output above.');
        await delay(1000);
      }
    }

    const backend = await fetch(`${api}/health`, { signal: AbortSignal.timeout(2500) }).catch(() => null);
    if (!backend?.ok && !stopping) console.warn('FastAPI is unavailable on port 8000. Start Uvicorn for sign-in and pickups.');
    let opened = false;
    let previousError = '';
    while (!stopping) {
      if (metroError) throw metroError;
      try {
        if (await syncAndroid(adb, opened)) console.log(`USB forwarding is ready. Opened FoodBridge at ${expoUrl}.`);
        opened = true;
        previousError = '';
      } catch (error) {
        opened = false;
        const message = error.code === 'ENOENT' ? 'ADB was not found. Check Android SDK Platform-Tools and PATH.' :
          error.stderr?.trim() || error.message;
        if (message !== previousError) console.warn(`Waiting for an authorised USB phone. ${message}`);
        previousError = message;
      }
      await delay(2500);
    }
  } finally {
    stop();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  start().catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
