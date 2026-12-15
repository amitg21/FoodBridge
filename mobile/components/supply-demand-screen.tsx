import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Alert } from 'react-native';

import { donationStatus, foodItemNames } from '../services/donation-display';
import { canChangeResource } from '../services/supply-demand-access';
import { lifecycles, urgencies } from '../services/supply-demand-contracts';
import type { DonationFilters, DonationSummary, FoodRequestDetail, Lifecycle, Urgency } from '../services/supply-demand-contracts';
import { compareTimestamps } from '../services/supply-demand-time';
import { displayLocalTime, recoveryTarget, reviewPatch, routeRecordId } from '../services/workflow-screen-policy';
import type { WorkflowRecord } from '../services/workflow-screen-policy';
import { FoodListingDetails } from './food-listing-details';
import { PostFoodForm } from './post-food-form';
import { DonationPickups } from './pickups';
import { FoodRequestForm } from './food-request-form';
import { Busy, Button, Copy, Message, Screen } from './form';
import { DemoHeading, Dropdown, FilterChips, ListingRow, ShowcaseList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { choices, readable } from './workflow-fields';
import { mutationPending, useMutationState, WorkflowMutation } from './workflow-mutation';

type Workflow = 'donations' | 'requests';
type Mode = 'dashboard' | 'history' | 'new' | 'detail' | 'edit';
type Row = DonationSummary | FoodRequestDetail;
type DonationStatusFilter = NonNullable<DonationFilters['status']> | 'ALL';

const activeFilters = [
  { value: 'ALL', label: 'All' }, { value: 'RESERVED', label: 'Reserved' }, { value: 'AVAILABLE', label: 'Available' },
] as const;
const historyFilters = [
  { value: 'ALL', label: 'All' }, { value: 'COMPLETED', label: 'Completed' },
  { value: 'CANCELLED', label: 'Cancelled' }, { value: 'EXPIRED', label: 'Expired' },
] as const;

function title(row: Row) {
  if ('items' in row) return foodItemNames(row.items);
  return 'food_name' in row ? row.food_name : `${row.requested_servings} servings requested`;
}

function until(row: Row) {
  return 'collection_deadline' in row ? row.collection_deadline : row.availability_end;
}

function RequestTiming({ record, now }: { record: FoodRequestDetail; now: Date }) {
  const elapsed = compareTimestamps(record.availability_end, now.toISOString()) <= 0;
  if (record.availability_elapsed || elapsed) return <Copy>Availability window elapsed</Copy>;
  return record.availability_not_started && compareTimestamps(record.availability_start, now.toISOString()) > 0
    ? <Copy>Availability has yet to start</Copy> : null;
}

function RecordCard({ record, now }: { record: WorkflowRecord; now: Date }) {
  if ('donor_org_id' in record) {
    const deadlineElapsed = record.deadline_elapsed || compareTimestamps(record.collection_deadline, now.toISOString()) <= 0;
    const items = record.listing_kind === 'SYNTHETIC' ? record.items : [{ name: record.food_name, category: record.category }];
    return <FoodListingDetails items={items} deadline={record.collection_deadline} photo={'items' in record ? record.photo_base64 : undefined}
      status={donationStatus({ ...record, deadline_elapsed: deadlineElapsed })}>
      {record.listing_kind === 'DECLARED' && <Copy>Previously declared donation</Copy>}
    </FoodListingDetails>;
  }

  return <>
    <Copy>{readable(record.lifecycle)}</Copy>
    <RequestTiming record={record} now={now} />
    <Copy>{readable(record.urgency)} urgency</Copy>
    <Copy>Capacity {record.capacity_servings} · Reserved {record.reserved_servings} · Completed {record.completed_servings}</Copy>
    <Copy>Remaining capacity {record.remaining_capacity_servings}</Copy>
    <Copy>Available from {displayLocalTime(record.availability_start)}</Copy>
    <Copy>Available until {displayLocalTime(record.availability_end)}</Copy>
    <Copy>Accepted categories {record.accepted_categories.map(readable).join(', ')}</Copy>
    <Copy>Supported storage {record.supported_storage.map(readable).join(', ')}</Copy>
    <Copy>Excluded allergens {record.excluded_allergens.length ? record.excluded_allergens.map(readable).join(', ') : 'None declared'}</Copy>
    <Copy>Maximum distance {record.max_distance_km} km</Copy>
    <Copy>The capacity balance is arithmetic. Its value does not establish matching eligibility.</Copy>
    <Copy>Updated {displayLocalTime(record.updated_at)}</Copy>
  </>;
}

export function SupplyDemandScreen({ workflow, mode }: { workflow: Workflow; mode: Mode }) {
  const view = useWorkflowAccess();
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string }>();
  const id = routeRecordId(params.id);
  const allowed = workflow === 'donations' ? view.access.canReadDonations : view.access.canReadRequests;
  if (!view.scope || !allowed || ((mode === 'detail' || mode === 'edit') && !id)) return <Screen
    underHeader={workflow === 'donations' && mode !== 'dashboard' && mode !== 'history'}
    aboveTabs={workflow === 'donations' && (mode === 'dashboard' || mode === 'history')}>
    <DemoHeading title={workflow === 'donations' ? 'My donations' : 'Food requests'} />
    {!view.lookup.checked ? <Busy label="Checking your organisation." /> :
      <Message tone="error">{view.lookup.error || 'This page is unavailable. Check your organisation on Home.'}</Message>}
    <Button label="Manage organisation" secondary onPress={() => router.push('/manage-organisation')} />
    {!view.lookup.fresh && <Button label="Refresh organisation" onPress={() => void view.refresh()} />}
  </Screen>;
  const scoped = { ...view, scope: view.scope };
  const key = `${view.scope.epoch}/${workflow}/${mode}/${id ?? ''}`;
  if (mode === 'dashboard' || mode === 'history') {
    return <RecordList key={key} view={scoped} workflow={workflow} history={mode === 'history'} />;
  }
  return <RecordScreen key={key} view={scoped} workflow={workflow} id={mode === 'new' ? null : id} mode={mode} />;
}

