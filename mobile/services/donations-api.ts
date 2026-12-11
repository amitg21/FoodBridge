import { mutationIntent } from './mutation-controller.ts';
import { discoveryArea, geographyParams } from './geography-contracts.ts';
import type { Geography } from './geography-contracts.ts';
import { cancellation, creation, identity, queryPath, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import {
  categories, code, decodePage, donationCreate, donationDetail, donationPatch, donationSummary, donationViews,
  lifecycles, pagination, uuid, readFields, object, partialFields, syntheticDonationFields,
  bool, contractText, integer, maxServings, utc,
} from './supply-demand-contracts.ts';
import type { Category, DonationCreate, DonationFilters, DonationPatch, Pagination, SyntheticDonation } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

function discoveryListing(value: unknown, cityId: string) {
  const row = object(value);
  return {
    id: uuid(row.id), food_name: contractText(row.food_name, 160),
    category: code(row.category, categories), donor_display_name: contractText(row.donor_display_name, 160),
    available_servings: integer(row.available_servings, 1), collection_deadline: utc(row.collection_deadline),
    geography: discoveryArea(row.geography, cityId),
    ...(row.has_active_reservation === undefined ? {} : { has_active_reservation: bool(row.has_active_reservation) }),
  };
}

export type DiscoveryListing = ReturnType<typeof discoveryListing>;

export function createDonationsApi(request: SupplyDemandTransport) {
  const base = '/donations';
  function detailFor(scope: OrganisationScope, target: string, value: unknown) {
    const detail = donationDetail(value);
    identity(detail.id, target);
    identity(detail.donor_org_id, scope.organisationId);
    return detail;
  }
  return {
    discover(scope: OrganisationScope, filters: Geography & Pagination & { category?: Category; min_available_servings?: number }) {
      const page = pagination(filters);
      const params = { ...page, ...geographyParams(filters),
        ...(filters.category === undefined ? {} : { category: code(filters.category, categories) }),
        ...(filters.min_available_servings === undefined ? {} : { min_available_servings: integer(filters.min_available_servings, 1, maxServings) }) };
      return request(scope, queryPath('/donations/discovery', params), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, (item) => discoveryListing(item, filters.city_id), page);
      });
    },
    discoverOne(scope: OrganisationScope, id: string, filters: Geography & { category?: Category; min_available_servings?: number }) {
      const target = uuid(id);
      const params = { ...geographyParams(filters),
        ...(filters.category === undefined ? {} : { category: code(filters.category, categories) }),
        ...(filters.min_available_servings === undefined ? {} : { min_available_servings: integer(filters.min_available_servings, 1, maxServings) }) };
      return request(scope, queryPath(`/donations/discovery/${target}`, params), (value, meta) => {
        requireStatus(meta);
        const listing = discoveryListing(value, filters.city_id);
        identity(listing.id, target);
        return listing;
      });
    },
    postFood(scope: OrganisationScope, data: SyntheticDonation) {
      const path = '/donations/synthetic';
      const payload = JSON.stringify(readFields(syntheticDonationFields, object(data)));
      return mutationIntent(scope, 'donations', 'create', path, payload, (body, key, check) =>
        request(scope, path, (value, meta) => creation(value, meta, base), 'POST', body, key, check));
    },
    editFood(scope: OrganisationScope, id: string, data: Partial<SyntheticDonation>) {
      const target = uuid(id);
      const path = `${base}/${target}` as const;
      const payload = JSON.stringify(partialFields(syntheticDonationFields, object(data)));
      return mutationIntent(scope, 'donations', 'patch', path, payload, (body, key, check) =>
        request(scope, path, (value, meta) => {
          requireStatus(meta);
          return detailFor(scope, target, value);
        }, 'PATCH', body, key, check));
    },
    list(scope: OrganisationScope, filters: DonationFilters = {}) {
      const page = pagination(filters);
      const params = {
        ...page,
        ...(filters.lifecycle === undefined ? {} : { lifecycle: code(filters.lifecycle, lifecycles) }),
        ...(filters.category === undefined ? {} : { category: code(filters.category, categories) }),
        ...(filters.view === undefined ? {} : { view: code(filters.view, donationViews) }),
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
