import { fetch } from 'expo/fetch';
import { createContext, useContext, useEffect, useState, useSyncExternalStore } from 'react';
import type { ReactNode } from 'react';

import { createAuthApi } from './auth-api';
import type { AuthApi } from './auth-api';
import { createSecureSessionStorage } from './secure-session-storage';
import { createSession } from './session';
import type { Session } from './session';

const AuthContext = createContext<{ api: AuthApi; session: Session } | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [value] = useState(() => {
    const url = process.env.EXPO_PUBLIC_API_BASE_URL;
    const api = createAuthApi(url, { development: __DEV__, fetcher: fetch });
    return { api, session: createSession(api, createSecureSessionStorage(url)) };
  });
  useEffect(() => { void value.session.restore(); }, [value]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useSession() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('Missing session provider.');
  const state = useSyncExternalStore(context.session.subscribe, context.session.getSnapshot);
  return { ...context, state };
}
