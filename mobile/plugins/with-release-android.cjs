const { withAppBuildGradle } = require('expo/config-plugins');

const defaultConfig = /^    defaultConfig \{\r?$/m;
const windowsObjectPathLimit = 'arguments "-DCMAKE_OBJECT_PATH_MAX=255"';
const debugReleaseSigning = /^        release \{\r?\n(?:[ \t]*\/\/[^\n]*\n)*[ \t]+signingConfig signingConfigs\.debug[ \t]*\r?$/m;
const unsignedRelease = '            // Sign the completed APK separately with the owner\'s release key.';

module.exports = (config) => withAppBuildGradle(config, (mod) => {
  const { modResults } = mod;
  let gradle = modResults.contents;
  if (modResults.language !== 'groovy' || !defaultConfig.test(gradle)) {
    throw new Error('The FoodBridge Android release requires the generated Expo Gradle template.');
  }

  const newline = gradle.includes('\r\n') ? '\r\n' : '\n';
  if (!gradle.includes(windowsObjectPathLimit)) {
    gradle = gradle.replace(defaultConfig, () => [
      '    defaultConfig {',
      '        externalNativeBuild {',
      '            cmake {',
      '                ' + windowsObjectPathLimit,
      '            }',
      '        }',
    ].join(newline));
  }
  if (debugReleaseSigning.test(gradle)) {
    gradle = gradle.replace(debugReleaseSigning, () => ['        release {', unsignedRelease].join(newline));
  } else if (!gradle.includes(['        release {', unsignedRelease].join(newline))) {
    throw new Error('Review release signing in the generated Expo Gradle template.');
  }
  modResults.contents = gradle;
  return mod;
});
