export const id = 'd752bc7c-e4fb-41cb-9065-681f8b4b66d7';
export const other = 'd81a45fb-9713-4202-9afb-86f5d6f2d145';
export const org = '22a8b8d7-da61-4e02-adb2-dbbfd631a0d5';
export const site = '7fa1dec4-f076-4e29-b3f3-260cd2ed1797';
export const prepared = '2035-01-01T08:00:00.123456Z';
export const end = '2035-01-02T09:00:00.654321Z';
export const now = new Date('2035-01-01T12:00:00Z');
export const donationInput = {
  location_id: site, food_name: 'Synthetic dish', category: 'COOKED_VEG', total_servings: 20,
  preparation_at: prepared, collection_deadline: end,
  safety: { storage_requirement: 'CHILLED', handling_declaration: 'Synthetic declaration', allergen_codes: ['EGG'], allergens_known: true, attested: true },
};
export const donation = {
  ...donationInput, id, donor_org_id: org, lifecycle: 'OPEN',
  reserved_servings: 0, completed_servings: 0, available_servings: 20,
  deadline_elapsed: false, created_at: prepared, updated_at: prepared,
  safety: {
    storage_requirement: 'CHILLED', handling_declaration: 'Synthetic declaration', allergen_codes: ['EGG'],
    allergens_known: true, donor_attested_at: prepared,
  },
};
export const requestInput = {
  location_id: site, requested_servings: 20, capacity_servings: 12, urgency: 'HIGH',
  accepted_categories: ['COOKED_VEG'], supported_storage: ['CHILLED'], excluded_allergens: [],
  availability_start: prepared, availability_end: end, max_distance_km: 99999.999,
};
export const foodRequest = {
  ...requestInput, id, recipient_org_id: org, lifecycle: 'OPEN', created_at: prepared,
  updated_at: prepared, reserved_servings: 0, completed_servings: 0,
  remaining_capacity_servings: 12, availability_not_started: false, availability_elapsed: false,
};
export const scope = Object.freeze({ epoch: 0, accountId: other, organisationId: org, apiScope: 'http://127.0.0.1:8000/api/v1' });
export const account = (role = 'DONOR') => ({ id: other, role, email: 'fixture@example.invalid', display_name: 'Synthetic tester' });
export const membership = (type = 'DONOR', membership_role = 'OWNER', verification_status = 'VERIFIED', organisationId = org) =>
  ({ organisation: { id: organisationId, name: 'Synthetic organisation', type, verification_status, verified_at: null }, membership_role });

export function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
