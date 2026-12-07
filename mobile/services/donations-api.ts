import { mutationIntent } from './mutation-controller.ts';
import { cancellation, creation, identity, queryPath, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import {
  categories, code, decodePage, donationCreate, donationDetail, donationPatch, donationSummary,
  lifecycles, pagination, uuid,
} from './supply-demand-contracts.ts';
import type { DonationCreate, DonationFilters, DonationPatch } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

export function createDonationsApi(request: SupplyDemandTransport) {
  const base = '/donations';
  function detailFor(scope: OrganisationScope, target: string, value: unknown) {
    const detail = donationDetail(value);
    identity(detail.id, target);
    identity(detail.donor_org_id, scope.organisationId);
    return detail;
  }
  return {
    list(scope: OrganisationScope, filters: DonationFilters = {}) {
      const page = pagination(filters);
      const params = {
        ...page,
        ...(filters.lifecycle === undefined ? {} : { lifecycle: code(filters.lifecycle, lifecycles) }),
        ...(filters.category === undefined ? {} : { category: code(filters.category, categories) }),
      };
      return request(scope, queryPath(base, params), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, (item) => {
          const summary = donationSummary(item);
          identity(summary.donor_org_id, scope.organisationId);
          return summary;
        }, page);
      });
    },
    detail(scope: OrganisationScope, id: string) {
      const target = uuid(id);
      return request(scope, `${base}/${target}`, (value, meta) => {
        requireStatus(meta);
        return detailFor(scope, target, value);
      });
    },
    create(scope: OrganisationScope, data: DonationCreate) {
      return mutationIntent(scope, 'donations', 'create', base, JSON.stringify(donationCreate(data)), (body, key, check) =>
        request(scope, base, (value, meta) => creation(value, meta, base), 'POST', body, key, check));
    },
    patch(scope: OrganisationScope, id: string, data: DonationPatch) {
      const target = uuid(id);
      const path = `${base}/${target}` as const;
      return mutationIntent(scope, 'donations', 'patch', path, JSON.stringify(donationPatch(data)), (body, key, check) =>
        request(scope, path, (value, meta) => {
          requireStatus(meta);
          return detailFor(scope, target, value);
        }, 'PATCH', body, key, check));
    },
    cancel(scope: OrganisationScope, id: string) {
      const target = uuid(id);
      const path = `${base}/${target}/cancel` as const;
      return mutationIntent(scope, 'donations', 'cancel', path, '{}', (body, key, check) =>
        request(scope, path, (value, meta) => cancellation(value, meta, target), 'POST', body, key, check));
    },
  };
}
