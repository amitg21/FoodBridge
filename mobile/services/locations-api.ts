import { mutationIntent } from './mutation-controller.ts';
import { identity, queryPath, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import {
  contractText, decodePage, invalidContract, locationChoice, object, pagination, uuid,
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
    list(scope: OrganisationScope, filters: Pagination = {}) {
      const page = pagination(filters);
      return request(scope, queryPath(base, page), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, locationChoice, page);
      });
    },
    createSynthetic(scope: OrganisationScope, label: string) {
      const payload: SyntheticLocationCreate = {
        organisation_id: uuid(scope.organisationId), label: contractText(label, 120, false),
        address_private: 'Fictional location fixture', latitude: 0, longitude: 0,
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
  };
}
