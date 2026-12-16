import { compareTimestamps, validUtcTimestamp } from './supply-demand-time.ts';

export const categories = ['COOKED_VEG', 'COOKED_NON_VEG', 'BAKED_GOODS', 'FRESH_PRODUCE', 'PACKAGED_FOOD'] as const;
export const storageCodes = ['AMBIENT', 'HOT_CONTROLLED', 'CHILLED', 'FROZEN'] as const;
export const allergenCodes = [
  'CELERY', 'CRUSTACEANS', 'EGG', 'FISH', 'GLUTEN_CEREALS', 'LUPIN', 'MILK',
  'MOLLUSCS', 'MUSTARD', 'PEANUT', 'SESAME', 'SOY', 'SULPHITES', 'TREE_NUTS',
] as const;
export const lifecycles = ['OPEN', 'CLOSED', 'EXPIRED', 'CANCELLED'] as const;
export const urgencies = ['LOW', 'MEDIUM', 'HIGH'] as const;
export const maxServings = 2147483647;
export const maxOffset = 10000;
export const maxDistanceThousandths = 99999999;

export type Category = typeof categories[number];
export type Storage = typeof storageCodes[number];
export type Allergen = typeof allergenCodes[number];
export type Lifecycle = typeof lifecycles[number];
export type Urgency = typeof urgencies[number];
export type Pagination = { limit?: number; offset?: number };
export const donationViews = ['active', 'history'] as const;
export type DonationFilters = Pagination & {
  lifecycle?: Lifecycle; category?: Category; view?: typeof donationViews[number]; status?: typeof showcaseStatuses[number];
};
export type RequestFilters = Pagination & { lifecycle?: Lifecycle; urgency?: Urgency };
export type Page<T> = { items: T[]; limit: number; offset: number; total: number };
export type LocationChoice = { id: string; label: string };
export type CreationReceipt = { id: string; lifecycle: 'OPEN'; created_at: string };
export type CancellationReceipt = { id: string; lifecycle: 'CANCELLED'; cancelled_at: string };
export type Receipt<T> = { receipt: Readonly<T>; replayed: boolean };

export type DeclarationInput = {
  storage_requirement: Storage;
  handling_declaration: string;
  allergen_codes: Allergen[];
  allergens_known: boolean;
};
export type DonationFields = {
  location_id: string;
  food_name: string;
  category: Category;
  total_servings: number;
  preparation_at: string | null;
  collection_deadline: string;
};
export type DonationCreate = Omit<DonationFields, 'preparation_at'> & {
  preparation_at?: DonationFields['preparation_at'];
  safety: DeclarationInput & { attested: true };
};
export type DonationPatch = Partial<DonationFields> & { safety?: Partial<DeclarationInput> & { attested: true } };
type DeclarationSummary = Omit<DeclarationInput, 'handling_declaration'> & { donor_attested_at: string };
type TrackedResource = {
  id: string;
  lifecycle: Lifecycle;
  reserved_servings: number;
  completed_servings: number;
  created_at: string;
  updated_at: string;
};
export type DeclaredDonationSummary = DonationFields & TrackedResource & {
  donor_org_id: string;
  available_servings: number;
  deadline_elapsed: boolean;
  listing_kind: 'DECLARED';
  safety: DeclarationSummary | null;
};
export type DeclaredDonationDetail = Omit<DeclaredDonationSummary, 'safety'> & {
  safety: (DeclarationSummary & { handling_declaration: string | null }) | null;
};
export const showcaseStatuses = ['AVAILABLE', 'RESERVED', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'ARCHIVED'] as const;
export type ShowcaseDonation = SyntheticDonation & Pick<TrackedResource, 'id' | 'lifecycle' | 'created_at' | 'updated_at'> & {
  donor_org_id: string;
  deadline_elapsed: boolean;
  listing_kind: 'SYNTHETIC';
  legacy_listing: boolean;
  status: typeof showcaseStatuses[number];
  has_reservation_history?: boolean;
  photo_base64?: string;
};
export type DonationSummary = DeclaredDonationSummary | ShowcaseDonation;
export type DonationDetail = DeclaredDonationDetail | ShowcaseDonation;
export type FoodRequestCreate = {
  location_id: string;
  requested_servings: number;
  capacity_servings: number;
  urgency: Urgency;
  accepted_categories: Category[];
  supported_storage: Storage[];
  excluded_allergens: Allergen[];
  availability_start: string;
  availability_end: string;
  max_distance_km: number;
};
export type FoodRequestPatch = Partial<FoodRequestCreate>;
export type FoodRequestDetail = FoodRequestCreate & TrackedResource & {
  recipient_org_id: string;
  remaining_capacity_servings: number;
  availability_not_started: boolean;
  availability_elapsed: boolean;
};

