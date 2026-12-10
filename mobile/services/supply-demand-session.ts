import { isOrganisationRole } from './auth-api.ts';
import type { AuthApi, Membership } from './auth-api.ts';
import { ApiError } from './api.ts';
import { SessionError } from './session.ts';
import type { Session } from './session.ts';
import { supplyDemandAccess } from './supply-demand-access.ts';

export type OrganisationScope = Readonly<{
  epoch: number;
  accountId: string;
  organisationId: string;
  apiScope: string;
}>;

export function createOrganisationScope(
  session: Pick<Session, 'getSnapshot' | 'subscribe' | 'authorized'>,
  apiScope: string,
  ownOrganisation: AuthApi['ownOrganisation'],
) {
  let epoch = 0;
  let request = 0;
  let scope: OrganisationScope | null = null;
  let membership: Membership | null = null;
  let fresh = false;
  let identity: string | undefined;
  const listeners = new Set<() => void>();
  const accessListeners = new Set<() => void>();
  const membershipListeners = new Set<(accountId: string, membership: Membership | null) => void>();

  function invalidate() {
    epoch += 1;
    scope = null;
    membership = null;
    fresh = false;
    for (const notify of listeners) notify();
  }

  function updateIdentity() {
    const current = session.getSnapshot();
    const next = current.status === 'signed-in' ? `${current.account.id}/${current.account.role}` : undefined;
    if (next !== identity) {
      identity = next;
      request += 1;
      invalidate();
    }
  }

  function assertScope(expected: OrganisationScope) {
    if (scope !== expected) throw new SessionError('The organisation session changed.');
  }

  return {
    connect() {
      updateIdentity();
      const unsubscribe = session.subscribe(updateIdentity);
      return () => {
        unsubscribe();
        identity = undefined;
        request += 1;
        invalidate();
      };
    },
    current: () => scope,
    membership: () => ({ value: membership, fresh }),
    subscribeInvalidation(notify: () => void) {
      listeners.add(notify);
      return () => { listeners.delete(notify); };
    },
    subscribeAccessChange(notify: () => void) {
      accessListeners.add(notify);
      return () => { accessListeners.delete(notify); };
    },
    subscribeMembership(notify: (accountId: string, membership: Membership | null) => void) {
      membershipListeners.add(notify);
      return () => { membershipListeners.delete(notify); };
    },
    async refresh() {
      const serial = ++request;
      fresh = false;
      const value = await session.authorized(ownOrganisation).catch((error: unknown) => {
        if (serial === request) for (const notify of accessListeners) notify();
        throw error;
      });
      if (serial !== request) throw new SessionError('A newer organisation lookup replaced this one.');
      const state = session.getSnapshot();
      const accepted = state.status === 'signed-in' && isOrganisationRole(state.account.role) &&
        value?.organisation.type === state.account.role ? value : null;
      const accessChanged = scope?.organisationId === accepted?.organisation.id && membership && accepted &&
        (membership.membership_role !== accepted.membership_role ||
          membership.organisation.verification_status !== accepted.organisation.verification_status ||
          membership.organisation.verification_version !== accepted.organisation.verification_version);
      if (scope && scope.organisationId !== accepted?.organisation.id) invalidate();
      if (!scope && accepted && state.status === 'signed-in') {
        scope = Object.freeze({
          epoch, accountId: state.account.id, organisationId: accepted.organisation.id, apiScope,
        });
      }
      membership = accepted;
      fresh = true;
      if (accessChanged) for (const notify of accessListeners) notify();
      if (state.status === 'signed-in') {
        for (const notify of membershipListeners) notify(state.account.id, accepted);
      }
      return { scope, membership };
    },
    isCurrent: (expected: OrganisationScope) => scope === expected,
    async authorized<T>(
      expected: OrganisationScope, action: (token: string) => Promise<T>,
      write?: 'donations' | 'requests' | 'locations' | 'reservations',
    ) {
      assertScope(expected);
      const value = await session.authorized((token) => {
        assertScope(expected);
        if (write) {
          const state = session.getSnapshot();
          const access = supplyDemandAccess(state.status === 'signed-in' ? state.account : null, membership, fresh);
          const permitted = {
            donations: access.canWriteDonations, requests: access.canWriteRequests, locations: access.canCreateLocation,
            reservations: access.canWriteRequests,
          };
          if (!permitted[write]) throw new ApiError('http', 'Refresh organisation access.', 403, 'FORBIDDEN');
        }
        return action(token);
      });
      assertScope(expected);
      return value;
    },
  };
}

export type OrganisationSession = ReturnType<typeof createOrganisationScope>;
