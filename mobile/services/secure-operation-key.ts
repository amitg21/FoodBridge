import { requireOptionalNativeModule } from 'expo';
import { Platform } from 'react-native';

type NativeCrypto = { randomUUID?: () => unknown };
const uuidV4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function generateOperationKey(): string {
  // SDK 58 Expo Go on Android bundles ExpoCrypto, which calls java.util.UUID.randomUUID().
  if (Platform.OS === 'android') {
    const crypto = requireOptionalNativeModule<NativeCrypto>('ExpoCrypto');
    const key = crypto?.randomUUID?.();
    if (typeof key === 'string' && uuidV4.test(key)) return key;
  }
  throw new Error('Secure operation keys are unavailable on this device.');
}
