import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Alert } from 'react-native';

import { donationStatus, foodItemNames } from '../services/donation-display';
import { canChangeResource } from '../services/supply-demand-access';
import type { DonationDetail, DonationFilters, DonationSummary } from '../services/supply-demand-contracts';
import { compareTimestamps } from '../services/supply-demand-time';
import { displayLocalTime, recoveryTarget, reviewPatch, routeRecordId } from '../services/workflow-screen-policy';
import { FoodListingDetails } from './food-listing-details';
import { PostFoodForm } from './post-food-form';
import { DonationPickups } from './pickups';
import { Busy, Button, Copy, Message, Screen } from './form';
import { PageHeading, FilterChips, ListingRow, ResultsList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { readable } from './workflow-fields';
import { mutationPending, useMutationState, WorkflowMutation } from './workflow-mutation';

type Mode = 'dashboard' | 'history' | 'new' | 'detail' | 'edit';
const workflow = 'donations';
const base = '/donations';
type DonationStatusFilter = NonNullable<DonationFilters['status']> | 'ALL';

const activeFilters = [
  { value: 'ALL', label: 'All' }, { value: 'RESERVED', label: 'Reserved' }, { value: 'AVAILABLE', label: 'Available' },
] as const;
const historyFilters = [
  { value: 'ALL', label: 'All' }, { value: 'COMPLETED', label: 'Completed' },
  { value: 'CANCELLED', label: 'Cancelled' }, { value: 'EXPIRED', label: 'Expired' },
] as const;

function title(row: DonationSummary) {
  return 'items' in row ? foodItemNames(row.items) : row.food_name;
}

function RecordCard({ record, now }: { record: DonationDetail; now: Date }) {
  const deadlineElapsed = record.deadline_elapsed || compareTimestamps(record.collection_deadline, now.toISOString()) <= 0;
  const items = record.listing_kind === 'SYNTHETIC'
    ? record.items : [{ name: record.food_name, category: record.category }];
  return <FoodListingDetails items={items} deadline={record.collection_deadline}
    photo={record.listing_kind === 'SYNTHETIC' ? record.photo_base64 : undefined}
    status={donationStatus({ ...record, deadline_elapsed: deadlineElapsed })} />;
}

export function DonationsScreen({ mode }: { mode: Mode }) {
  const view = useWorkflowAccess();
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string }>();
  const id = routeRecordId(params.id);
  const allowed = view.access.canReadDonations;
  if (!view.scope || !allowed || ((mode === 'detail' || mode === 'edit') && !id)) return <Screen
    underHeader={mode !== 'dashboard' && mode !== 'history'}
    aboveTabs={mode === 'dashboard' || mode === 'history'}>
    <PageHeading title="Donations" />
    {!view.lookup.checked ? <Busy label="Checking your organisation." /> :
      <Message tone="error">{view.lookup.error || 'This page is unavailable. Check your organisation on Home.'}</Message>}
    <Button label="Manage organisation" secondary onPress={() => router.push('/manage-organisation')} />
    {!view.lookup.fresh && <Button label="Refresh organisation" onPress={() => void view.refresh()} />}
  </Screen>;
  const scoped = { ...view, scope: view.scope };
  const key = `${view.scope.epoch}/${workflow}/${mode}/${id ?? ''}`;
  if (mode === 'dashboard' || mode === 'history') {
    return <RecordList key={key} view={scoped} history={mode === 'history'} />;
  }
  return <RecordScreen key={key} view={scoped} id={mode === 'new' ? null : id} mode={mode} />;
}

