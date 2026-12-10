import { mutationIntent } from './mutation-controller.ts';
import { cancellation, creation, identity, queryPath, requireStatus } from './supply-demand-api.ts';
import type { SupplyDemandTransport } from './supply-demand-api.ts';
import {
  code, decodePage, foodRequestCreate, foodRequestDetail, foodRequestFields, lifecycles, object, pagination,
  partialFields, urgencies, uuid,
} from './supply-demand-contracts.ts';
import type { FoodRequestCreate, FoodRequestPatch, RequestFilters } from './supply-demand-contracts.ts';
import type { OrganisationScope } from './supply-demand-session.ts';

export function createFoodRequestsApi(request: SupplyDemandTransport) {
  const base = '/requests';
  function detailFor(scope: OrganisationScope, value: unknown, target?: string) {
    const detail = foodRequestDetail(value);
    if (target) identity(detail.id, target);
    identity(detail.recipient_org_id, scope.organisationId);
    return detail;
  }
  return {
    list(scope: OrganisationScope, filters: RequestFilters = {}) {
      const page = pagination(filters);
      const params = {
        ...page,
        ...(filters.lifecycle === undefined ? {} : { lifecycle: code(filters.lifecycle, lifecycles) }),
        ...(filters.urgency === undefined ? {} : { urgency: code(filters.urgency, urgencies) }),
      };
      return request(scope, queryPath(base, params), (value, meta) => {
        requireStatus(meta);
        return decodePage(value, (item) => detailFor(scope, item), page);
      });
    },
    detail(scope: OrganisationScope, id: string) {
      const target = uuid(id);
      return request(scope, `${base}/${target}`, (value, meta) => {
        requireStatus(meta);
        return detailFor(scope, value, target);
      });
    },
    create(scope: OrganisationScope, data: FoodRequestCreate) {
      return mutationIntent(scope, 'requests', 'create', base, JSON.stringify(foodRequestCreate(data)), (body, key, check) =>
        request(scope, base, (value, meta) => creation(value, meta, base), 'POST', body, key, check));
    },
    patch(scope: OrganisationScope, id: string, data: FoodRequestPatch) {
      const target = uuid(id);
      const path = `${base}/${target}` as const;
      const body = JSON.stringify(partialFields(foodRequestFields, object(data)));
      return mutationIntent(scope, 'requests', 'patch', path, body, (serialized, key, check) =>
        request(scope, path, (value, meta) => {
          requireStatus(meta);
          return detailFor(scope, value, target);
        }, 'PATCH', serialized, key, check));
    },
    cancel(scope: OrganisationScope, id: string) {
      const target = uuid(id);
      const path = `${base}/${target}/cancel` as const;
      return mutationIntent(scope, 'requests', 'cancel', path, '{}', (body, key, check) =>
        request(scope, path, (value, meta) => cancellation(value, meta, target), 'POST', body, key, check));
    },
  };
}
