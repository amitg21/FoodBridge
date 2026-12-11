import { discoveryArea, geographyParams } from './geography-contracts.ts';
import type { Geography } from './geography-contracts.ts';
import { identity, queryPath, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import { code, contractText, decodePage, object, pagination, uuid } from './supply-demand-contracts.ts';
import type { Pagination } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

function recipient(value: unknown, city: string) {
  const row = object(value);
  return {
    id: uuid(row.id), display_name: contractText(row.display_name, 160),
    verification_status: code(row.verification_status, ['VERIFIED'] as const),
    geography: discoveryArea(row.geography, city),
  };
}

export function createGeographyApi(request: SupplyDemandTransport) {
  const path = '/discovery/recipient-organisations';
  return {
    recipients(scope: OrganisationScope, filters: Geography & Pagination) {
      const page = pagination(filters);
      return request(scope, queryPath(path, { ...page, ...geographyParams(filters) }), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, (item) => recipient(item, filters.city_id), page);
      });
    },
    recipient(scope: OrganisationScope, id: string, filters: Geography) {
      const target = uuid(id);
      return request(scope, queryPath(`${path}/${target}`, geographyParams(filters)), (value, meta) => {
        requireStatus(meta);
        const item = recipient(value, filters.city_id);
        identity(item.id, target);
        return item;
      });
    },
  };
}
