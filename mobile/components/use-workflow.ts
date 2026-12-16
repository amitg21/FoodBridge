import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { AppState } from 'react-native';

import { createScopedPages, createScopedQuery } from '../services/scoped-query';
import { useSession } from '../services/session-provider';
import { supplyDemandAccess } from '../services/supply-demand-access';
import type { Page } from '../services/supply-demand-contracts';
import { losesReadScope, supplyDemandError } from '../services/supply-demand-errors';
import type { OrganisationScope } from '../services/supply-demand-session';

export function useWorkflowAccess() {
  const { state, supplyDemand } = useSession();
  const { scope: manager } = supplyDemand;
  const sequence = useRef(0);
  const focused = useRef(false);
  const [lookup, setLookup] = useState({ checked: false, fresh: false, denied: false, error: '', version: 0 });

  const refresh = useCallback(async () => {
    if (!focused.current || AppState.currentState === 'background' || AppState.currentState === 'inactive') return false;
    const request = ++sequence.current;
    setLookup((old) => ({ ...old, fresh: false, error: '' }));
    try {
      await manager.refresh();
      if (request !== sequence.current) return false;
      setLookup({ checked: true, fresh: true, denied: false, error: '', version: request });
      return true;
    } catch (error) {
      if (request !== sequence.current) return false;
      setLookup((old) => ({ ...old, checked: true, fresh: false,
        denied: losesReadScope(error), error: supplyDemandError(error).message }));
      return false;
    }
  }, [manager]);

  useEffect(() => manager.subscribeInvalidation(() => {
    setLookup((old) => ({ ...old, fresh: false }));
  }), [manager]);
  useEffect(() => manager.subscribeAccessChange(() => {
    setLookup((old) => ({ ...old, fresh: false }));
  }), [manager]);

  useFocusEffect(useCallback(() => {
    focused.current = true;
    void refresh();
    const listener = AppState.addEventListener('change', (next) => {
      if (next === 'active') void refresh();
      else {
        sequence.current += 1;
        setLookup((old) => ({ ...old, fresh: false }));
      }
    });
    return () => {
      focused.current = false;
      sequence.current += 1;
      listener.remove();
      setLookup((old) => ({ ...old, fresh: false }));
    };
  }, [refresh]));

  const account = state.status === 'signed-in' ? state.account : null;
  const current = manager.current();
  const scope = current && !lookup.denied && current.accountId === account?.id ? current : null;
  const membership = scope ? manager.membership() : { value: null, fresh: false };
  const access = supplyDemandAccess(account, membership.value, lookup.fresh && membership.fresh);
  const lastAccess = supplyDemandAccess(account, membership.value, true);
  const ticket = useCallback(() => {
    const version = sequence.current;
    return () => focused.current && version === sequence.current && !!scope && manager.isCurrent(scope) &&
      manager.membership().fresh;
  }, [manager, scope]);
  return { supplyDemand, scope, access, lastAccess, lookup, refresh, ticket };
}

export type WorkflowAccess = ReturnType<typeof useWorkflowAccess>;
export type ScopedView = WorkflowAccess & { scope: OrganisationScope };

export function useWorkflowPages<T extends { id: string }>(
  view: ScopedView, identity: string, read: (limit: number, offset: number) => Promise<Page<T>>,
) {
  const { scope, lookup, supplyDemand } = view;
  const [controller] = useState(() => createScopedPages<T>(supplyDemand.scope, 20, false));
  const snapshot = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  useEffect(() => controller.connect(), [controller]);
  useEffect(() => {
    if (!lookup.fresh) return;
    void controller.load(scope, identity, read);
    return () => controller.pause();
  }, [controller, scope, identity, read, lookup.fresh, lookup.version]);
  return { snapshot: snapshot.identity === identity ? snapshot : undefined, more: controller.loadMore, reload: controller.refresh };
}

export function useWorkflowDetail<T>(
  view: ScopedView, identity: string, read: () => Promise<T>, retain = true,
) {
  const { scope, lookup, supplyDemand } = view;
  const [controller] = useState(() => createScopedQuery<T | null>(supplyDemand.scope, null, false));
  const snapshot = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  useEffect(() => controller.connect(), [controller]);
  useEffect(() => {
    if (!lookup.fresh) return;
    void controller.load(scope, identity, read, retain);
    return () => retain ? controller.pause() : controller.clear();
  }, [controller, scope, identity, read, lookup.fresh, lookup.version, retain]);
  useEffect(() => {
    if (!retain) return supplyDemand.scope.subscribeAccessChange(controller.clear);
  }, [controller, retain, supplyDemand]);
  return snapshot;
}

export function useSavedPrimaryLocation(view: ScopedView, enabled = true) {
  const { api, session } = useSession();
  const { organisationId } = view.scope;
  const read = useCallback(() => enabled
    ? session.authorized((access) => api.primaryLocation(access, organisationId))
    : Promise.resolve(null), [api, enabled, organisationId, session]);
  return useWorkflowDetail(view, 'primary-location', read, false);
}
