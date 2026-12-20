import assert from 'node:assert/strict';
import test from 'node:test';
import configure from '../app.config.js';

const config = {
  android: { package: 'com.amitg21.foodbridge', versionCode: 4, blockedPermissions: ['android.permission.CAMERA'] },
  plugins: ['expo-router'],
};

function configureBuild(t, { url, release, mapsKey }) {
  const settings = {
    FOODBRIDGE_ANDROID_RELEASE: release,
    EXPO_PUBLIC_API_BASE_URL: url,
    FOODBRIDGE_ANDROID_MAPS_KEY: mapsKey,
  };
  const original = Object.fromEntries(
    Object.keys(settings).map((name) => [name, process.env[name]]),
  );
  t.after(() => {
    for (const [name, value] of Object.entries(original)) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  });
  for (const [name, value] of Object.entries(settings)) {
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
  return (input = config) => configure({ config: input });
}

const hostedUrl = 'https://foodbridge-fixture.up.railway.app/api/v1';

test('standalone Android uses the accepted package and keyless MapLibre build', (t) => {
  const build = configureBuild(t, { release: '1', url: hostedUrl, mapsKey: 'synthetic-test-key' });
  const release = build();
  assert.equal(release.android.package, config.android.package);
  assert.equal(release.android.versionCode, 7);
  assert.deepEqual(release.android.blockedPermissions, [
    'android.permission.CAMERA',
    'android.permission.ACCESS_COARSE_LOCATION',
    'android.permission.ACCESS_FINE_LOCATION',
  ]);
  assert.deepEqual(release.plugins, ['expo-router', '@maplibre/maplibre-react-native', './plugins/with-release-android.cjs']);
});

test('Expo Go retains the original config with a local API', (t) => {
  const build = configureBuild(t, { url: 'http://127.0.0.1:8000/api/v1' });
  assert.equal(build(), config);
});

test('standalone Android rejects an unexpected package ID', (t) => {
  const build = configureBuild(t, { release: '1', url: hostedUrl });
  assert.throws(() => build({ android: { package: 'com.amitg21.other' } }), /requires the FoodBridge package ID/);
});

for (const url of [
  'http://foodbridge-fixture.up.railway.app/api/v1',
  'https://localhost:8000/api/v1',
  'https://127.1:8000/api/v1',
  'https://[::1]:8000/api/v1',
  'https://foodbridge-fixture.railway.internal/api/v1',
  'https://foodbridge-fixture.up.railway.app/api/v2',
  undefined,
]) {
  test('standalone Android rejects ' + url, (t) => {
    assert.throws(configureBuild(t, { release: '1', url }), /requires an HTTPS FoodBridge API URL/);
  });
}
