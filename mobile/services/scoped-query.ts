import { integer, maxOffset } from './supply-demand-contracts.ts';
import type { Page } from './supply-demand-contracts.ts';
import { losesReadScope, supplyDemandError } from './supply-demand-errors.ts';
import type { OrganisationScope, OrganisationSession } from './supply-demand-session.ts';

type PageState<T> = {
  status: 'loading' | 'ready' | 'empty' | 'refreshing' | 'loading-more' | 'error' | 'stale';
  items: readonly T[];
  total: number | null;
  nextOffset: number | null;
  error?: ReturnType<typeof supplyDemandError>;
};

export function createScopedQuery<T>(
  session: Pick<OrganisationSession, 'isCurrent' | 'subscribeInvalidation'>,
  empty: T,
  listen = true,
) {
  type Status = 'loading' | 'ready' | 'refreshing' | 'error' | 'stale';
  type Snapshot = { status: Status; data: T; readOnly: boolean; identity?: string; error?: ReturnType<typeof supplyDemandError> };
  let generation = 0;
  let scope: OrganisationScope | undefined;
  let snapshot: Snapshot = { status: 'loading', data: empty, readOnly: true };
  let disposed = false;
  const listeners = new Set<() => void>();
  function publish(value: Snapshot) {
    snapshot = value;
    for (const listener of listeners) listener();
  }

  function clear() {
    generation += 1;
    scope = undefined;
    publish({ status: 'loading', data: empty, readOnly: true });
  }

  const connect = () => session.subscribeInvalidation(clear);
  const unsubscribe = listen ? connect() : undefined;
  return {
    connect,
    getSnapshot: () => snapshot,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    clear,
    pause() {
      generation += 1;
      if (snapshot.data !== empty) publish({ ...snapshot, status: 'stale', readOnly: true });
    },
    async load(expected: OrganisationScope, identity: string, read: () => Promise<T>, retain = true) {
      if (disposed || !session.isCurrent(expected)) return;
      const sequence = ++generation;
      const previous = scope === expected && snapshot.identity === identity && retain ? snapshot.data : empty;
      scope = expected;
      publish({ status: previous === empty ? 'loading' : 'refreshing', data: previous, readOnly: true, identity });
      try {
        const value = await read();
        if (sequence !== generation || !session.isCurrent(expected)) return;
        publish({ status: 'ready', data: value, readOnly: false, identity });
      } catch (error) {
        if (sequence !== generation || !session.isCurrent(expected)) return;
        const data = losesReadScope(error) ? empty : previous;
        publish({ status: data === empty ? 'error' : 'stale', data, readOnly: true, error: supplyDemandError(error), identity });
      }
    },
    dispose() {
      disposed = true;
      unsubscribe?.();
      listeners.clear();
      clear();
    },
  };
}

export function createScopedPages<T extends { id: string }>(
  session: Pick<OrganisationSession, 'isCurrent' | 'subscribeInvalidation'>, limit = 20, listen = true,
) {
  integer(limit, 1, 100);
  const empty: PageState<T> = { status: 'loading', items: [], total: null, nextOffset: null };
  const query = createScopedQuery(session, empty, false);
  let active: { scope: OrganisationScope; identity: string; read: (limit: number, offset: number) => Promise<Page<T>> } | undefined;
  let disposed = false;
  let paging = false;
  function connect() {
    const detach = session.subscribeInvalidation(() => {
      active = undefined;
      paging = false;
    });
    const detachQuery = query.connect();
    return () => { detach(); detachQuery(); };
  }
  const unsubscribe = listen ? connect() : undefined;
  let last = query.getSnapshot();
  let snapshot = { ...empty, readOnly: true, error: last.error, identity: last.identity };

  async function readPage(expected: NonNullable<typeof active>, offset: number, rows: readonly T[]) {
    await query.load(expected.scope, expected.identity, async () => {
      const page = await expected.read(limit, offset);
      const byId = new Map(rows.map((item) => [item.id, item]));
      for (const item of page.items) byId.set(item.id, item);
      const items = [...byId.values()];
      const next = offset + page.items.length;
      return {
        status: items.length ? 'ready' : 'empty', items, total: page.total,
        nextOffset: page.items.length && next < page.total && next <= maxOffset ? next : null,
      };
    });
  }

  return {
    connect,
    subscribe: query.subscribe,
    getSnapshot() {
      const base = query.getSnapshot();
      if (base === last) return snapshot;
      const status = base.status === 'ready' ? base.data.status :
        base.status === 'refreshing' && paging ? 'loading-more' : base.status;
      last = base;
      snapshot = { ...base.data, status, readOnly: base.readOnly, error: base.error, identity: base.identity };
      return snapshot;
    },
    load(scope: OrganisationScope, identity: string, read: NonNullable<typeof active>['read']) {
      if (disposed || !session.isCurrent(scope)) return;
      paging = false;
      active = { scope, identity, read };
      return readPage(active, 0, []);
    },
    refresh() {
      if (!active) return;
      paging = false;
      return readPage(active, 0, []);
    },
    loadMore() {
      const state = query.getSnapshot();
      const next = state.data.nextOffset;
      if (!active || state.status !== 'ready' || next === null || next > maxOffset) return;
      paging = true;
      return readPage(active, next, state.data.items);
    },
    pause: query.pause,
    dispose() {
      disposed = true;
      active = undefined;
      unsubscribe?.();
      query.dispose();
    },
  };
}
