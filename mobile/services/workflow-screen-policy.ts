import { buildDonationPatch, buildFoodRequestPatch, comparePatchFields } from './supply-demand-form-policy.ts';
import type { DonationEditDraft, FoodRequestDraft } from './supply-demand-form-policy.ts';
import type { MutationIntent } from './mutation-controller.ts';
import type { DonationDetail, DonationPatch, FoodRequestDetail, FoodRequestPatch } from './supply-demand-contracts.ts';
import { uuid } from './supply-demand-contracts.ts';
import { compareTimestamps, deviceLocalOffsets, timestampFromFields } from './supply-demand-time.ts';

export type LocalSelection = { date: string; time: string; offset?: string };
export type WorkflowRecord = DonationDetail | FoodRequestDetail;

function pad(value: number) {
  return String(value).padStart(2, '0');
}

export function pickerSeed(instant: Date): number {
  return Date.UTC(instant.getFullYear(), instant.getMonth(), instant.getDate(), instant.getHours(), instant.getMinutes());
}

export function pickerSelection(day: number, time: number): LocalSelection {
  const calendar = new Date(day);
  const clock = new Date(time);
  if (calendar.getUTCFullYear() < 1000 || calendar.getUTCFullYear() > 9999 ||
      !Number.isFinite(calendar.getTime()) || !Number.isFinite(clock.getTime())) {
    throw new RangeError('Choose a valid date and time.');
  }
  return {
    date: `${calendar.getUTCFullYear()}-${pad(calendar.getUTCMonth() + 1)}-${pad(calendar.getUTCDate())}`,
    time: `${pad(clock.getUTCHours())}:${pad(clock.getUTCMinutes())}`,
  };
}

export function localSelectionStatus(selection: LocalSelection) {
  const offsets = deviceLocalOffsets(selection.date, selection.time);
  const offset = offsets.length === 1 ? offsets[0] : selection.offset;
  return { offsets, value: offset && offsets.includes(offset)
    ? timestampFromFields(selection.date, selection.time, offset) : undefined };
}

export function resolveTime(selection?: LocalSelection | string, original?: string): string | undefined {
  if (!selection || typeof selection === 'string') return selection ?? original;
  const { value } = localSelectionStatus(selection);
  if (!value) throw new RangeError('Choose a valid local date and time.');
  // A minute picker cannot express the original seconds or microseconds. Keep them for the same occurrence.
  return original && value.slice(0, 16) === original.slice(0, 16) ? original : value;
}

export function resolvePreparation(selection?: LocalSelection | string | null, original?: string | null) {
  if (selection === null) return null;
  return resolveTime(selection, original ?? undefined) ?? null;
}

export function samePreparationTime(first: string | null, second: string | null) {
  return first === null || second === null ? first === second : compareTimestamps(first, second) === 0;
}

export function requireSelectedTime(label: string, selection?: LocalSelection, original?: string) {
  const value = resolveTime(selection, original);
  if (!value) throw new RangeError(`Choose ${label.toLowerCase()}.`);
  return value;
}

export function displayLocalTime(value: string) {
  const instant = new Date(value);
  const date = instant.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  const time = instant.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true });
  return `${date}, ${time}`;
}

export function seedForSelection(selection?: LocalSelection, original?: string) {
  if (selection) {
    return Date.parse(timestampFromFields(selection.date, selection.time, 'Z'));
  }
  return pickerSeed(original ? new Date(original) : new Date());
}

export function routeRecordId(value: unknown) {
  try {
    return uuid(value);
  } catch {
    return null;
  }
}

export function recoveryTarget(intent: Pick<MutationIntent<unknown>, 'route' | 'workflow' | 'kind'>) {
  const [, workflow, rawId, suffix, extra] = intent.route.split('/');
  if (workflow !== intent.workflow || extra !== undefined) return null;
  if (intent.kind === 'patch' && suffix === undefined) return routeRecordId(rawId);
  if (intent.kind === 'cancel' && suffix === 'cancel') return routeRecordId(rawId);
  return null;
}

export function reviewPatch(intent: Pick<MutationIntent<unknown>, 'kind' | 'body'>, latest: WorkflowRecord) {
  if (intent.kind !== 'patch') return [];
  // Only an in-memory, validated client intent reaches this function.
  const patch: DonationPatch | FoodRequestPatch = JSON.parse(intent.body);
  return comparePatchFields(patch, latest);
}

export function rebaseDonationEdit(base: DonationDetail, latest: DonationDetail, draft: DonationEditDraft, now = new Date()) {
  const intent = buildDonationPatch(base, draft, now);
  if (!intent || base === latest) return intent;
  const { total_servings, ...fields } = intent;
  const patch = buildDonationPatch(latest, {
    ...fields, total_servings: total_servings === undefined ? undefined : String(total_servings),
  }, now);
  if (patch?.safety && (base.food_name !== latest.food_name || base.category !== latest.category ||
      !samePreparationTime(base.preparation_at, latest.preparation_at) ||
      compareTimestamps(base.collection_deadline, latest.collection_deadline) !== 0 ||
      base.safety?.donor_attested_at !== latest.safety?.donor_attested_at)) {
    throw new RangeError('The food details or declaration changed. Review current details and reopen the edit before attesting.');
  }
  return patch;
}

export function rebaseRequestEdit(base: FoodRequestDetail, latest: FoodRequestDetail, draft: Partial<FoodRequestDraft>, now = new Date()) {
  const intent = buildFoodRequestPatch(base, draft, now);
  if (!intent || base === latest) return intent;
  const { requested_servings, capacity_servings, max_distance_km, ...fields } = intent;
  return buildFoodRequestPatch(latest, {
    ...fields,
    requested_servings: requested_servings === undefined ? undefined : String(requested_servings),
    capacity_servings: capacity_servings === undefined ? undefined : String(capacity_servings),
    max_distance_km: max_distance_km === undefined ? undefined : String(max_distance_km),
  }, now);
}
