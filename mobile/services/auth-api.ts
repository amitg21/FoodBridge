import { ApiError, createApiClient } from './api.ts';
import { catalog, fixtureChoices, geoId, geoPoint, placeResults, review } from './geography-contracts.ts';
import type { GeoPoint, LocationAssignment, LocationReview } from './geography-contracts.ts';
import { contractText, integer, utc } from './supply-demand-contracts.ts';

export type OrganisationType = 'DONOR' | 'RECIPIENT';
export type Role = OrganisationType | 'ADMIN' | 'COLLECTOR';
export type VerificationStatus = 'PENDING' | 'VERIFIED' | 'REJECTED' | 'SUSPENDED';

export type Credentials = { email: string; password: string };
export type Registration = Credentials & { display_name: string; role: OrganisationType };
export type Account = { id: string; email: string; display_name: string; role: Role };
export type TokenPair = { access_token: string; refresh_token: string; token_type: 'bearer'; expires_in: number };
export type Organisation = {
  id: string;
  name: string;
  type: OrganisationType;
  verification_status: VerificationStatus;
  verification_version?: number;
  verified_at: string | null;
};
export type Membership = { organisation: Organisation; membership_role: 'OWNER' | 'MEMBER'; location_review?: LocationReview };
export type OrganisationContact = { name: string | null; phone: string | null; email: string | null; share_phone: boolean };
export type SavedPrimaryLocation = { label: string; point: GeoPoint | null };
export type VerificationSubmission = {
  fixture: LocationAssignment; expected_verification_version: number;
  label?: string; location_id?: string; publish_coarse_area: boolean;
};
export type VerificationQueueItem = {
  id: string; name: string; type: OrganisationType; verification_status: 'PENDING' | 'SUSPENDED';
  verification_version: number; submitted_at: string; primary: NonNullable<LocationReview['primary']>;
};

const verificationPageSize = 20;

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const refreshPattern = /^[A-Za-z0-9_-]{43}$/;

export function isRefreshToken(value: unknown): value is string {
  return typeof value === 'string' && refreshPattern.test(value);
}

function malformed(): never {
  throw new ApiError('invalid-response', 'The API returned an unexpected response.');
}

function record(value: unknown): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return malformed();
  return value as Record<string, unknown>;
}

function isId(value: unknown): value is string {
  return typeof value === 'string' && uuid.test(value);
}

export function isOrganisationRole(role: unknown): role is OrganisationType {
  return role === 'DONOR' || role === 'RECIPIENT';
}

function decodeAccount(payload: unknown): Account {
  const { id, email, display_name, role } = record(payload);
  if (!isId(id) || typeof email !== 'string' || !email || typeof display_name !== 'string' || !display_name ||
      !(isOrganisationRole(role) || role === 'ADMIN' || role === 'COLLECTOR')) return malformed();
  return { id, email, display_name, role };
}

function decodePair(payload: unknown): TokenPair {
  const { access_token, refresh_token, token_type, expires_in } = record(payload);
  if (typeof access_token !== 'string' || access_token.length > 2048 ||
      !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(access_token) ||
      !isRefreshToken(refresh_token) || token_type !== 'bearer' || typeof expires_in !== 'number' ||
      !Number.isInteger(expires_in) || expires_in < 1 || expires_in > 900) return malformed();
  return { access_token, refresh_token, token_type, expires_in };
}

function decodeOrganisation(payload: unknown): Organisation {
  const { id, name, type, verification_status, verification_version, verified_at } = record(payload);
  if (!isId(id) || typeof name !== 'string' || !name || !isOrganisationRole(type) ||
      !(verification_status === 'PENDING' || verification_status === 'VERIFIED' ||
        verification_status === 'REJECTED' || verification_status === 'SUSPENDED') ||
      !(verified_at === null || (typeof verified_at === 'string' && Number.isFinite(Date.parse(verified_at))))) {
    return malformed();
  }
  const organisation: Organisation = { id, name, type, verification_status, verified_at };
  // Existing mobile readers can use a profile from a backend that is still at 0003.
  if (verification_version === undefined) return organisation;
  if (typeof verification_version !== 'number' || !Number.isInteger(verification_version) ||
      verification_version < 0 || verification_version > 0xffffffff) return malformed();
  return { ...organisation, verification_version };
}

function decodeMembership(payload: unknown): Membership | null {
  if (payload === null) return null;
  const { organisation, membership_role, location_review } = record(payload);
  if (membership_role !== 'OWNER' && membership_role !== 'MEMBER') return malformed();
  return { organisation: decodeOrganisation(organisation), membership_role,
    ...(location_review === undefined ? {} : { location_review: review(location_review) }) };
}

function decodeContact(value: unknown): OrganisationContact & { primary_location_label: string | null } {
  const { name, phone, email, share_phone, primary_location_label } = record(value);
  if (typeof share_phone !== 'boolean' ||
    (phone !== null && (typeof phone !== 'string' || !/^\+[1-9][0-9]{7,14}$/.test(phone))) ||
    (share_phone && phone === null)) return malformed();
  return { name: name === null ? null : contractText(name, 160), phone,
    email: email === null ? null : contractText(email, 254), share_phone,
    primary_location_label: primary_location_label === null ? null : contractText(primary_location_label, 120) };
}