export function invalidContract(): never {
  throw new TypeError('Invalid supply, demand or location contract.');
}

export function object(value: unknown): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return invalidContract();
  return value as Record<string, unknown>;
}

export function uuid(value: unknown): string {
  if (typeof value !== 'string' ||
      !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)) {
    return invalidContract();
  }
  return value.toLowerCase();
}

export function code<T extends string>(value: unknown, values: readonly T[]): T {
  return values.find((entry) => entry === value) ?? invalidContract();
}

export function codes<T extends string>(value: unknown, values: readonly T[], minimum = 0): T[] {
  if (!Array.isArray(value) || value.length < minimum || value.length > values.length) return invalidContract();
  const decoded = Array.from(value, (entry: unknown) => code(entry, values));
  if (new Set(decoded).size !== decoded.length) return invalidContract();
  return decoded.sort();
}

export function integer(value: unknown, min: number, max = maxServings): number {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < min || value > max) {
    return invalidContract();
  }
  return value;
}

export function bool(value: unknown): boolean {
  if (typeof value !== 'boolean') return invalidContract();
  return value;
}

export function utc(value: unknown): string {
  if (!validUtcTimestamp(value)) return invalidContract();
  return value;
}

// The donation validators check controls before trimming. Location uses the reverse order.
export function contractText(value: unknown, max: number, controlsBeforeTrim = true): string {
  if (typeof value !== 'string') return invalidContract();
  const trimmed = value.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, '');
  if (!trimmed || [...trimmed].length > max ||
      /[\p{Cc}\p{Cs}]/u.test(controlsBeforeTrim ? value : trimmed)) return invalidContract();
  return trimmed;
}

export function distance(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value) ||
      !/^[0-9]{1,5}(?:\.[0-9]{1,3})?$/.test(String(value)) ||
      value < 0.001 || value > 99999.999) return invalidContract();
  return value;
}

export function windowOrder(start: string, end: string) {
  if (compareTimestamps(start, end) >= 0) invalidContract();
}

export const maxFoodItems = 10;
export type FoodItem = { name: string; category: Category | null };

export function foodItems(value: unknown): FoodItem[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > maxFoodItems) return invalidContract();
  return Array.from(value, (entry: unknown) => {
    const item = object(entry);
    if (Object.keys(item).some((key) => key !== 'name' && key !== 'category')) return invalidContract();
    return { name: contractText(item.name, 160), category: item.category == null ? null : code(item.category, categories) };
  });
}

