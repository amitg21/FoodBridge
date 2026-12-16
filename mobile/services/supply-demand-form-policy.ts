import {
  donationCreate, foodRequestCreate, invalidContract, maxDistanceThousandths, maxServings,
} from './supply-demand-contracts.ts';
import type {
  DeclarationInput, DeclaredDonationDetail, DonationCreate, DonationDetail, DonationFields, DonationPatch, FoodRequestCreate,
  FoodRequestDetail, FoodRequestPatch,
} from './supply-demand-contracts.ts';
import { canonicalTimestamp, compareTimestamps } from './supply-demand-time.ts';

export function servingQuantity(text: string): number {
  if (!/^[0-9]{1,10}$/.test(text)) throw new RangeError('Enter a whole number of servings.');
  const value = Number(text);
  if (value < 1 || value > maxServings) throw new RangeError('The serving count is outside the supported range.');
  return value;
}

export function distanceThousandths(text: string): number {
  if (!/^[0-9]{1,5}(?:\.[0-9]{1,3})?$/.test(text)) {
    throw new RangeError('Enter a distance with up to three decimal places.');
  }
  const [whole, fraction = ''] = text.split('.');
  const value = Number(whole) * 1000 + Number(fraction.padEnd(3, '0'));
  if (value < 1 || value > maxDistanceThousandths) throw new RangeError('Enter a distance from 0.001 to 99999.999 km.');
  return value;
}

export type DonationDraft = Omit<DonationCreate, 'total_servings' | 'safety'> & {
  total_servings: string;
  safety: DeclarationInput & { attested: boolean };
};
export type FoodRequestDraft = Omit<FoodRequestCreate, 'requested_servings' | 'capacity_servings' | 'max_distance_km'> & {
  requested_servings: string;
  capacity_servings: string;
  max_distance_km: string;
};

function checkDonationClock(fields: DonationFields, now: Date) {
  const current = now.toISOString();
  if ((fields.preparation_at !== null && compareTimestamps(fields.preparation_at, current) > 0) ||
      compareTimestamps(fields.collection_deadline, current) <= 0) {
    throw new RangeError('Choose a preparation time at or before now and a pickup deadline in the future.');
  }
}

function checkRequestClock(fields: FoodRequestCreate, now: Date) {
  if (compareTimestamps(fields.availability_end, now.toISOString()) <= 0) {
    throw new RangeError('The availability end must be in the future.');
  }
}

export function buildDonationCreate(draft: DonationDraft, now = new Date()): DonationCreate {
  const validated = donationCreate({
    ...draft,
    total_servings: servingQuantity(draft.total_servings),
    preparation_at: draft.preparation_at == null ? null : canonicalTimestamp(draft.preparation_at),
    collection_deadline: canonicalTimestamp(draft.collection_deadline),
  });
  checkDonationClock(validated, now);
  return validated;
}

export function buildFoodRequestCreate(draft: FoodRequestDraft, now = new Date()): FoodRequestCreate {
  const validated = foodRequestCreate({
    ...draft,
    requested_servings: servingQuantity(draft.requested_servings),
    capacity_servings: servingQuantity(draft.capacity_servings),
    max_distance_km: distanceThousandths(draft.max_distance_km) / 1000,
    availability_start: canonicalTimestamp(draft.availability_start),
    availability_end: canonicalTimestamp(draft.availability_end),
  });
  checkRequestClock(validated, now);
  return validated;
}

function equivalent(first: unknown, second: unknown) {
  if (Array.isArray(first) && Array.isArray(second)) {
    const sorted = [...second].sort();
    return first.length === second.length && [...first].sort().every((value, index) => value === sorted[index]);
  }
  return first === second;
}

// Retain the original wire string for equivalent instants, including server microseconds.
function timestampEdit(current: string, draft?: string) {
  if (draft === undefined || compareTimestamps(current, draft) === 0) return current;
  return canonicalTimestamp(draft);
}