function verificationQueue(payload: unknown, offset: number) {
  const { items, next_offset } = record(payload);
  const next = offset + verificationPageSize;
  if (!Array.isArray(items) || items.length > verificationPageSize ||
      (next_offset !== null && (next_offset !== next || next > 10_000 || items.length !== verificationPageSize))) return malformed();
  const decoded: VerificationQueueItem[] = items.map((item) => {
    const { id, name, type, verification_status, verification_version, submitted_at, primary } = record(item);
    if (!isId(id) || !isOrganisationRole(type) || (verification_status !== 'PENDING' && verification_status !== 'SUSPENDED')) {
      return malformed();
    }
    const area = record(primary);
    return { id, name: contractText(name, 160), type, verification_status,
      verification_version: integer(verification_version, 0, 0xffffffff), submitted_at: utc(submitted_at),
      primary: { city_id: geoId(area.city_id), area_id: geoId(area.area_id), area_label: contractText(area.area_label, 120) } };
  });
  return { items: decoded, nextOffset: next_offset as number | null };
}

function json(method: 'POST' | 'PATCH', value: object, accessToken?: string): RequestInit {
  const headers = new Headers({ 'Content-Type': 'application/json' });
  if (accessToken) headers.set('Authorization', 'Bearer ' + accessToken);
  return { method, headers, body: JSON.stringify(value) };
}

function bearer(accessToken: string): RequestInit {
  return { headers: { Authorization: 'Bearer ' + accessToken } };
}

export function createAuthApi(
  url: string | undefined,
  options: { development: boolean; fetcher?: typeof fetch; timeoutMs?: number },
) {
  const client = () => createApiClient(url, {
    fetcher: options.fetcher,
    timeoutMs: options.timeoutMs,
    transport: options.development ? 'loopback' : 'https',
  });
  return {
    register: (body: Registration) => client().request('/auth/register', decodeAccount, json('POST', body)),
    login: (body: Credentials) => client().request('/auth/login', decodePair, json('POST', body)),
    refresh: (refresh_token: string) => client().request('/auth/refresh', decodePair, json('POST', { refresh_token })),
    logout: (access: string, refresh_token: string) => client().request('/auth/logout', (value) => {
      if (value !== undefined) return malformed();
    }, json('POST', { refresh_token }, access)),
    currentUser: (access: string) => client().request('/users/me', decodeAccount, bearer(access)),
    ownOrganisation: (access: string) => client().request('/users/me/organisation', decodeMembership, bearer(access)),
    organisationContact: (access: string, id: string) => {
      if (!isId(id)) return malformed();
      return client().request(`/organisations/${id}/contact`, decodeContact, bearer(access));
    },
    saveOrganisationContact: (access: string, id: string, contact: OrganisationContact) => {
      if (!isId(id)) return malformed();
      return client().request(`/organisations/${id}/contact`, decodeContact, json('PATCH', contact, access));
    },
    primaryLocation: (access: string, id: string) => {
      if (!isId(id)) return malformed();
      return client().request(`/organisations/${id}/primary-location`, (payload): SavedPrimaryLocation | null => {
        if (payload === null) return null;
        const { label, point } = record(payload);
        return { label: contractText(label, 120), point: point === null ? null : geoPoint(point) };
      }, bearer(access));
    },
    verificationQueue: (access: string, offset = 0) => client().request(
      `/organisations/verification-queue?limit=${verificationPageSize}&offset=${integer(offset, 0, 10_000)}`,
      (payload) => verificationQueue(payload, offset), bearer(access),
    ),
    approveOrganisation: (access: string, item: VerificationQueueItem, key: string, action: 'APPROVE' | 'REJECT' = 'APPROVE') => {
      if (!isId(item.id) || !/^[A-Za-z0-9._~-]{1,128}$/.test(key)) return malformed();
      const request = json('POST', { action, reason: action === 'APPROVE' ? 'REVIEW_COMPLETED' : 'INCOMPLETE_INFORMATION',
        expected_status: item.verification_status, expected_version: item.verification_version }, access);
      const headers = new Headers(request.headers);
      headers.set('Idempotency-Key', key);
      return client().request(`/organisations/${item.id}/verify`, (payload) => {
        const result = record(payload);
        if (result.id !== item.id || result.verification_status !== (action === 'APPROVE' ? 'VERIFIED' : 'REJECTED') ||
            result.verification_version !== item.verification_version + 1) return malformed();
        return result.id;
      }, { ...request, headers });
    },
    geographyCatalog: (access: string) => client().request('/geography/catalog', catalog, bearer(access)),
    geographyFixtures: (access: string, city: string, area: string) =>
      client().request(`/geography/catalog/${geoId(city)}/areas/${geoId(area)}/fixture-sites`, fixtureChoices, bearer(access)),
    placeSearch: (access: string, query: string) =>
      client().request(`/geography/place-search?query=${encodeURIComponent(query)}`, placeResults, bearer(access)),
    submitOrganisationLocation: (access: string, id: string, body: VerificationSubmission, key: string) => {
      if (!isId(id) || !/^[A-Za-z0-9._~-]{1,128}$/.test(key)) return malformed();
      const request = json('POST', body, access);
      const headers = new Headers(request.headers);
      headers.set('Idempotency-Key', key);
      return client().request(`/organisations/${id}/verification-submissions`, (payload) => {
        const result = record(payload);
        if (result.id !== id) return malformed();
        return review({ ...result, primary: null });
      }, { ...request, headers });
    },
    createOrganisation: (access: string, name: string, type: OrganisationType) =>
      client().request('/organisations', decodeOrganisation, json('POST', { name, type }, access)),
    renameOrganisation: (access: string, id: string, name: string) => {
      if (!isId(id)) return malformed();
      return client().request(`/organisations/${id}`, decodeOrganisation, json('PATCH', { name }, access));
    },
  };
}

export type AuthApi = ReturnType<typeof createAuthApi>;