export const syntheticDonationFields = { location_id: uuid, items: foodItems, collection_deadline: utc };
export const maxDonationPhotoChars = 524_288;
export function donationPhoto(value: unknown): string {
  if (typeof value !== 'string' || value.length < 4 || value.length > maxDonationPhotoChars ||
      value.length % 4 !== 0 || !/^[A-Za-z0-9+/]+={0,2}$/.test(value)) return invalidContract();
  return value;
}
export const donationFields = {
  location_id: uuid,
  food_name: (value: unknown) => contractText(value, 160),
  category: (value: unknown) => code(value, categories),
  total_servings: (value: unknown) => integer(value, 1),
  collection_deadline: utc,
  preparation_at: (value: unknown) => value === null ? null : utc(value),
};
export type SyntheticDonation = ReadFields<typeof syntheticDonationFields>;
export type SyntheticDonationEdit = Partial<Omit<SyntheticDonation, 'location_id'>> & {
  photo_base64?: string | null;
};
export const declarationFields = {
  storage_requirement: (value: unknown) => code(value, storageCodes),
  handling_declaration: (value: unknown) => contractText(value, 500),
  allergen_codes: (value: unknown) => codes(value, allergenCodes),
  allergens_known: bool,
};
export const foodRequestFields = {
  location_id: uuid,
  requested_servings: (value: unknown) => integer(value, 1),
  capacity_servings: (value: unknown) => integer(value, 1),
  urgency: (value: unknown) => code(value, urgencies),
  accepted_categories: (value: unknown) => codes(value, categories, 1),
  supported_storage: (value: unknown) => codes(value, storageCodes, 1),
  excluded_allergens: (value: unknown) => codes(value, allergenCodes),
  availability_start: utc,
  availability_end: utc,
  max_distance_km: distance,
};

type Readers = Record<string, (value: unknown) => unknown>;
type ReadFields<T extends Readers> = { [K in keyof T]: ReturnType<T[K]> };

export function readFields<T extends Readers>(readers: T, source: Record<string, unknown>): ReadFields<T> {
  return Object.fromEntries(Object.entries(readers).map(([field, read]) => [field, read(source[field])])) as ReadFields<T>;
}

export function partialFields<T extends Readers>(readers: T, source: Record<string, unknown>): Partial<ReadFields<T>> {
  const entries = Object.entries(source);
  if (!entries.length) return invalidContract();
  return Object.fromEntries(entries.map(([field, value]) => [
    field, Object.hasOwn(readers, field) ? readers[field](value) : invalidContract(),
  ])) as Partial<ReadFields<T>>;
}

export function donationCreate(value: unknown): DonationFields & Pick<DonationCreate, 'safety'> {
  const source = object(value);
  const fields = readFields(donationFields, { preparation_at: null, ...source });
  if (fields.preparation_at !== null) windowOrder(fields.preparation_at, fields.collection_deadline);
  const rawSafety = object(source.safety);
  const safety = readFields(declarationFields, rawSafety);
  if (rawSafety.attested !== true || (!safety.allergens_known && safety.allergen_codes.length)) return invalidContract();
  return { ...fields, safety: { ...safety, attested: true } };
}

export function donationPatch(value: unknown): DonationPatch {
  const { safety, ...fields } = object(value);
  const patch: DonationPatch = Object.keys(fields).length ? partialFields(donationFields, fields) : {};
  if (Object.hasOwn(object(value), 'safety')) {
    const { attested, ...changes } = object(safety);
    if (attested !== true) return invalidContract();
    if (!Object.keys(changes).length && !('food_name' in patch || 'category' in patch ||
        'preparation_at' in patch || 'collection_deadline' in patch)) return invalidContract();
    patch.safety = { ...(Object.keys(changes).length ? partialFields(declarationFields, changes) : {}), attested };
  } else if (!Object.keys(patch).length || 'food_name' in patch || 'category' in patch ||
      'preparation_at' in patch || 'collection_deadline' in patch) {
    return invalidContract();
  }
  return patch;
}

export function foodRequestCreate(value: unknown): FoodRequestCreate {
  const fields = readFields(foodRequestFields, object(value));
  windowOrder(fields.availability_start, fields.availability_end);
  if (fields.capacity_servings > fields.requested_servings) return invalidContract();
  return fields;
}

function tracked(source: Record<string, unknown>): TrackedResource {
  return {
    id: uuid(source.id), lifecycle: code(source.lifecycle, lifecycles),
    reserved_servings: integer(source.reserved_servings, 0),
    completed_servings: integer(source.completed_servings, 0),
    created_at: utc(source.created_at), updated_at: utc(source.updated_at),
  };
}