function canWrite(view: ScopedView, workflow: Workflow) {
  return workflow === 'donations' ? view.access.canWriteDonations : view.access.canWriteRequests;
}

function RecordList({ view, workflow, history }: { view: ScopedView; workflow: Workflow; history: boolean }) {
  const router = useRouter();
  const [lifecycle, setLifecycle] = useState<Lifecycle | 'ALL'>(history ? 'ALL' : 'OPEN');
  const [status, setStatus] = useState<DonationStatusFilter>('ALL');
  const [urgency, setUrgency] = useState<Urgency | 'ALL'>('ALL');
  const { scope, supplyDemand, lookup, refresh } = view;
  const state = useMutationState(view, workflow);
  const noun = workflow === 'donations' ? 'donations' : 'food requests';
  const base = `/${workflow}` as const;
  const read = useCallback((limit: number, offset: number) => {
    const page = { limit, offset, lifecycle: lifecycle === 'ALL' ? undefined : lifecycle };
    return workflow === 'donations'
      ? supplyDemand.donations.list(scope, { ...page, view: history ? 'history' : 'active',
        lifecycle: undefined, status: status === 'ALL' ? undefined : status })
      : supplyDemand.requests.list(scope, { ...page, urgency: urgency === 'ALL' ? undefined : urgency });
  }, [scope, supplyDemand, workflow, lifecycle, status, urgency, history]);
  const { snapshot, more } = useWorkflowPages<Row>(view, `${history}/${lifecycle}/${status}/${urgency}`, read);
  const fresh = lookup.fresh && snapshot?.readOnly === false;
  const items = snapshot?.items ?? [];
  const now = new Date();
  useEffect(() => {
    if (workflow !== 'donations' || history || !fresh) return;
    const now = Date.now();
    const next = Math.min(...(snapshot?.items ?? []).flatMap((item) =>
      'collection_deadline' in item && Date.parse(item.collection_deadline) > now ? [Date.parse(item.collection_deadline)] : []));
    if (!Number.isFinite(next)) return;
    const timer = setTimeout(() => void refresh(), Math.min(next - now + 1, 2_147_483_647));
    return () => clearTimeout(timer);
  }, [fresh, history, refresh, snapshot?.items, workflow]);

  return <ShowcaseList items={items} aboveTabs={workflow === 'donations'}
    refresh={() => void refresh()} refreshing={snapshot?.status === 'refreshing'}
    header={<>
        <DemoHeading title={workflow === 'donations' ? history ? 'Donation history' : 'Donations'
          : history ? 'Request history' : 'Food requests'} />
        {lookup.error ? <Message tone="error">{lookup.error}</Message> : null}
        <RecordRecovery view={view} workflow={workflow} history={history} completed={(id) => router.push(`${base}/${id}`)} />
        {canWrite(view, workflow) && !history && <Button label={workflow === 'donations' ? 'Post food' : 'New request'}
          disabled={!fresh || mutationPending(state)} onPress={() => router.push(`${base}/new`)} />}
        {workflow === 'donations' && !history && view.access.canDiscoverRecipients &&
          <Button label="Discover recipients" icon="place" secondary onPress={() => router.push('/recipient-discovery')} />}
        {!canWrite(view, workflow) && <Copy>{workflow === 'donations' ? 'The donor profile owner can post and manage donations.' :
          'A verified organisation owner can publish and manage food requests.'}</Copy>}
        {history && workflow === 'requests' && <Dropdown label="Status" value={lifecycle} onChange={setLifecycle} options={[
          { value: 'ALL', label: 'All lifecycles' }, ...choices(lifecycles),
        ]} disabled={!lookup.fresh} />}
        {workflow === 'donations'
          ? <FilterChips label="Donation status" value={status} onChange={setStatus} disabled={!lookup.fresh}
            options={history ? historyFilters : activeFilters} />
          : <Dropdown label="Urgency" value={urgency} onChange={setUrgency} disabled={!lookup.fresh}
            options={[{ value: 'ALL', label: 'All urgency levels' }, ...choices(urgencies)]} />}
        {(!snapshot || snapshot.status === 'loading') && !lookup.error && <Busy label={`Loading ${noun}.`} />}
        {items.length > 0 && !fresh && <Message>Previously loaded records are read-only until refreshed.</Message>}
        {snapshot?.error ? <Message tone="error">{snapshot.error.message}</Message> : null}
        {(lookup.error || snapshot?.error) && <Button label="Try again" secondary onPress={() => void refresh()} />}
        {snapshot?.status === 'empty' && <Copy>No {noun} match these filters.</Copy>}
      </>}
      row={(item) => <ListingRow title={title(item)} onPress={() => router.push(`${base}/${item.id}`)}
        badge={'donor_org_id' in item ? donationStatus(item) :
          item.lifecycle === 'OPEN' && compareTimestamps(until(item), now.toISOString()) <= 0 ? 'Pickup window ended' : readable(item.lifecycle)}
        action={'status' in item && item.status === 'RESERVED' && <Button label="Show handover code" icon="key"
          secondary onPress={() => router.push(`${base}/${item.id}`)} />}>
        Pickup by {displayLocalTime(until(item))}
      </ListingRow>}
      footer={snapshot?.nextOffset != null && <Button label="Load more" secondary disabled={!fresh}
        busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function RecordScreen({ view, workflow, id, mode }: { view: ScopedView; workflow: Workflow; id: string | null; mode: 'new' | 'detail' | 'edit' }) {
  const router = useRouter();
  const { scope, supplyDemand, lookup, refresh } = view;
  const base = `/${workflow}` as const;
  const noun = workflow === 'donations' ? 'donation' : 'request';
  const state = useMutationState(view, workflow);
  const record = useCallback(() => id
    ? (workflow === 'donations' ? supplyDemand.donations.detail(scope, id) : supplyDemand.requests.detail(scope, id))
    : Promise.resolve(null), [id, scope, supplyDemand, workflow]);
  const detail = useWorkflowDetail<WorkflowRecord | null>(view, id ?? 'create', record);
  const current = detail?.data;
  const now = useRecordClock(current);
  const hasHistory = !!current && 'has_reservation_history' in current && current.has_reservation_history === true;
  const canCancel = !!current && canChangeResource(view.access, scope.organisationId, current, detail?.readOnly === false && lookup.fresh, now);
  const canEdit = canCancel && !hasHistory;
  const blocked = mutationPending(state);
  const canCreate = canWrite(view, workflow);

  function guardChange() {
    return !!current && view.ticket()() && !mutationPending(supplyDemand.mutations.state(workflow)) &&
      canChangeResource(view.access, scope.organisationId, current, detail?.readOnly === false && lookup.fresh);
  }

  function confirmCancel() {
    if (!id || !guardChange()) return;
    const stillHere = view.ticket();
    Alert.alert(`Cancel this ${noun}?`, 'Cancellation keeps the record in history.', [
      { text: `Keep ${noun}`, style: 'cancel' },
      { text: `Cancel ${noun}`, style: 'destructive', onPress: () => {
        if (!stillHere() || !guardChange()) return;
        if (workflow === 'donations') void supplyDemand.mutations.submit(supplyDemand.donations.cancel(scope, id));
        else void supplyDemand.mutations.submit(supplyDemand.requests.cancel(scope, id));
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
  const lastCanWrite = workflow === 'donations' ? view.lastAccess.canWriteDonations : view.lastAccess.canWriteRequests;
  const showForm = create ? lastCanWrite : editing && lastCanWrite && !!current && open && !hasHistory &&
    (workflow !== 'donations' || ('items' in current && !current.legacy_listing));
  const disabled = blocked || (create ? !canCreate : !canEdit);
  const donationDetail = mode === 'detail' && workflow === 'donations';
  return <Screen underHeader={workflow === 'donations'} refresh={donationDetail ? refresh : undefined}
    refreshing={lookup.checked && !lookup.fresh && !lookup.error || detail.status === 'refreshing'}>
    <DemoHeading title={create ? workflow === 'donations' ? 'Post food' : 'New request'
      : editing ? `Edit ${noun}` : `${readable(noun)} details`}
      subtitle={create && workflow === 'donations' ? 'List the food available for collection.' : undefined} />
    {lookup.error ? <Message tone="error">{lookup.error}</Message> : null}
    <RecordRecovery view={view} workflow={workflow} completed={(receiptId) => {
      if (mode === 'detail' && id === receiptId) void refresh();
      else if (editing && workflow === 'donations') router.dismissTo(`${base}/${receiptId}`);
      else router.replace(`${base}/${receiptId}`);
    }} />
    {!create && (!detail || detail.status === 'loading') && !lookup.error && <Busy label={`Loading ${noun}.`} />}
    {!create && detail?.error ? <Message tone="error">{detail.error.message}</Message> : null}
    {current && (!lookup.fresh || detail?.readOnly) && <Message>Previously loaded details are read-only until refreshed.</Message>}
    {!editing && current && <RecordCard record={current} now={now} />}
    {mode === 'detail' && canEdit && current && (!('listing_kind' in current) || current.listing_kind === 'SYNTHETIC') &&
      <Button label={`Edit ${noun}`} disabled={blocked} onPress={() => router.push(`${base}/${id}/edit`)} />}
    {mode === 'detail' && canCancel && <Button label={`Cancel ${noun}`} disabled={blocked} secondary onPress={confirmCancel} />}
    {mode === 'detail' && id && current && 'listing_kind' in current && current.listing_kind === 'SYNTHETIC' && <>
      {hasHistory && <Copy>Donation details are locked after the first reservation.</Copy>}
      <DonationPickups view={view} donationId={id} now={now.getTime()}
        category={open && Date.parse(current.collection_deadline) > now.getTime() ? 'active' : 'history'} />
    </>}
    {create && !canCreate && <Message>{workflow === 'donations' ? 'Posting is unavailable for this account.' :
      'Publishing requires a verified organisation owner.'}</Message>}
    {editing && current && !showForm && <Message>This record is read-only here.</Message>}
    {showForm && (workflow === 'donations'
      ? <PostFoodForm view={view} current={current && 'items' in current ? current : undefined} disabled={disabled}
          post={(input, photo) => {
            if (view.ticket()() && canCreate) void supplyDemand.mutations.submit(supplyDemand.donations.postFood(scope, input, photo));
          }} edit={(patch) => {
            if (id) saveEdit(() => {
              void supplyDemand.mutations.submit(supplyDemand.donations.editFood(scope, id, patch));
            }, 'collection_deadline' in patch);
          }} />
      : <FoodRequestForm view={view} current={current && 'recipient_org_id' in current ? current : undefined} disabled={disabled}
          create={(input) => {
            if (view.ticket()() && canCreate) void supplyDemand.mutations.submit(supplyDemand.requests.create(scope, input));
          }} edit={(patch) => {
            if (id) saveEdit(() => {
              void supplyDemand.mutations.submit(supplyDemand.requests.patch(scope, id, patch));
            }, 'availability_start' in patch || 'availability_end' in patch);
          }} />)}
    {(lookup.error || detail?.error || detail?.readOnly || blocked) &&
      <Button label="Refresh" secondary onPress={() => void refresh()} />}
    {workflow === 'requests' && <Button label={editing ? 'Back to details' : 'Back to dashboard'} secondary
      onPress={() => router.dismissTo(editing && id ? `${base}/${id}` : base)} />}
  </Screen>;
}

function RecordRecovery({ view, workflow, completed, history = false }: {
  view: ScopedView; workflow: Workflow; completed: (id: string) => void; history?: boolean;
}) {
  const router = useRouter();
  const { scope, supplyDemand } = view;
  const client = workflow === 'donations' ? supplyDemand.donations : supplyDemand.requests;
  return <WorkflowMutation view={view} workflow={workflow} canRetry={canWrite(view, workflow)} completed={completed}
    openHistory={history ? undefined : () => router.push(`/${workflow}/history`)}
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
              `${readable(field.replace('safety.', ''))} · ${matches ? 'matches the intended change' : 'differs from the intended change'}`)],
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

function useRecordClock(record: Row | null | undefined) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    if (!record) return;
    const deadline = Date.parse(until(record));
    let timeout: ReturnType<typeof setTimeout>;
    function schedule() {
      const current = new Date();
      setNow(current);
      const remaining = deadline - current.getTime();
      if (remaining >= 0) timeout = setTimeout(schedule, Math.min(remaining + 1, 60_000));
    }
    timeout = setTimeout(schedule, 0);
    return () => clearTimeout(timeout);
  }, [record]);
  return now;
}
