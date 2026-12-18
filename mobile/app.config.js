module.exports = ({ config }) => {
  const mapsKey = process.env.FOODBRIDGE_ANDROID_MAPS_KEY?.trim();
  if (process.env.FOODBRIDGE_ANDROID_RELEASE === '1') {
    const api = process.env.EXPO_PUBLIC_API_BASE_URL?.trim();
    if (!isHostedApi(api)) {
      throw new Error('The Android release requires an HTTPS FoodBridge API URL.');
    }
    if (!mapsKey) throw new Error('The Android release requires a restricted Google Maps SDK key.');
  }
  if (!mapsKey) return config;

  return {
    ...config,
    plugins: [...(config.plugins ?? []), ['react-native-maps', { androidGoogleMapsApiKey: mapsKey }]],
  };
};

function isHostedApi(value) {
  if (!/^https:\/\/[a-z0-9.-]+(?::[0-9]{1,5})?\/api\/v1\/?$/.test(value ?? '')) {
    return false;
  }
  try {
    const url = new URL(value);
    return url.protocol === 'https:' &&
      /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*$/.test(url.hostname) &&
      !/\.(localhost|local|internal|invalid|test|example)$/.test(url.hostname) &&
      /^\/api\/v1\/?$/.test(url.pathname) &&
      !url.username && !url.password && !url.search && !url.hash;
  } catch {
    return false;
  }
}
