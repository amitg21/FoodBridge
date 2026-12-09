import { fetch } from 'expo/fetch';
import { createContext, useContext, useEffect, useState, useSyncExternalStore } from 'react';
import type { ReactNode } from 'react';

import { createAuthApi } from './auth-api';
import type { AuthApi } from './auth-api';
import { createSecureSessionStorage } from './secure-session-storage';
import { createSession } from './session';
import { createDonationsApi } from './donations-api';
import { createFoodRequestsApi } from './food-requests-api';
import { createLocationsApi } from './locations-api';
import { createReservationsApi } from './reservations-api';
import { createMutationController } from './mutation-controller';
import { generateOperationKey } from './secure-operation-key';
import { createSupplyDemandTransport } from './supply-demand-api';
import { createOrganisationScope } from './supply-demand-session';

function createProviderValue(url: string | undefined) {
  const options = { development: __DEV__, fetcher: fetch };
  const api: AuthApi = createAuthApi(url, options);
  const session = createSession(api, createSecureSessionStorage(url));
  const scope = createOrganisationScope(session, url?.trim().replace(/\/$/, '') ?? '', api.ownOrganisation);
  const transport = createSupplyDemandTransport(url, options, scope);
  return {
    api, session,
    supplyDemand: {
      scope,
      donations: createDonationsApi(transport),
      requests: createFoodRequestsApi(transport),
      locations: createLocationsApi(transport),
      reservations: createReservationsApi(transport),
      mutations: createMutationController(scope, generateOperationKey),
    },
  };
}

const AuthContext = createContext<ReturnType<typeof createProviderValue> | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [value] = useState(() => createProviderValue(process.env.EXPO_PUBLIC_API_BASE_URL));
  useEffect(() => {
    const detach = value.supplyDemand.scope.connect();
    void value.session.restore();
    return detach;
  }, [value]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useSession() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('Missing session provider.');
  const state = useSyncExternalStore(context.session.subscribe, context.session.getSnapshot);
  return { ...context, state };
}
