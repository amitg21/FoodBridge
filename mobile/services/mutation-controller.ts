import { mayHaveCommitted, supplyDemandError } from './supply-demand-errors.ts';
import type { OrganisationScope, OrganisationSession } from './supply-demand-session.ts';

type Kind = 'create' | 'cancel' | 'patch' | 'location';
type Workflow = 'donations' | 'requests' | 'locations' | 'reservations';
declare const resultType: unique symbol;

export type MutationIntent<Result> = Readonly<{
  scope: OrganisationScope;
  workflow: Workflow;
  kind: Kind;
  route: string;
  body: string;
  [resultType]?: Result;
}>;

type Dispatch<Result> = (body: string, key?: string, beforeDispatch?: () => void) => Promise<Result>;
const dispatchers = new WeakMap<MutationIntent<unknown>, Dispatch<unknown>>();

export type MutationState<Result> =
  | { status: 'idle' | 'sending' | 'obsolete' | 'blocked' }
  | { status: 'ambiguous' | 'reconcile' | 'rejected'; error: ReturnType<typeof supplyDemandError> }
  | { status: 'succeeded'; result: Result };

export type MutationClock = () => { wall: number; monotonic: number };
export type SecureKeySource = () => string | Promise<string>;
const replayBudget = 23 * 60 * 60 * 1000;
const clockTolerance = 60_000;
const idle = { status: 'idle' } as const;
const replayError = {
  code: 'unknown', message: 'The replay window cannot be confirmed. Review current records.', action: 'reconcile',
} as const;
class ReplayWindowError extends Error {}

function sameIntent(a: MutationIntent<unknown>, b: MutationIntent<unknown>) {
  return a.scope === b.scope && a.kind === b.kind && a.route === b.route && a.body === b.body;
}

