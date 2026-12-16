import { createApiClient } from './api.ts';
import type { ResponseMetadata } from './api.ts';
import { invalidContract, object, utc, uuid } from './supply-demand-contracts.ts';
import type { CancellationReceipt, CreationReceipt, Receipt } from './supply-demand-contracts.ts';
import type { OrganisationScope, OrganisationSession } from './supply-demand-session.ts';
import { losesReadScope, supplyDemandError } from './supply-demand-errors.ts';

type TransportOptions = { development: boolean; fetcher?: typeof fetch; timeoutMs?: number; onUnavailable?: () => void };
export type Route = `/${string}`;

export function bearer(token: string, method = 'GET', body?: string, key?: string): RequestInit {
  const headers = new Headers({ Authorization: `Bearer ${token}` });
  if (body !== undefined) headers.set('Content-Type', 'application/json');
  if (key !== undefined) {
    if (!/^[A-Za-z0-9._~-]{1,128}$/.test(key)) return invalidContract();
    headers.set('Idempotency-Key', key);
  }
  return { method, headers, body };
}

export function requireStatus(meta: ResponseMetadata, status = 200) {
  if (meta.status !== status) invalidContract();
}

export function identity(value: string, expected: string) {
  if (value !== uuid(expected)) invalidContract();
}

export function replayed(meta: ResponseMetadata): boolean {
  const value = meta.headers.get('Idempotency-Replayed');
  if (value !== 'true' && value !== 'false') return invalidContract();
  return value === 'true';
}

export function creation(value: unknown, meta: ResponseMetadata, resource: '/donations' | '/requests'): Receipt<CreationReceipt> {
  requireStatus(meta, 201);
  const data = object(value);
  const id = uuid(data.id);
  if (data.lifecycle !== 'OPEN' || meta.headers.get('Location') !== `/api/v1${resource}/${id}`) return invalidContract();
  return Object.freeze({
    receipt: Object.freeze({ id, lifecycle: 'OPEN', created_at: utc(data.created_at) }),
    replayed: replayed(meta),
  });
}

export function cancellation(value: unknown, meta: ResponseMetadata, target: string): Receipt<CancellationReceipt> {
  requireStatus(meta);
  const data = object(value);
  const id = uuid(data.id);
  identity(id, target);
  if (data.lifecycle !== 'CANCELLED') return invalidContract();
  return Object.freeze({
    receipt: Object.freeze({ id, lifecycle: 'CANCELLED', cancelled_at: utc(data.cancelled_at) }),
    replayed: replayed(meta),
  });
}

export function queryPath(resource: Route, filters: Record<string, string | number>) {
  return `${resource}?${Object.entries(filters).map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value)}`).join('&')}` as const;
}

export function createSupplyDemandTransport(url: string | undefined, options: TransportOptions, session: OrganisationSession) {
  return function request<T>(
    scope: OrganisationScope, path: Route, decode: (value: unknown, meta: ResponseMetadata) => T,
    method?: 'POST' | 'PATCH', body?: string, key?: string, beforeDispatch?: () => void,
  ) {
    const resource = path.split('?')[0].split('/')[1];
    const workflow = resource === 'donations' || resource === 'requests' || resource === 'locations' ||
      resource === 'reservations' ? resource : undefined;
    if (!workflow && !(resource === 'discovery' && !method) && !(path === '/users/me/home' && !method)) return invalidContract();
    return session.authorized(scope, (token) => {
      beforeDispatch?.();
      return createApiClient(url, {
        transport: options.development ? 'loopback' : 'https', fetcher: options.fetcher, timeoutMs: options.timeoutMs,
      }).request(path, decode, bearer(token, method, body, key));
    }, method ? (workflow === 'reservations' && path.endsWith('/otp/issue') ? 'donations' : workflow) : undefined)
      .catch((error: unknown) => {
        if (options.onUnavailable && session.isCurrent(scope)) {
          const safe = supplyDemandError(error);
          if (losesReadScope(error) || safe.action === 'retry-read' || safe.code === 'ORGANISATION_STATE_CONFLICT') {
            options.onUnavailable();
          }
        }
        throw error;
      });
  };
}

export type SupplyDemandTransport = ReturnType<typeof createSupplyDemandTransport>;