export function donationSummary(value: unknown): DonationSummary {
  const source = object(value);
  if (source.listing_kind === 'SYNTHETIC') {
    return {
      ...readFields(syntheticDonationFields, source), id: uuid(source.id), donor_org_id: uuid(source.donor_org_id),
      lifecycle: code(source.lifecycle, lifecycles), created_at: utc(source.created_at), updated_at: utc(source.updated_at),
      deadline_elapsed: bool(source.deadline_elapsed), listing_kind: 'SYNTHETIC', legacy_listing: bool(source.legacy_listing),
      status: code(source.status, showcaseStatuses),
      ...(source.photo_base64 === undefined ? {} : { photo_base64: donationPhoto(source.photo_base64) }),
      ...(source.has_reservation_history === undefined ? {} : { has_reservation_history: bool(source.has_reservation_history) }),
    };
  }
  const fields = readFields(donationFields, source);
  const status = tracked(source);
  if (fields.preparation_at !== null) windowOrder(fields.preparation_at, fields.collection_deadline);
  const available = integer(source.available_servings, 0);
  if (available !== fields.total_servings - status.reserved_servings - status.completed_servings) return invalidContract();
  const listing_kind = source.listing_kind === undefined ? 'DECLARED' : code(source.listing_kind, ['DECLARED'] as const);
  const result = {
    ...fields, ...status, donor_org_id: uuid(source.donor_org_id), available_servings: available,
    deadline_elapsed: bool(source.deadline_elapsed), listing_kind,
  };
  const safety = object(source.safety);
  const allergens = codes(safety.allergen_codes, allergenCodes);
  const known = bool(safety.allergens_known);
  if (!known && allergens.length) return invalidContract();
  return {
    ...result,
    safety: {
      storage_requirement: code(safety.storage_requirement, storageCodes),
      allergen_codes: allergens, allergens_known: known, donor_attested_at: utc(safety.donor_attested_at),
    },
  };
}

export function donationDetail(value: unknown): DonationDetail {
  const result = donationSummary(value);
  if (result.listing_kind === 'SYNTHETIC') return result;
  const source = object(value);
  if (!result.safety) return { ...result, safety: null };
  const { handling_declaration: text } = object(source.safety);
  return { ...result, safety: { ...result.safety, handling_declaration: text === null ? null : contractText(text, 500) } };
}

export function foodRequestDetail(value: unknown): FoodRequestDetail {
  const source = object(value);
  const fields = foodRequestCreate(source);
  const status = tracked(source);
  const remaining = integer(source.remaining_capacity_servings, 0);
  if (remaining !== fields.capacity_servings - status.reserved_servings - status.completed_servings) return invalidContract();
  const future = bool(source.availability_not_started);
  const elapsed = bool(source.availability_elapsed);
  if (future && elapsed) return invalidContract();
  return {
    ...fields, ...status, recipient_org_id: uuid(source.recipient_org_id),
    remaining_capacity_servings: remaining, availability_not_started: future, availability_elapsed: elapsed,
  };
}

export function locationChoice(value: unknown): LocationChoice {
  const item = object(value);
  return { id: uuid(item.id), label: contractText(item.label, 120, false) };
}

export function pagination(value: Pagination = {}): Required<Pagination> {
  return { limit: integer(value.limit ?? 20, 1, 100), offset: integer(value.offset ?? 0, 0, maxOffset) };
}

export function decodePage<T extends { id: string }>(
  value: unknown, decode: (entry: unknown) => T, requested: Required<Pagination>,
): Page<T> {
  const source = object(value);
  const { limit, offset } = requested;
  const total = integer(source.total, 0, Number.MAX_SAFE_INTEGER);
  if (source.limit !== limit || source.offset !== offset || !Array.isArray(source.items) ||
      source.items.length !== Math.min(limit, Math.max(0, total - offset))) return invalidContract();
  const items = Array.from(source.items, decode);
  if (new Set(items.map((entry) => entry.id)).size !== items.length) return invalidContract();
  return { items, limit, offset, total };
}