function preparationEdit(current: string | null, draft?: string | null) {
  if (draft === undefined || draft === null) return draft === undefined ? current : null;
  return current === null ? canonicalTimestamp(draft) : timestampEdit(current, draft);
}

function changes<T extends object>(previous: T, next: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(next).filter(([key, value]) => !equivalent(previous[key as keyof T], value)),
  ) as Partial<T>;
}

export type DonationEditDraft = Partial<Omit<DonationDraft, 'safety'>> & {
  safety?: Partial<DeclarationInput> & { attested?: boolean };
};

export function buildDonationPatch(current: DeclaredDonationDetail, draft: DonationEditDraft, now = new Date()): DonationPatch | null {
  if (!current.safety) return invalidContract();
  const { handling_declaration } = current.safety;
  if (handling_declaration === null) return invalidContract();
  const old = donationCreate({ ...current, safety: { ...current.safety, attested: true } });
  const next = donationCreate({
    ...old, ...draft,
    total_servings: draft.total_servings === undefined ? old.total_servings : servingQuantity(draft.total_servings),
    preparation_at: preparationEdit(old.preparation_at, draft.preparation_at),
    collection_deadline: timestampEdit(old.collection_deadline, draft.collection_deadline),
    safety: { ...old.safety, ...draft.safety, attested: true },
  });
  const { safety: oldSafety, ...oldFields } = old;
  const { safety: nextSafety, ...nextFields } = next;
  const patch: DonationPatch = changes(oldFields, nextFields);
  const declaration = changes(oldSafety, nextSafety);
  const substantive = Object.keys(declaration).length > 0 ||
    'food_name' in patch || 'category' in patch || 'preparation_at' in patch || 'collection_deadline' in patch;
  if (substantive) {
    if (draft.safety?.attested !== true) throw new RangeError('Confirm a fresh donor declaration for these changes.');
    checkDonationClock(next, now);
    patch.safety = { ...declaration, attested: true };
  }
  return Object.keys(patch).length ? patch : null;
}

export function buildFoodRequestPatch(current: FoodRequestDetail, draft: Partial<FoodRequestDraft>, now = new Date()): FoodRequestPatch | null {
  const old = foodRequestCreate(current);
  const next = foodRequestCreate({
    ...old, ...draft,
    requested_servings: draft.requested_servings === undefined ? old.requested_servings : servingQuantity(draft.requested_servings),
    capacity_servings: draft.capacity_servings === undefined ? old.capacity_servings : servingQuantity(draft.capacity_servings),
    max_distance_km: draft.max_distance_km === undefined ? old.max_distance_km : distanceThousandths(draft.max_distance_km) / 1000,
    availability_start: timestampEdit(old.availability_start, draft.availability_start),
    availability_end: timestampEdit(old.availability_end, draft.availability_end),
  });
  const patch = changes(old, next);
  if (!Object.keys(patch).length) return null;
  checkRequestClock(old, now);
  checkRequestClock(next, now);
  return patch;
}

// Compare only the submitted fields with the latest detail. Matching values do not identify a writer.
export function comparePatchFields(patch: object, latest: DonationDetail | FoodRequestDetail) {
  function compare(pending: object, current: object, prefix = ''): { field: string; matches: boolean }[] {
    return Object.entries(pending).flatMap(([field, value]) => {
      if (field === 'attested') return [];
      const persisted = current[field as keyof typeof current] as unknown;
      if (field === 'photo_base64') {
        // The server normalises uploaded bytes so only removal can be compared.
        return value === null ? [{ field, matches: persisted == null }] : [];
      }
      if (field === 'safety' && typeof persisted === 'object' && persisted !== null) return compare(value, persisted, 'safety.');
      const matches = field === 'items'
        ? JSON.stringify(value) === JSON.stringify(persisted)
        : typeof value === 'string' && typeof persisted === 'string' &&
        ['preparation_at', 'collection_deadline', 'availability_start', 'availability_end'].includes(field)
        ? compareTimestamps(value, persisted) === 0 : equivalent(value, persisted);
      return [{ field: prefix + field, matches }];
    });
  }
  return compare(patch, latest);
}
