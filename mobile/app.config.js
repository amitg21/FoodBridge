module.exports = ({ config }) => {
  const mapsKey = process.env.FOODBRIDGE_ANDROID_MAPS_KEY?.trim();
  if (process.env.FOODBRIDGE_ANDROID_RELEASE === '1') {
    if (config.android?.package !== 'com.amitg21.foodbridge') {
      throw new Error('The Android release requires the FoodBridge package ID.');
    }
    const api = process.env.EXPO_PUBLIC_API_BASE_URL?.trim();
    if (!isHostedApi(api)) {
      throw new Error('The Android release requires an HTTPS FoodBridge API URL.');
    }
    return {
      ...config,
      android: {
        ...config.android,
        versionCode: 7,
        blockedPermissions: [...new Set([
          ...(config.android.blockedPermissions ?? []),
          'android.permission.ACCESS_COARSE_LOCATION',
          'android.permission.ACCESS_FINE_LOCATION',
        ])],
      },
      plugins: [
        ...(config.plugins ?? []),
        '@maplibre/maplibre-react-native',
        './plugins/with-release-android.cjs',
      ],
    };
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
