import { mutationIntent } from './mutation-controller.ts';
import { geoPoint, locationAssignment } from './geography-contracts.ts';
import type { FixtureSelection } from './geography-contracts.ts';
import { identity, queryPath, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import {
  bool, contractText, decodePage, invalidContract, locationChoice, object, pagination, uuid,
} from './supply-demand-contracts.ts';
import type { Pagination } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

export type SyntheticLocationCreate = {
  organisation_id: string;
  label: string;
  address_private: string;
  latitude: 0;
  longitude: 0;
};

export function createLocationsApi(request: SupplyDemandTransport) {
  const base = '/locations';
  return {
    list(scope: OrganisationScope, filters: Pagination = {}, realOnly = false) {
      const page = pagination(filters);
      return request(scope, queryPath(base, { ...page, ...(realOnly ? { real_only: 'true' } : {}) }), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, locationChoice, page);
      });
    },
    geography(scope: OrganisationScope, id: string) {
      return request(scope, `${base}/${uuid(id)}/geography`, (value, meta) => {
        requireStatus(meta);
        const row = object(value);
        return { fixture: row.fixture === null ? null : locationAssignment(row.fixture),
          is_primary: bool(row.is_primary), publish_coarse_area: bool(row.publish_coarse_area) };
      });
    },
    createSynthetic(scope: OrganisationScope, label: string, selection?: FixtureSelection) {
      const payload = {
        organisation_id: uuid(scope.organisationId), label: contractText(label, 120, false),
        address_private: selection ? contractText(selection.address_private, 255) : 'Fictional location fixture',
        ...(selection ? { ...geoPoint(selection.point), fixture: locationAssignment(selection.fixture) } : { latitude: 0, longitude: 0 }),
      };
      return mutationIntent(scope, 'locations', 'location', base, JSON.stringify(payload), (body, key, check) =>
        request(scope, base, (value, meta) => {
          requireStatus(meta, 201);
          const result = object(value);
          const choice = locationChoice(result);
          identity(uuid(result.organisation_id), scope.organisationId);
          if (choice.label !== payload.label || result.address_private !== payload.address_private ||
              result.latitude !== payload.latitude || result.longitude !== payload.longitude) return invalidContract();
          return choice;
        }, 'POST', body, key, check));
    },
    mapExisting(scope: OrganisationScope, id: string, choice: FixtureSelection) {
      const path = `${base}/${uuid(id)}` as const;
      return request(scope, path, (value, meta) => {
        requireStatus(meta);
        const row = object(value);
        identity(uuid(row.organisation_id), scope.organisationId);
        identity(uuid(row.id), id);
        return locationChoice(row);
      }, 'PATCH', JSON.stringify({ fixture: locationAssignment(choice.fixture) }));
    },
  };
}
