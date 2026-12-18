import assert from 'node:assert/strict';
import test from 'node:test';
import configure from '../app.config.js';

const config = { android: { package: 'com.amitg21.foodbridge' } };

function configureRelease(t, url, key = 'synthetic-test-key') {
  const settings = {
    FOODBRIDGE_ANDROID_RELEASE: '1',
    EXPO_PUBLIC_API_BASE_URL: url,
    FOODBRIDGE_ANDROID_MAPS_KEY: key,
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
  Object.assign(process.env, settings);
  return () => configure({ config });
}

test('standalone Android preserves the package and accepts the Railway HTTPS API', (t) => {
  const build = configureRelease(t, 'https://foodbridge-fixture.up.railway.app/api/v1');
  assert.equal(build().android.package, config.android.package);
});

for (const url of [
  'http://foodbridge-fixture.up.railway.app/api/v1',
  'https://localhost:8000/api/v1',
  'https://127.1:8000/api/v1',
  'https://[::1]:8000/api/v1',
  'https://foodbridge-fixture.railway.internal/api/v1',
  'https://foodbridge-fixture.up.railway.app/api/v2',
]) {
  test('standalone Android rejects ' + url, (t) => {
    assert.throws(configureRelease(t, url), /requires an HTTPS FoodBridge API URL/);
  });
}

test('the current standalone renderer still requires its Maps key', (t) => {
  const build = configureRelease(t, 'https://foodbridge-fixture.up.railway.app/api/v1', '');
  assert.throws(build, /requires a restricted Google Maps SDK key/);
});
