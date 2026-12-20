const excludedMap = process.env.FOODBRIDGE_ANDROID_RELEASE === '1'
  ? 'react-native-maps'
  : '@maplibre/maplibre-react-native';

module.exports = { dependencies: { [excludedMap]: { platforms: { android: null } } } };
