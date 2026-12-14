import { code, contractText, integer, invalidContract, object } from './supply-demand-contracts.ts';

export const radii = [5, 10, 25, 50] as const;
const modes = ['nearby', 'same_city'] as const;
const origins = ['auto', 'city_center', 'area'] as const;
const reviews = ['NOT_SUBMITTED', 'LEGACY_UNMAPPED', 'SUBMITTED', 'APPROVED', 'REJECTED'] as const;

export type Geography = {
  city_id: string;
  mode: typeof modes[number];
  origin: typeof origins[number];
  origin_area_id?: string;
  radius_km?: typeof radii[number];
};
export type FixtureAssignment = { city_id: string; area_id: string; site_id: string };
export type GeoPoint = { latitude: number; longitude: number };
export type PinAssignment = GeoPoint & { city_id: string; area_id: string; source: 'demo' | 'real' };
export type RealPinAssignment = GeoPoint & { source: 'real' };
export type LocationAssignment = FixtureAssignment | PinAssignment | RealPinAssignment;
export type FixtureSelection = { fixture: LocationAssignment; address_private: string; point: GeoPoint };
export const pinGuidance = 'Simulated pickup at the selected pin.';
export const realGeographyId = 'real';

export function geoId(value: unknown) {
  if (typeof value !== 'string' || !/^[a-z0-9][a-z0-9-]{0,39}$/.test(value)) return invalidContract();
  return value;
}

export function geoPoint(value: unknown): GeoPoint {
  const { latitude, longitude } = object(value);
  if (typeof latitude !== 'number' || !Number.isFinite(latitude) || Math.abs(latitude) > 90 ||
      typeof longitude !== 'number' || !Number.isFinite(longitude) || Math.abs(longitude) > 180) return invalidContract();
  return { latitude, longitude };
}

export function fixtureAssignment(value: unknown): FixtureAssignment {
  const row = object(value);
  return { city_id: geoId(row.city_id), area_id: geoId(row.area_id), site_id: geoId(row.site_id) };
}

export function locationAssignment(value: unknown): LocationAssignment {
  const row = object(value);
  if (row.source === undefined) return fixtureAssignment(row);
  if (row.source === 'real' && row.city_id === undefined && row.area_id === undefined) {
    return { source: 'real', ...geoPoint(row) };
  }
  return { city_id: geoId(row.city_id), area_id: geoId(row.area_id),
    source: code(row.source, ['demo', 'real'] as const), ...geoPoint(row) };
}

export function pinPoint(value: GeoPoint): GeoPoint {
  const point = geoPoint(value);
  return { latitude: Number(point.latitude.toFixed(6)), longitude: Number(point.longitude.toFixed(6)) };
}

export function geographyParams(value: Geography) {
  const city_id = geoId(value.city_id);
  const mode = code(value.mode, modes);
  const origin = code(value.origin, origins);
  const origin_area_id = value.origin_area_id === undefined ? undefined : geoId(value.origin_area_id);
  const radius = value.radius_km;
  if ((origin === 'area') !== !!origin_area_id || (radius !== undefined && (mode !== 'nearby' || !radii.includes(radius)))) {
    return invalidContract();
  }
  return { city_id, mode, origin, ...(origin_area_id ? { origin_area_id } : {}), ...(radius ? { radius_km: radius } : {}) };
}

export function geographyFromRoute(value: Record<string, unknown>): Geography | null {
  try {
    const radius = value.radius_km;
    if (radius !== undefined && (typeof radius !== 'string' || !/^(5|10|25|50)$/.test(radius))) return null;
    return geographyParams({
      city_id: geoId(value.city_id), mode: code(value.mode, modes), origin: code(value.origin, origins),
      origin_area_id: value.origin_area_id === undefined ? undefined : geoId(value.origin_area_id),
      radius_km: radius === undefined ? undefined : Number(radius) as Geography['radius_km'],
    });
  } catch { return null; }
}

export function discoveryArea(value: unknown, cityId: string) {
  const row = object(value);
  const city_id = geoId(row.city_id);
  if (city_id !== cityId) return invalidContract();
  return {
    city_id, area_id: geoId(row.area_id), area_label: contractText(row.area_label, 120),
    marker: geoPoint(row.marker), distance_band: code(row.distance_band, ['0–5 km', '5–10 km', '10–25 km', '25–50 km', 'Over 50 km'] as const),
  };
}

export function review(value: unknown) {
  const row = object(value);
  const area = row.primary === null ? null : object(row.primary);
  return {
    review_state: code(row.review_state, reviews),
    verification_version: integer(row.verification_version, 0, 0xffffffff),
    primary: area ? { city_id: geoId(area.city_id), area_id: geoId(area.area_id), area_label: contractText(area.area_label, 120),
      ...(area.marker === undefined ? {} : { marker: geoPoint(area.marker) }) } : null,
  };
}

function array(value: unknown): unknown[] {
  if (!Array.isArray(value)) return invalidContract();
  return value;
}

export function catalog(value: unknown) {
  const row = object(value);
  if (row.version !== 1) return invalidContract();
  return array(row.cities).map((city) => {
    const entry = object(city);
    return {
      id: geoId(entry.id), label: contractText(entry.label, 120), centre: geoPoint(entry.centre),
      areas: array(entry.areas).map((area) => {
        const item = object(area);
        return { id: geoId(item.id), label: contractText(item.label, 120), anchor: geoPoint(item.anchor) };
      }),
    };
  });
}

export function fixtureChoices(value: unknown) {
  return array(value).map((item) => {
    const row = object(item);
    return { id: geoId(row.id), label: contractText(row.label, 120), address_private: contractText(row.address_private, 255), point: geoPoint(row.point) };
  });
}

export function placeResults(value: unknown) {
  const entries = array(value);
  if (entries.length > 6) return invalidContract();
  return entries.map((item) => {
    const row = object(item);
    return { label: contractText(row.label, 240), point: geoPoint(row.point) };
  });
}

export type GeographyCatalog = ReturnType<typeof catalog>;
export type FixtureChoices = ReturnType<typeof fixtureChoices>;
export type LocationReview = ReturnType<typeof review>;
export function groupMarkers<T extends { geography: ReturnType<typeof discoveryArea> }>(items: readonly T[]) {
  const grouped = new Map<string, { id: string; label: string; point: GeoPoint; items: T[] }>();
  for (const item of items) {
    const { area_id, area_label, marker } = item.geography;
    const current = grouped.get(area_id);
    if (current) current.items.push(item);
    else grouped.set(area_id, { id: area_id, label: area_label, point: marker, items: [item] });
  }
  return [...grouped.values()];
}
