const path = require('node:path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);

if (process.env.FOODBRIDGE_ANDROID_RELEASE === '1') {
  const googleMap = path.join(__dirname, 'components', 'geography-map');
  const mapLibre = path.join(__dirname, 'components', 'geography-map.maplibre.tsx');
  const defaultResolveRequest = config.resolver.resolveRequest;

  config.resolver.resolveRequest = (context, moduleName, platform) => {
    const useMapLibre = platform === 'android' && moduleName === './geography-map' &&
      path.resolve(path.dirname(context.originModulePath), moduleName) === googleMap;
    const resolveRequest = defaultResolveRequest ?? context.resolveRequest;
    return resolveRequest(context, useMapLibre ? mapLibre : moduleName, platform);
  };
}

module.exports = config;
