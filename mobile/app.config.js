module.exports = ({ config }) => {
  const mapsKey = process.env.FOODBRIDGE_ANDROID_MAPS_KEY?.trim();
  if (process.env.FOODBRIDGE_ANDROID_RELEASE === '1') {
    const api = process.env.EXPO_PUBLIC_API_BASE_URL?.trim();
    if (!api || !/^https:\/\/(?:[a-z0-9.-]+|\[[0-9a-f:]+\])(?::[0-9]{1,5})?\/api\/v1\/?$/i.test(api)) {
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
