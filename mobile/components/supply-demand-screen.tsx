import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Alert, FlatList, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors, spacing } from '../constants/theme';
import { canChangeResource } from '../services/supply-demand-access';
import { categories, lifecycles, urgencies } from '../services/supply-demand-contracts';
import type { Category, DonationDetail, DonationSummary, FoodRequestDetail, Lifecycle, Urgency } from '../services/supply-demand-contracts';
import { compareTimestamps } from '../services/supply-demand-time';
import { displayLocalTime, recoveryTarget, reviewPatch, routeRecordId } from '../services/workflow-screen-policy';
import type { WorkflowRecord } from '../services/workflow-screen-policy';
import { DonationForm } from './donation-form';
import { FoodRequestForm } from './food-request-form';
import { Busy, Button, Card, Choice, Copy, Heading, Message, Screen } from './form';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { choices, readable } from './workflow-fields';
import { mutationPending, useMutationState, WorkflowMutation } from './workflow-mutation';

type Workflow = 'donations' | 'requests';
type Mode = 'dashboard' | 'history' | 'new' | 'detail' | 'edit';
type Row = DonationSummary | FoodRequestDetail;

function title(row: Row) {
  return 'food_name' in row ? row.food_name : `${row.requested_servings} servings requested`;
}

function until(row: Row) {
  return 'collection_deadline' in row ? row.collection_deadline : row.availability_end;
}

function Timing({ record, now }: { record: Row; now: Date }) {
  const elapsed = compareTimestamps(until(record), now.toISOString()) <= 0;
  if ('deadline_elapsed' in record) {
    return record.deadline_elapsed || elapsed ? <Copy>Pickup window ended</Copy> : null;
  }
  if (record.availability_elapsed || elapsed) return <Copy>Availability window elapsed</Copy>;
  return record.availability_not_started && compareTimestamps(record.availability_start, now.toISOString()) > 0
    ? <Copy>Availability has yet to start</Copy> : null;
}

function RecordCard({ record, now, detail = false }: { record: Row | DonationDetail; now: Date; detail?: boolean }) {
  return <Card>
    <Heading>{title(record)}</Heading>
    <Message>{readable(record.lifecycle)}</Message>
    <Timing record={record} now={now} />
    {'food_name' in record ? <>
      <Copy>{readable(record.category)} · {readable(record.safety.storage_requirement)}</Copy>
      <Copy>Total {record.total_servings} · Reserved {record.reserved_servings} · Completed {record.completed_servings}</Copy>
      <Copy>Available servings {record.available_servings}</Copy>
      <Copy>Available for pickup until {displayLocalTime(record.collection_deadline)}</Copy>
      <Copy>{record.preparation_at === null ? 'Preparation time unknown' : `Prepared ${displayLocalTime(record.preparation_at)}`}</Copy>
      {detail && <>
        <Heading>Donor declaration</Heading>
        {'handling_declaration' in record.safety && record.safety.handling_declaration
          ? <Copy>{record.safety.handling_declaration}</Copy> : null}
        <Copy>{record.safety.allergens_known ? record.safety.allergen_codes.length
          ? record.safety.allergen_codes.map(readable).join(', ') : 'No listed allergens declared'
          : 'Allergens unknown. Ineligible for future matching.'}</Copy>
        <Copy>Declaration confirmed {displayLocalTime(record.safety.donor_attested_at)}</Copy>
        <Copy>Donor declarations do not certify food safety or guarantee allergen absence. The serving balance is arithmetic.</Copy>
      </>}
    </> : <>
      <Copy>{readable(record.urgency)} urgency</Copy>
      <Copy>Capacity {record.capacity_servings} · Reserved {record.reserved_servings} · Completed {record.completed_servings}</Copy>
      <Copy>Remaining capacity {record.remaining_capacity_servings}</Copy>
      <Copy>Available from {displayLocalTime(record.availability_start)}</Copy>
      <Copy>Available until {displayLocalTime(record.availability_end)}</Copy>
      {detail && <>
        <Copy>Accepted categories {record.accepted_categories.map(readable).join(', ')}</Copy>
        <Copy>Supported storage {record.supported_storage.map(readable).join(', ')}</Copy>
        <Copy>Excluded allergens {record.excluded_allergens.length ? record.excluded_allergens.map(readable).join(', ') : 'None declared'}</Copy>
        <Copy>Maximum distance {record.max_distance_km} km</Copy>
        <Copy>The capacity balance is arithmetic. Its value does not establish matching eligibility.</Copy>
      </>}
    </>}
    {detail && <Copy>Updated {displayLocalTime(record.updated_at)}</Copy>}
  </Card>;
}

