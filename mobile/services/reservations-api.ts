import { mutationIntent } from './mutation-controller.ts';
import { geoPoint } from './geography-contracts.ts';
import { cancellation, identity, queryPath, replayed, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import { bool, code, contractText, decodePage, foodItems, invalidContract, object, pagination, utc, uuid } from './supply-demand-contracts.ts';
import type { Pagination } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

const base = '/reservations';
const statuses = ['ACTIVE', 'CANCELLED', 'EXPIRED', 'COMPLETED'] as const;
const otpStates = ['NOT_ISSUED', 'CURRENT', 'EXPIRED', 'INVALIDATED'] as const;
const views = ['active', 'history'] as const;
export type PickupView = typeof views[number];

export function pickupSummary(value: unknown) {
  const row = object(value);
  const status = code(row.status, statuses);
  const ended_at = row.ended_at === null ? null : utc(row.ended_at);
  if ((status === 'ACTIVE') !== (ended_at === null)) return invalidContract();
  return {
    id: uuid(row.id), donation_id: uuid(row.donation_id),
    items: foodItems(row.items), organisation_name: contractText(row.organisation_name, 160),
    legacy_pickup: bool(row.legacy_pickup), status, expires_at: utc(row.expires_at), created_at: utc(row.created_at), ended_at,
  };
}

export type PickupSummary = ReturnType<typeof pickupSummary>;

function partnerDetail(value: unknown): PickupSummary & { pickup_phone?: string } {
  const pickup = pickupSummary(value);
  const { pickup_phone } = object(value);
  if (pickup_phone === undefined) return pickup;
  if (pickup.status !== 'ACTIVE' || typeof pickup_phone !== 'string' || !/^\+[1-9][0-9]{7,14}$/.test(pickup_phone)) return invalidContract();
  return { ...pickup, pickup_phone };
}

function detail(value: unknown) {
  const record = partnerDetail(value);
  const { pickup } = object(value);
  if (pickup === null) return { ...record, pickup: null };
  if (record.status !== 'ACTIVE') return invalidContract();
  const place = object(pickup);
  return { ...record, pickup: { label: contractText(place.label, 120, false), address: contractText(place.address, 255, false) } };
}

export function validPickupCode(value: unknown): value is string {
  return typeof value === 'string' && value.length === 6 && /^[0-9]{6}$/.test(value);
}

function otpStatus(value: unknown) {
  const row = object(value);
  const state = code(row.state, otpStates);
  const issuance_id = row.issuance_id === null ? null : uuid(row.issuance_id);
  const issued_at = row.issued_at === null ? null : utc(row.issued_at);
  const expires_at = row.expires_at === null ? null : utc(row.expires_at);
  if (state === 'NOT_ISSUED' ? issuance_id || issued_at || expires_at :
    !issuance_id || !issued_at || !expires_at || Date.parse(expires_at) <= Date.parse(issued_at)) return invalidContract();
  return {
    id: uuid(row.id), state, issuance_id, issued_at, expires_at, server_time: utc(row.server_time),
    issue_limit_until: row.issue_limit_until === null ? null : utc(row.issue_limit_until),
    attempt_limit_until: row.attempt_limit_until === null ? null : utc(row.attempt_limit_until),
  };
}

export type PickupOtpStatus = ReturnType<typeof otpStatus>;
export type PickupOtpRecovery = Readonly<{ issuanceId: string; key: string }>;

export function canPresentPickupCode(
  issued: { issuance_id: string; expires_at: string; code: string | null },
  live: PickupOtpStatus, serverNow: number,
) {
  return validPickupCode(issued.code) && live.state === 'CURRENT' &&
    issued.issuance_id === live.issuance_id && issued.expires_at === live.expires_at &&
    serverNow < Date.parse(issued.expires_at) &&
    (!live.attempt_limit_until || serverNow >= Date.parse(live.attempt_limit_until));
}

export function createReservationsApi(request: SupplyDemandTransport) {
  // Keep only identifiers across navigation and transport failures. Keys are scoped to
  // the in-memory organisation identity and never carry submitted code values.
  const recovery = new WeakMap<OrganisationScope, Map<string, PickupOtpRecovery>>();
  return {
    directions(scope: OrganisationScope, id: string) {
      return request(scope, `${base}/${uuid(id)}/directions`, (value, meta) => {
        requireStatus(meta);
        if (meta.headers.get('Cache-Control') !== 'no-store') return invalidContract();
        const row = object(value);
        return { guidance: contractText(row.guidance, 255), destination: row.destination === null ? null : geoPoint(row.destination),
          ...(row.private_pin === undefined ? {} : { private_pin: geoPoint(row.private_pin) }) };
      });
    },
    list(scope: OrganisationScope, view: PickupView, filters: Pagination = {}, donationId?: string) {
      const page = pagination(filters);
      const target = donationId === undefined ? undefined : uuid(donationId);
      const path = target === undefined ? base : `/donations/${target}/reservations` as const;
      return request(scope, queryPath(path, { ...page, view: code(view, views) }), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, (entry) => {
          const item = pickupSummary(entry);
          if (target) identity(item.donation_id, target);
          if ((view === 'active') !== (item.status === 'ACTIVE')) return invalidContract();
          return item;
        }, page);
      });
    },
    detail(scope: OrganisationScope, id: string) {
      const target = uuid(id);
      return request(scope, `${base}/${target}`, (value, meta) => {
        requireStatus(meta);
        const item = detail(value);
        identity(item.id, target);
        return item;
      });
    },
    donorDetail(scope: OrganisationScope, donationId: string, id: string) {
      const target = uuid(id);
      const donation = uuid(donationId);
      return request(scope, `/donations/${donation}/reservations/${target}`, (value, meta) => {
        requireStatus(meta);
        const item = partnerDetail(value);
        identity(item.id, target);
        identity(item.donation_id, donation);
        return item;
      });
    },
    otpStatus(scope: OrganisationScope, id: string, beforeDispatch?: () => void) {
      const target = uuid(id);
      return request(scope, `${base}/${target}/otp`, (value, meta) => {
        requireStatus(meta);
        const item = otpStatus(value);
        identity(item.id, target);
        return item;
      }, undefined, undefined, undefined, beforeDispatch);
    },
    issueOtp(scope: OrganisationScope, id: string, expected: string | null, key: string, beforeDispatch: () => void) {
      const target = uuid(id);
      const body = JSON.stringify({ expected_issuance_id: expected === null ? null : uuid(expected) });
      return request(scope, `${base}/${target}/otp/issue`, (value, meta) => {
        requireStatus(meta);
        const row = object(value);
        identity(uuid(row.id), target);
        const isReplay = replayed(meta);
        if (isReplay ? row.code !== null : !validPickupCode(row.code)) return invalidContract();
        return { issuance_id: uuid(row.issuance_id), issued_at: utc(row.issued_at), expires_at: utc(row.expires_at),
          code: row.code as string | null };
      }, 'POST', body, key, beforeDispatch);
    },
    verifyOtp(scope: OrganisationScope, id: string, issuanceId: string, digits: string, key: string, beforeDispatch: () => void) {
      const target = uuid(id);
      if (!validPickupCode(digits)) return invalidContract();
      const body = JSON.stringify({ issuance_id: uuid(issuanceId), code: digits });
      return request(scope, `${base}/${target}/otp/verify`, (value, meta) => {
        requireStatus(meta);
        const row = object(value);
        identity(uuid(row.id), target);
        if (row.lifecycle !== 'COMPLETED') return invalidContract();
        return { completed_at: utc(row.completed_at), replayed: replayed(meta) };
      }, 'POST', body, key, beforeDispatch);
    },
    otpRecovery(scope: OrganisationScope, id: string) {
      return recovery.get(scope)?.get(id);
    },
    rememberOtpVerification(scope: OrganisationScope, id: string, receipt: PickupOtpRecovery) {
      const pending = recovery.get(scope) ?? new Map<string, PickupOtpRecovery>();
      pending.set(id, receipt);
      recovery.set(scope, pending);
    },
    clearOtpRecovery(scope: OrganisationScope, id: string, key?: string) {
      const pending = recovery.get(scope);
      if (key === undefined || pending?.get(id)?.key === key) pending?.delete(id);
    },
    reserve(scope: OrganisationScope, donationId: string, radius?: 5 | 10 | 25 | 50) {
      const payload = JSON.stringify({ donation_id: uuid(donationId), radius_km: radius });
      return mutationIntent(scope, 'reservations', 'create', base, payload, (body, key, check) =>
        request(scope, base, (value, meta) => {
          requireStatus(meta, 201);
          const row = object(value);
          const id = uuid(row.id);
          if (row.lifecycle !== 'ACTIVE' || meta.headers.get('Location') !== `/api/v1${base}/${id}`) return invalidContract();
          return Object.freeze({
            receipt: Object.freeze({ id, lifecycle: 'ACTIVE' as const, created_at: utc(row.created_at) }),
            replayed: replayed(meta),
          });
        }, 'POST', body, key, check));
    },
    cancel(scope: OrganisationScope, id: string) {
      const target = uuid(id);
      const path = `${base}/${target}/cancel` as const;
      return mutationIntent(scope, 'reservations', 'cancel', path, '{}', (body, key, check) =>
        request(scope, path, (value, meta) => cancellation(value, meta, target), 'POST', body, key, check));
    },
  };
}
