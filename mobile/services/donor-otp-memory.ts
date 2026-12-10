import { canPresentPickupCode } from './reservations-api.ts';
import type { PickupOtpStatus } from './reservations-api.ts';
import type { SupplyDemandError } from './supply-demand-errors.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

type IssuedCode = { issuance_id: string; expires_at: string; code: string | null };

export function isPickupOtpRevoked(code: SupplyDemandError['code']) {
  return code === 'FORBIDDEN' || code === 'NOT_FOUND' || code === 'ORGANISATION_STATE_CONFLICT' ||
    code === 'RESERVATION_STATE_CONFLICT' || code === 'OTP_STALE' || code === 'OTP_EXPIRED';
}

export function createDonorOtpMemory(isCurrent: (scope: OrganisationScope) => boolean) {
  type Entry = {
    accountId: string; organisationId: string; receipt: IssuedCode;
    expires: () => boolean; expiry: ReturnType<typeof setTimeout>;
    validation?: { generation: number; scope: OrganisationScope };
  };
  const entries = new Map<string, Entry>();
  const listeners = new Set<() => void>();
  let generation = 0;
  let foreground = false;
  const notify = () => { for (const listener of listeners) listener(); };
  const keyFor = (scope: OrganisationScope, id: string) =>
    JSON.stringify([scope.apiScope, scope.accountId, scope.organisationId, id]);
  const get = (scope: OrganisationScope, id: string) => {
    const entry = entries.get(keyFor(scope, id));
    return foreground && isCurrent(scope) && entry?.validation?.scope === scope &&
      entry.validation.generation === generation && !entry.expires() ? entry.receipt : undefined;
  };
  function remove(key: string, entry: Entry) {
    if (entries.get(key) !== entry) return;
    clearTimeout(entry.expiry);
    entries.delete(key);
    notify();
  }
  function discard(scope: OrganisationScope, id: string) {
    if (!isCurrent(scope)) return;
    const key = keyFor(scope, id);
    const entry = entries.get(key);
    if (entry) remove(key, entry);
  }
  function hide() {
    generation += 1;
    notify();
  }
  function clear() {
    for (const entry of entries.values()) clearTimeout(entry.expiry);
    entries.clear();
    hide();
  }
  return {
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    setForeground(value: boolean) {
      if (foreground === value) return;
      foreground = value;
      for (const [key, entry] of entries) {
        if (entry.expires()) remove(key, entry);
      }
      hide();
    },
    clear, hide, get, discard,
    retainOrganisation(accountId: string, organisationId: string | undefined) {
      for (const [key, entry] of entries) {
        if (entry.accountId === accountId && entry.organisationId !== organisationId) remove(key, entry);
      }
    },
    ticket(scope: OrganisationScope) {
      const version = generation;
      return () => foreground && version === generation && isCurrent(scope);
    },
    remember(scope: OrganisationScope, status: PickupOtpStatus, receipt: IssuedCode, now: number, valid: () => boolean) {
      if (!foreground || !isCurrent(scope) || !valid() || !canPresentPickupCode(receipt, status, now)) return;
      discard(scope, status.id);
      const key = keyFor(scope, status.id);
      const remaining = Date.parse(receipt.expires_at) - now;
      const wallDeadline = Date.now() + remaining;
      const monotonicDeadline = performance.now() + remaining;
      const expires = () => Date.now() >= wallDeadline || performance.now() >= monotonicDeadline;
      const expiry = setTimeout(() => remove(key, entry), remaining);
      const entry = { accountId: scope.accountId, organisationId: scope.organisationId,
        receipt, expires, expiry, validation: { generation, scope } };
      entries.set(key, entry);
      notify();
    },
    reconcile(scope: OrganisationScope, status: PickupOtpStatus, now: number, valid: () => boolean) {
      if (!foreground || !isCurrent(scope) || !valid()) return;
      const key = keyFor(scope, status.id);
      const entry = entries.get(key);
      if (!entry) return;
      const { receipt } = entry;
      if (entry.expires() || status.state !== 'CURRENT' || receipt.issuance_id !== status.issuance_id ||
        receipt.expires_at !== status.expires_at || now >= Date.parse(receipt.expires_at)) {
        remove(key, entry);
      } else {
        const eligible = canPresentPickupCode(receipt, status, now);
        if (eligible && entry.validation?.scope === scope && entry.validation.generation === generation) return;
        entry.validation = eligible ? { generation, scope } : undefined;
        notify();
      }
    },
  };
}
