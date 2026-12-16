import { requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import type { OrganisationType } from './auth-api.ts';
import { integer, invalidContract, object, utc } from './supply-demand-contracts.ts';
import { pickupSummary } from './reservations-api.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

export function createHomeApi(request: SupplyDemandTransport) {
  return (scope: OrganisationScope, role: OrganisationType) =>
    request(scope, '/users/me/home', (value, meta) => {
      requireStatus(meta);
      const row = object(value);
      const activity = object(row.activity);
      if (row.role !== role || meta.headers.get('Cache-Control') !== 'no-store') return invalidContract();
      const active = row.active_pickup === undefined ? null : pickupSummary(row.active_pickup);
      const recent = row.recent_handovers ?? [];
      if ((active && active.status !== 'ACTIVE') || !Array.isArray(recent) || recent.length > 2) return invalidContract();
      const handovers = recent.map(pickupSummary);
      if (handovers.some((pickup) => pickup.status !== 'COMPLETED')) return invalidContract();
      const totals = {
        confirmed_pickups: integer(row.confirmed_pickups, 0, Number.MAX_SAFE_INTEGER),
        server_time: utc(row.server_time),
        ...(active ? { active_pickup: active } : {}),
        ...(handovers.length ? { recent_handovers: handovers } : {}),
      };
      const active_pickups = integer(activity.active_pickups, 0, Number.MAX_SAFE_INTEGER);
      return role === 'DONOR'
        ? { ...totals, role, activity: { active_pickups, active_listings: integer(activity.active_listings, 0, Number.MAX_SAFE_INTEGER) } }
        : { ...totals, role, activity: { active_pickups } };
    });
}
