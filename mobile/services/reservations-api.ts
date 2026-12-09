import { mutationIntent } from './mutation-controller.ts';
import { cancellation, identity, queryPath, replayed, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import { code, contractText, decodePage, integer, invalidContract, object, pagination, utc, uuid } from './supply-demand-contracts.ts';
import type { Pagination } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

const base = '/reservations';
const statuses = ['ACTIVE', 'CANCELLED', 'EXPIRED'] as const;
const views = ['active', 'history'] as const;
export type PickupView = typeof views[number];

function summary(value: unknown) {
  const row = object(value);
  const status = code(row.status, statuses);
  const ended_at = row.ended_at === null ? null : utc(row.ended_at);
  if ((status === 'ACTIVE') !== (ended_at === null)) return invalidContract();
  return {
    id: uuid(row.id), donation_id: uuid(row.donation_id),
    food_name: contractText(row.food_name, 160), organisation_name: contractText(row.organisation_name, 160),
    servings: integer(row.servings, 1), status, expires_at: utc(row.expires_at), created_at: utc(row.created_at), ended_at,
  };
}

export type PickupSummary = ReturnType<typeof summary>;

function detail(value: unknown) {
  const record = summary(value);
  const { pickup } = object(value);
  if (pickup === null) return { ...record, pickup: null };
  if (record.status !== 'ACTIVE') return invalidContract();
  const place = object(pickup);
  return { ...record, pickup: { label: contractText(place.label, 120, false), address: contractText(place.address, 255, false) } };
}

export function createReservationsApi(request: SupplyDemandTransport) {
  return {
    list(scope: OrganisationScope, view: PickupView, filters: Pagination = {}, donationId?: string) {
      const page = pagination(filters);
      const target = donationId === undefined ? undefined : uuid(donationId);
      const path = target === undefined ? base : `/donations/${target}/reservations` as const;
      return request(scope, queryPath(path, { ...page, view: code(view, views) }), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, (entry) => {
          const item = summary(entry);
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
    reserve(scope: OrganisationScope, donationId: string, servings: number) {
      const payload = JSON.stringify({ donation_id: uuid(donationId), servings: integer(servings, 1) });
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