export function createMutationController(
  scope: Pick<OrganisationSession, 'isCurrent' | 'subscribeInvalidation'>,
  keySource?: SecureKeySource,
  clock: MutationClock = () => ({ wall: Date.now(), monotonic: globalThis.performance?.now() ?? NaN }),
) {
  type Pending = {
    intent: MutationIntent<unknown>;
    state: MutationState<unknown>;
    first: ReturnType<MutationClock>;
    last: ReturnType<MutationClock>;
    key?: string;
    uncertain: boolean;
    reviewed: boolean;
    readSequence: number;
  };
  // One unresolved operation per workflow, including across screen navigation.
  const operations = new Map<Workflow, Pending>();
  const listeners = new Set<() => void>();
  const notify = () => { for (const listener of listeners) listener(); };
  const unsubscribe = scope.subscribeInvalidation(() => { operations.clear(); notify(); });
  let disposed = false;
  const current = (entry: Pending) => !disposed && scope.isCurrent(entry.intent.scope) &&
    operations.get(entry.intent.workflow) === entry;

  function canReplay(entry: Pending) {
    const now = clock();
    const wall = now.wall - entry.first.wall;
    const elapsed = now.monotonic - entry.first.monotonic;
    const valid = [wall, elapsed, now.wall, now.monotonic].every(Number.isFinite) &&
      now.wall >= entry.last.wall && now.monotonic >= entry.last.monotonic &&
      wall >= 0 && elapsed >= 0 && Math.max(wall, elapsed) < replayBudget &&
      Math.abs(wall - elapsed) <= clockTolerance;
    if (valid) entry.last = now;
    return valid;
  }

  async function run<Result>(entry: Pending, intent: MutationIntent<Result>, retry: boolean): Promise<MutationState<Result>> {
    entry.state = { status: 'sending' };
    notify();
    if (!retry && (intent.kind === 'create' || intent.kind === 'cancel')) {
      try {
        const key = await keySource?.();
        if (typeof key !== 'string' || !/^[A-Za-z0-9._~-]{1,128}$/.test(key)) throw new Error();
        entry.key = key;
      } catch {
        if (!current(entry)) return { status: 'obsolete' };
        const failure = {
          status: 'rejected',
          error: { code: 'configuration', message: 'Secure operation keys are unavailable on this device.', action: 'review' },
        } as const;
        entry.state = failure;
        notify();
        return failure;
      }
    }
    if (!current(entry)) return { status: 'obsolete' };
    try {
      const beforeDispatch = () => {
        if (!current(entry)) throw new Error('The operation scope changed.');
        if (retry && !canReplay(entry)) throw new ReplayWindowError();
      };
      beforeDispatch();
      const dispatch = dispatchers.get(intent) as Dispatch<Result> | undefined;
      if (!dispatch) throw new TypeError('The prepared operation is unavailable.');
      const result = await dispatch(intent.body, entry.key, beforeDispatch);
      if (!current(entry)) return { status: 'obsolete' };
      entry.state = { status: 'succeeded', result };
      notify();
      return { status: 'succeeded', result };
    } catch (error) {
      if (!current(entry)) return { status: 'obsolete' };
      if (error instanceof ReplayWindowError) {
        entry.state = { status: 'reconcile', error: replayError };
        notify();
        return entry.state;
      }
      const safe = supplyDemandError(error);
      const wasUncertain = entry.uncertain;
      const ambiguous = mayHaveCommitted(error);
      entry.uncertain = wasUncertain || ambiguous;
      const status = entry.uncertain ?
        (entry.key && ambiguous && safe.code !== 'IDEMPOTENCY_CONFLICT' ? 'ambiguous' : 'reconcile') : 'rejected';
      entry.state = { status, error: safe };
      notify();
      return entry.state;
    }
  }

  return {
    state: (workflow: Workflow) => operations.get(workflow)?.state ?? idle,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    pendingIntent(workflow: Workflow, expected: OrganisationScope) {
      const entry = operations.get(workflow);
      return entry?.intent.scope === expected && current(entry) ? entry.intent : undefined;
    },
    async submit<Result>(intent: MutationIntent<Result>): Promise<MutationState<Result>> {
      if (disposed || !scope.isCurrent(intent.scope)) return { status: 'obsolete' };
      if (!dispatchers.has(intent)) return { status: 'blocked' };
      const active = operations.get(intent.workflow);
      if (active && active.state.status !== 'rejected') return { status: 'blocked' };
      const first = clock();
      const entry: Pending = {
        intent: Object.freeze(intent), state: { status: 'sending' }, first, last: first,
        uncertain: false, reviewed: false, readSequence: 0,
      };
      operations.set(intent.workflow, entry);
      return run(entry, intent, false);
    },
    async retry<Result>(intent: MutationIntent<Result>): Promise<MutationState<Result>> {
      const entry = operations.get(intent.workflow);
      if (!entry || !current(entry)) return { status: 'obsolete' };
      if (entry.state.status !== 'ambiguous' || !entry.key || !sameIntent(entry.intent, intent)) return { status: 'blocked' };
      // Dispatch the original closure. A new caller cannot change the bytes or the request.
      return run(entry, entry.intent as MutationIntent<Result>, true);
    },
    async readAfterSuccess<Result, Detail>(intent: MutationIntent<Result>, read: (value: Result) => Promise<Detail>) {
      const entry = operations.get(intent.workflow);
      if (!entry || !current(entry) || !sameIntent(entry.intent, intent) || entry.state.status !== 'succeeded') return undefined;
      const sequence = ++entry.readSequence;
      entry.reviewed = false;
      try {
        const detail = await read(entry.state.result as Result);
        if (!current(entry) || sequence !== entry.readSequence) return undefined;
        entry.reviewed = true;
        return detail;
      } catch (error) {
        if (current(entry) && sequence === entry.readSequence) throw error;
        return undefined;
      }
    },
    async readForReconciliation<Detail>(workflow: Workflow, expected: OrganisationScope, read: () => Promise<Detail>) {
      const entry = operations.get(workflow);
      if (!entry || entry.intent.scope !== expected || !current(entry) ||
          (entry.state.status !== 'ambiguous' && entry.state.status !== 'reconcile')) return undefined;
      const version = entry.state;
      const sequence = ++entry.readSequence;
      try {
        const detail = await read();
        if (!current(entry) || entry.state !== version || sequence !== entry.readSequence) return undefined;
        entry.reviewed = true;
        // A reviewed operation may be followed by a new intent. It cannot be replayed as well.
        entry.state = { status: 'reconcile', error: version.error };
        notify();
        return detail;
      } catch (error) {
        if (current(entry) && entry.state === version && sequence === entry.readSequence) throw error;
        return undefined;
      }
    },
    finishReviewed(workflow: Workflow, expected: OrganisationScope) {
      const entry = operations.get(workflow);
      if (!entry || entry.intent.scope !== expected || !current(entry) || entry.state.status === 'sending' ||
          (entry.uncertain && entry.state.status !== 'succeeded' && !entry.reviewed) ||
          (entry.key && entry.state.status === 'succeeded' && !entry.reviewed)) return false;
      const removed = operations.delete(workflow);
      if (removed) notify();
      return removed;
    },
    dispose() {
      disposed = true;
      operations.clear();
      unsubscribe();
      notify();
      listeners.clear();
    },
  };
}

export function mutationIntent<Result>(
  scope: OrganisationScope, workflow: Workflow, kind: Kind, route: string, body: string,
  dispatch: Dispatch<Result>,
): MutationIntent<Result> {
  const intent = Object.freeze({ scope, workflow, kind, route, body });
  dispatchers.set(intent, dispatch);
  return intent;
}
