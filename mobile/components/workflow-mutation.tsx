import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';

import { Busy, Button, Card, Copy, Heading, Message } from './form';
import type { ScopedView } from './use-workflow';
import type { MutationIntent, MutationState } from '../services/mutation-controller';
import { supplyDemandError } from '../services/supply-demand-errors';

type Workflow = MutationIntent<unknown>['workflow'];
type Review = { lines: string[]; more?: boolean };

export function useMutationState(view: ScopedView, workflow: Workflow) {
  const { mutations } = view.supplyDemand;
  const snapshot = useCallback(() => mutations.state(workflow), [mutations, workflow]);
  return useSyncExternalStore(mutations.subscribe, snapshot, snapshot);
}

export function mutationPending(state: MutationState<unknown>) {
  return state.status !== 'idle' && state.status !== 'rejected';
}

export function WorkflowMutation({ view, workflow, canRetry, readSuccess, readReview, completed, openHistory }: {
  view: ScopedView; workflow: Workflow; canRetry: boolean;
  readSuccess: (result: unknown) => Promise<string>;
  readReview: (intent: MutationIntent<unknown>) => Promise<Review>;
  completed: (id: string) => void;
  openHistory?: () => void;
}) {
  const { lookup, scope, refresh, supplyDemand } = view;
  const { mutations } = supplyDemand;
  const state = useMutationState(view, workflow);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [review, setReview] = useState<{ report: Review; version: number }>();
  const running = useRef(false);
  const attempted = useRef<MutationState<unknown> | undefined>(undefined);
  const refreshFor = useRef<MutationState<unknown> | undefined>(undefined);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (state.status !== 'rejected' || refreshFor.current === state ||
        !['refresh-access', 'refresh-detail', 'refresh-locations'].includes(state.error.action)) return;
    refreshFor.current = state;
    void refresh();
  }, [state, refresh]);

  async function read(reviewing: boolean) {
    if (running.current || !lookup.fresh) return;
    const intent = mutations.pendingIntent(workflow, scope);
    if (!intent) return;
    const current = view.ticket();
    if (!current()) return;
    running.current = true;
    setBusy(true);
    setError('');
    try {
      if (reviewing) {
        const report = await mutations.readForReconciliation(workflow, scope, () => readReview(intent));
        if (report && current() && mounted.current) setReview({ report, version: lookup.version });
      } else {
        const id = await mutations.readAfterSuccess(intent, readSuccess);
        if (id && current() && mounted.current && mutations.finishReviewed(workflow, scope)) completed(id);
      }
    } catch (failure) {
      if (current() && mounted.current) setError(supplyDemandError(failure).message);
    } finally {
      running.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  useEffect(() => {
    if (state.status !== 'succeeded' || !lookup.fresh || attempted.current === state) return;
    attempted.current = state;
    void read(false);
  });

  if (state.status === 'sending') return <Busy label="Sending the update." />;
  if (state.status === 'rejected') return <Message tone="error">
    {state.error.message}{state.error.code === 'OPEN_REQUEST_CONFLICT'
      ? ' An elapsed request still occupies its location while it is marked Open.' : ''}
  </Message>;
  if (state.status !== 'succeeded' && state.status !== 'ambiguous' && state.status !== 'reconcile') return null;

  return <Card>
    <Heading>{state.status === 'succeeded' ? 'Update received' : 'Review the previous update'}</Heading>
    {state.status === 'succeeded' ? <Copy>Load the current record before continuing.</Copy> : <>
      <Message tone="error">{state.error.message}</Message>
      <Copy>The update may have been saved. Review current records before starting another submission.</Copy>
    </>}
    {error ? <Message tone="error">{error}</Message> : null}
    {state.status === 'succeeded' ? <Button label="Retry current read" busy={busy} disabled={!lookup.fresh}
      secondary onPress={() => void read(false)} /> : <>
      {state.status === 'ambiguous' && canRetry && <Button label="Retry the same update" disabled={!lookup.fresh || busy}
        onPress={() => {
          const intent = mutations.pendingIntent(workflow, scope);
          if (intent && view.ticket()()) { setError(''); void mutations.retry(intent); }
        }} />}
      <Button label="Read current records" busy={busy} secondary disabled={!lookup.fresh} onPress={() => void read(true)} />
      {openHistory && <Button label="Open history to review more records" disabled={busy} secondary onPress={openHistory} />}
      {review && lookup.fresh && lookup.version === review.version && <>
        {review.report.lines.map((line, index) => <Copy key={index}>{line}</Copy>)}
        {review.report.more && <Copy>More records are available in the list.</Copy>}
        <Copy>Matching values do not identify who submitted a change.</Copy>
        <Button label="I reviewed the current records" disabled={busy} onPress={() => {
          if (view.ticket()() && mutations.finishReviewed(workflow, scope)) { setReview(undefined); void refresh(); }
        }} />
      </>}
    </>}
  </Card>;
}