function RecordList({ view, history }: { view: ScopedView; history: boolean }) {
  const router = useRouter();
  const [status, setStatus] = useState<DonationStatusFilter>('ALL');
  const { scope, supplyDemand, lookup, refresh } = view;
  const state = useMutationState(view, workflow);
  const read = useCallback((limit: number, offset: number) =>
    supplyDemand.donations.list(scope, { limit, offset, view: history ? 'history' : 'active',
      status: status === 'ALL' ? undefined : status }),
  [scope, supplyDemand, status, history]);
  const { snapshot, more } = useWorkflowPages<DonationSummary>(view, JSON.stringify([history, status]), read);
  const fresh = lookup.fresh && snapshot?.readOnly === false;
  const items = snapshot?.items ?? [];
  useEffect(() => {
    if (history || !fresh) return;
    const now = Date.now();
    const next = Math.min(...(snapshot?.items ?? []).flatMap((item) =>
      Date.parse(item.collection_deadline) > now ? [Date.parse(item.collection_deadline)] : []));
    if (!Number.isFinite(next)) return;
    const timer = setTimeout(() => void refresh(), Math.min(next - now + 1, 2_147_483_647));
    return () => clearTimeout(timer);
  }, [fresh, history, refresh, snapshot?.items]);

  return <ResultsList items={items}
    refresh={() => void refresh()} refreshing={snapshot?.status === 'refreshing'}
    header={<>
        <PageHeading title={history ? 'Donation history' : 'Donations'} />
        {lookup.error ? <Message tone="error">{lookup.error}</Message> : null}
        <RecordRecovery view={view} history={history} completed={(id) => router.push(`${base}/${id}`)} />
        {view.access.canWriteDonations && !history && <Button label="Post food"
          disabled={!fresh || mutationPending(state)} onPress={() => router.push('/donations/new')} />}
        {!history && view.access.canDiscoverRecipients &&
          <Button label="Discover recipients" icon="place" secondary onPress={() => router.push('/recipient-discovery')} />}
        <FilterChips label="Donation status" value={status} onChange={setStatus} disabled={!lookup.fresh}
          options={history ? historyFilters : activeFilters} />
        {(!snapshot || snapshot.status === 'loading') && !lookup.error && <Busy label="Loading donations" />}
        {items.length > 0 && !fresh && <Message>Previously loaded records are read-only until refreshed.</Message>}
        {snapshot?.error ? <Message tone="error">{snapshot.error.message}</Message> : null}
        {(lookup.error || snapshot?.error) && <Button label="Try again" secondary onPress={() => void refresh()} />}
        {snapshot?.status === 'empty' && <Copy>No donations match these filters.</Copy>}
      </>}
      row={(item) => <ListingRow title={title(item)} onPress={() => router.push(`${base}/${item.id}`)}
        badge={donationStatus(item)}
        action={'status' in item && item.status === 'RESERVED' && <Button label="Show handover code" icon="key"
          secondary onPress={() => router.push(`${base}/${item.id}`)} />}>
        Pickup by {displayLocalTime(item.collection_deadline)}
      </ListingRow>}
      footer={snapshot?.nextOffset != null && <Button label="Load more" secondary disabled={!fresh}
        busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function RecordScreen({ view, id, mode }: { view: ScopedView; id: string | null; mode: 'new' | 'detail' | 'edit' }) {
  const router = useRouter();
  const { scope, supplyDemand, lookup, refresh } = view;
  const noun = 'donation';
  const state = useMutationState(view, workflow);
  const record = useCallback(() => id
    ? supplyDemand.donations.detail(scope, id)
    : Promise.resolve(null), [id, scope, supplyDemand]);
  const detail = useWorkflowDetail<DonationDetail | null>(view, id ?? 'create', record);
  const current = detail?.data;
  const now = useRecordClock(current);
  const hasHistory = !!current && 'has_reservation_history' in current && current.has_reservation_history === true;
  const canCancel = !!current && 'items' in current &&
    canChangeResource(view.access, scope.organisationId, current, detail?.readOnly === false && lookup.fresh, now);
  const canEdit = canCancel && !hasHistory;
  const blocked = mutationPending(state);
  const canCreate = view.access.canWriteDonations;

  function guardChange() {
    return !!current && 'items' in current && view.ticket()() && !mutationPending(supplyDemand.mutations.state(workflow)) &&
      canChangeResource(view.access, scope.organisationId, current, detail?.readOnly === false && lookup.fresh);
  }

  function confirmCancel() {
    if (!id || !guardChange()) return;
    const stillHere = view.ticket();
    Alert.alert(`Cancel this ${noun}?`, 'Cancellation keeps the record in history.', [
      { text: `Keep ${noun}`, style: 'cancel' },
      { text: `Cancel ${noun}`, style: 'destructive', onPress: () => {
        if (!stillHere() || !guardChange()) return;
        void supplyDemand.mutations.submit(supplyDemand.donations.cancel(scope, id));
      } },
    ]);
  }

  function saveEdit(send: () => void, changesTime: boolean) {
    if (hasHistory || !guardChange()) return;
    const stillHere = view.ticket();
    const commit = () => { if (stillHere() && guardChange()) send(); };
    if (!changesTime) { commit(); return; }
    Alert.alert('Save the updated times?', 'Confirm the new dates and times shown on the form.', [
      { text: 'Keep editing', style: 'cancel' },
      { text: 'Save changes', onPress: commit },
    ]);
  }

  const create = mode === 'new';
  const editing = mode === 'edit';
  const open = !!current && current.lifecycle === 'OPEN';
  // Keep the draft mounted during a transient read failure. Always disable writes with a stale snapshot.
  const lastCanWrite = view.lastAccess.canWriteDonations;
  const showForm = create ? lastCanWrite : editing && lastCanWrite && !!current && open && !hasHistory &&
    'items' in current && !current.legacy_listing;
  const disabled = blocked || (create ? !canCreate : !canEdit);
  const donationDetail = mode === 'detail';
  return <Screen underHeader refresh={donationDetail ? refresh : undefined}
    refreshing={lookup.checked && !lookup.fresh && !lookup.error || detail.status === 'refreshing'}>
    <PageHeading title={create ? 'Post food' : editing ? 'Edit donation' : 'Donation details'} />
    {lookup.error ? <Message tone="error">{lookup.error}</Message> : null}
    <RecordRecovery view={view} completed={(receiptId) => {
      if (mode === 'detail' && id === receiptId) void refresh();
      else if (editing) router.dismissTo(`${base}/${receiptId}`);
      else router.replace(`${base}/${receiptId}`);
    }} />
    {!create && (!detail || detail.status === 'loading') && !lookup.error && <Busy label={`Loading ${noun}.`} />}
    {!create && detail?.error ? <Message tone="error">{detail.error.message}</Message> : null}
    {current && (!lookup.fresh || detail?.readOnly) && <Message>Previously loaded details are read-only until refreshed.</Message>}
    {!editing && current && <RecordCard record={current} now={now} />}
    {mode === 'detail' && canEdit && current && current.listing_kind === 'SYNTHETIC' &&
      <Button label={`Edit ${noun}`} disabled={blocked} onPress={() => router.push(`${base}/${id}/edit`)} />}
    {mode === 'detail' && canCancel && <Button label={`Cancel ${noun}`} disabled={blocked} secondary onPress={confirmCancel} />}
    {mode === 'detail' && !canEdit && id && current && 'items' in current && current.photo_base64 &&
      lookup.fresh && !detail.readOnly && view.access.canWriteDonations &&
      <Button label="Remove photo" secondary disabled={blocked} onPress={() => {
        const here = view.ticket();
        Alert.alert('Remove this photo?', 'The photo will be removed from the donation.', [
          { text: 'Keep photo', style: 'cancel' },
          { text: 'Remove photo', style: 'destructive', onPress: () => {
            if (here() && !mutationPending(supplyDemand.mutations.state(workflow))) {
              void supplyDemand.mutations.submit(supplyDemand.donations.editFood(scope, id, { photo_base64: null }));
            }
          } },
        ]);
      }} />}
    {mode === 'detail' && id && current && 'listing_kind' in current && current.listing_kind === 'SYNTHETIC' && <>
      {hasHistory && <Copy>Donation details are locked after the first reservation.</Copy>}
      <DonationPickups view={view} donationId={id} now={now.getTime()}
        category={open && Date.parse(current.collection_deadline) > now.getTime() ? 'active' : 'history'} />
    </>}
    {create && !canCreate && <Message>Posting is unavailable for this account.</Message>}
    {editing && current && !showForm && <Message>This record is read-only here.</Message>}
    {showForm && <PostFoodForm view={view} current={current && 'items' in current ? current : undefined} disabled={disabled}
      post={(input, photo) => {
        if (view.ticket()() && canCreate) void supplyDemand.mutations.submit(supplyDemand.donations.postFood(scope, input, photo));
      }} edit={(patch) => {
        if (id) saveEdit(() => {
          void supplyDemand.mutations.submit(supplyDemand.donations.editFood(scope, id, patch));
        }, 'collection_deadline' in patch);
      }} />}
    {(lookup.error || detail?.error || detail?.readOnly || blocked) &&
      <Button label="Refresh" secondary onPress={() => void refresh()} />}
  </Screen>;
}

function RecordRecovery({ view, completed, history = false }: {
  view: ScopedView; completed: (id: string) => void; history?: boolean;
}) {
  const router = useRouter();
  const { scope, supplyDemand } = view;
  const client = supplyDemand.donations;
  return <WorkflowMutation view={view} workflow={workflow} canRetry={view.access.canWriteDonations} completed={completed}
    openHistory={history ? undefined : () => router.push('/donations/history')}
    readSuccess={async (result) => {
      const response = result as { receipt?: { id: string }; id?: string };
      const id = routeRecordId(response.receipt?.id ?? response.id);
      if (!id) throw new Error('Invalid operation receipt.');
      const latest = await client.detail(scope, id);
      return latest.id;
    }}
    readReview={async (pending) => {
      const target = recoveryTarget(pending);
      if (target) {
        const record = await client.detail(scope, target);
        return {
          lines: [`${title(record)} · ${readable(record.lifecycle)} · Updated ${displayLocalTime(record.updated_at)}`,
            ...reviewPatch(pending, record).map(({ field, matches }) =>
              `${(field === 'photo_base64' ? 'Photo' : readable(field))} · ${matches ? 'matches the intended change' : 'differs from the intended change'}`)],
        };
      }
      const page = await client.list(scope);
      return {
        lines: page.items.length ? page.items.map((row) => `${title(row)} · ${readable(row.lifecycle)} · Created ${displayLocalTime(row.created_at)}`)
          : ['No records are currently visible.'],
        more: page.items.length < page.total,
      };
    }} />;
}

function useRecordClock(record: DonationDetail | null | undefined) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    if (!record) return;
    const deadline = Date.parse(record.collection_deadline);
    let timeout: ReturnType<typeof setTimeout>;
    function schedule() {
      const current = new Date();
      setNow(current);
      const remaining = deadline - current.getTime();
      if (remaining >= 0) timeout = setTimeout(schedule, Math.min(remaining + 1, 2_147_483_647));
    }
    timeout = setTimeout(schedule, 0);
    return () => clearTimeout(timeout);
  }, [record]);
  return now;
}