export function SupplyDemandScreen({ workflow, mode }: { workflow: Workflow; mode: Mode }) {
  const view = useWorkflowAccess();
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string }>();
  const id = routeRecordId(params.id);
  const allowed = workflow === 'donations' ? view.access.canReadDonations : view.access.canReadRequests;
  if (!view.scope || !allowed || ((mode === 'detail' || mode === 'edit') && !id)) return <Screen>
    <Heading>{workflow === 'donations' ? 'Donations' : 'Food requests'}</Heading>
    {!view.lookup.checked ? <Busy label="Checking your organisation." /> :
      <Message tone="error">{view.lookup.error || 'This page is unavailable. Check your organisation on Home.'}</Message>}
    <Button label="Back to home" secondary onPress={() => router.dismissTo('/home')} />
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
  const [category, setCategory] = useState<Category | 'ALL'>('ALL');
  const [urgency, setUrgency] = useState<Urgency | 'ALL'>('ALL');
  const { scope, supplyDemand, lookup, refresh } = view;
  const state = useMutationState(view, workflow);
  const noun = workflow === 'donations' ? 'donations' : 'food requests';
  const base = `/${workflow}` as const;
  const read = useCallback((limit: number, offset: number) => {
    const page = { limit, offset, lifecycle: lifecycle === 'ALL' ? undefined : lifecycle };
    return workflow === 'donations'
      ? supplyDemand.donations.list(scope, { ...page, category: category === 'ALL' ? undefined : category })
      : supplyDemand.requests.list(scope, { ...page, urgency: urgency === 'ALL' ? undefined : urgency });
  }, [scope, supplyDemand, workflow, lifecycle, category, urgency]);
  const { snapshot, more } = useWorkflowPages<Row>(view, `${lifecycle}/${category}/${urgency}`, read);
  const fresh = lookup.fresh && snapshot?.readOnly === false;
  const items = snapshot?.items ?? [];
  const now = new Date();

  return <SafeAreaView style={styles.screen}>
    <FlatList data={items} keyExtractor={(row) => row.id} contentContainerStyle={styles.list}
      onRefresh={() => void refresh()} refreshing={snapshot?.status === 'refreshing'}
      ListHeaderComponent={<View style={styles.section}>
        <Heading>{workflow === 'donations' ? history ? 'Donation history' : 'Donor dashboard'
          : history ? 'Request history' : 'Recipient dashboard'}</Heading>
        <Button label={history ? 'Back to dashboard' : 'Back to home'} secondary
          onPress={() => router.dismissTo(history ? base : '/home')} />
        {!history && <Button label="View history" secondary onPress={() => router.push(`${base}/history`)} />}
        {lookup.error ? <Message tone="error">{lookup.error}</Message> : null}
        <RecordRecovery view={view} workflow={workflow} history={history} completed={(id) => router.push(`${base}/${id}`)} />
        {canWrite(view, workflow) && !history && <Button label={workflow === 'donations' ? 'New donation' : 'New request'}
          disabled={!fresh || mutationPending(state)} onPress={() => router.push(`${base}/new`)} />}
        {!canWrite(view, workflow) && <Copy>A verified organisation owner can publish and manage {noun}.</Copy>}
        {history ? <Choice label="Lifecycle" value={lifecycle} onChange={setLifecycle} options={[
          { value: 'ALL', label: 'All lifecycles' }, ...choices(lifecycles),
        ]} disabled={!lookup.fresh} /> : <Copy>Stored OPEN records. Elapsed windows are indicated separately.</Copy>}
        {workflow === 'donations'
          ? <Choice label="Food category" value={category} onChange={setCategory} disabled={!lookup.fresh}
            options={[{ value: 'ALL', label: 'All categories' }, ...choices(categories)]} />
          : <Choice label="Urgency" value={urgency} onChange={setUrgency} disabled={!lookup.fresh}
            options={[{ value: 'ALL', label: 'All urgency levels' }, ...choices(urgencies)]} />}
        {(!snapshot || snapshot.status === 'loading') && !lookup.error && <Busy label={`Loading ${noun}.`} />}
        {items.length > 0 && !fresh && <Message>Previously loaded records are read-only until refreshed.</Message>}
        {snapshot?.error ? <Message tone="error">{snapshot.error.message}</Message> : null}
        {snapshot?.status === 'empty' && <Copy>No {noun} match these filters.</Copy>}
        {snapshot?.total != null && <Copy>{items.length} of {snapshot.total} records loaded</Copy>}
      </View>}
      renderItem={({ item }) => <View style={styles.section}>
        <RecordCard record={item} now={now} />
        <Button label="View details" accessibilityLabel={`View details for ${title(item)}`} secondary
          onPress={() => router.push(`${base}/${item.id}`)} />
      </View>}
      ListFooterComponent={<View style={styles.section}>
        {(snapshot?.nextOffset != null || snapshot?.status === 'loading-more') &&
          <Button label="Load more" secondary disabled={!fresh} busy={snapshot.status === 'loading-more'} onPress={() => void more()} />}
        <Button label="Refresh records" secondary onPress={() => void refresh()} />
      </View>} />
  </SafeAreaView>;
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
  const canEdit = !!current && canChangeResource(view.access, scope.organisationId, current, detail?.readOnly === false && lookup.fresh, now);
  const blocked = mutationPending(state);
  const canCreate = canWrite(view, workflow);

  function guardEdit() {
    return !!current && view.ticket()() && !mutationPending(supplyDemand.mutations.state(workflow)) &&
      canChangeResource(view.access, scope.organisationId, current, detail?.readOnly === false && lookup.fresh);
  }

  function confirmCancel() {
    if (!id || !guardEdit()) return;
    const stillHere = view.ticket();
    Alert.alert(`Cancel this ${noun}?`, 'Cancellation keeps the record in history.', [
      { text: `Keep ${noun}`, style: 'cancel' },
      { text: `Cancel ${noun}`, style: 'destructive', onPress: () => {
        if (!stillHere() || !guardEdit()) return;
        if (workflow === 'donations') void supplyDemand.mutations.submit(supplyDemand.donations.cancel(scope, id));
        else void supplyDemand.mutations.submit(supplyDemand.requests.cancel(scope, id));
      } },
    ]);
  }

  function saveEdit(send: () => void, changesTime: boolean) {
    if (!guardEdit()) return;
    const stillHere = view.ticket();
    const commit = () => { if (stillHere() && guardEdit()) send(); };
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
  const showForm = create ? lastCanWrite : editing && lastCanWrite && !!current && open &&
    (workflow !== 'donations' || ('safety' in current && current.safety.handling_declaration !== null));
  const disabled = blocked || (create ? !canCreate : !canEdit);
  return <Screen>
    <Heading>{create ? `New ${noun}` : editing ? `Edit ${noun}` : `${readable(noun)} details`}</Heading>
    {lookup.error ? <Message tone="error">{lookup.error}</Message> : null}
    <RecordRecovery view={view} workflow={workflow} completed={(receiptId) => {
      if (mode === 'detail' && id === receiptId) void refresh();
      else router.replace(`${base}/${receiptId}`);
    }} />
    {!create && (!detail || detail.status === 'loading') && !lookup.error && <Busy label={`Loading ${noun}.`} />}
    {!create && detail?.error ? <Message tone="error">{detail.error.message}</Message> : null}
    {current && (!lookup.fresh || detail?.readOnly) && <Message>Previously loaded details are read-only until refreshed.</Message>}
    {!editing && current && <RecordCard record={current} now={now} detail />}
    {mode === 'detail' && canEdit && <>
      <Button label={`Edit ${noun}`} disabled={blocked} onPress={() => router.push(`${base}/${id}/edit`)} />
      <Button label={`Cancel ${noun}`} disabled={blocked} secondary onPress={confirmCancel} />
    </>}
    {create && !canCreate && <Message>Publishing requires a verified organisation owner.</Message>}
    {editing && current && !canEdit && <Message>This record is read-only. Refresh to check its current status and your permissions.</Message>}
    {showForm && (workflow === 'donations'
      ? <DonationForm view={view} current={current && 'food_name' in current ? current : undefined} disabled={disabled}
          create={(input) => {
            if (view.ticket()() && canCreate) void supplyDemand.mutations.submit(supplyDemand.donations.create(scope, input));
          }} edit={(patch) => {
            if (id) saveEdit(() => {
              void supplyDemand.mutations.submit(supplyDemand.donations.patch(scope, id, patch));
            }, 'preparation_at' in patch || 'collection_deadline' in patch);
          }} />
      : <FoodRequestForm view={view} current={current && 'recipient_org_id' in current ? current : undefined} disabled={disabled}
          create={(input) => {
            if (view.ticket()() && canCreate) void supplyDemand.mutations.submit(supplyDemand.requests.create(scope, input));
          }} edit={(patch) => {
            if (id) saveEdit(() => {
              void supplyDemand.mutations.submit(supplyDemand.requests.patch(scope, id, patch));
            }, 'availability_start' in patch || 'availability_end' in patch);
          }} />)}
    <Button label="Refresh access and records" secondary onPress={() => void refresh()} />
    <Button label={editing ? 'Back to details' : 'Back to dashboard'} secondary
      onPress={() => router.dismissTo(editing && id ? `${base}/${id}` : base)} />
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

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  list: { width: '100%', maxWidth: 548, alignSelf: 'center', padding: spacing.large, gap: spacing.medium },
  section: { gap: spacing.medium },
});
