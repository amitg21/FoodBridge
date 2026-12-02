import * as SecureStore from 'expo-secure-store';

import type { SessionStorage } from './session';

const key = 'foodbridge.refresh.v1';
const options = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };

export function createSecureSessionStorage(apiUrl: string | undefined): SessionStorage {
  const scope = apiUrl?.trim().replace(/\/$/, '') ?? '';
  return {
    async read() {
      if (!(await SecureStore.isAvailableAsync())) throw new Error('Secure storage unavailable.');
      const raw = await SecureStore.getItemAsync(key, options);
      if (raw === null) return null;
      try {
        const value: unknown = JSON.parse(raw);
        if (typeof value === 'object' && value !== null && 'scope' in value && value.scope === scope &&
            'refreshToken' in value && typeof value.refreshToken === 'string') return value.refreshToken;
      } catch {
        // The session controller clears unreadable records.
      }
      return '';
    },
    write(refreshToken) {
      return SecureStore.setItemAsync(key, JSON.stringify({ scope, refreshToken }), options);
    },
    async clear() {
      try {
        await SecureStore.deleteItemAsync(key, options);
      } catch {
        // Overwrite any surviving credential if the platform cannot delete the entry.
        await SecureStore.setItemAsync(key, '', options);
      }
    },
  };
}
