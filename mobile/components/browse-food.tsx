import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';

import type { DiscoveryListing } from '../services/donations-api';
import { servingQuantity } from '../services/pickup-policy';
import { categories } from '../services/supply-demand-contracts';
import type { Category } from '../services/supply-demand-contracts';
import { displayLocalTime, routeRecordId } from '../services/workflow-screen-policy';
import { Busy, Button, Copy, Field, Message, Screen } from './form';
import { PickupRecovery } from './pickups';
import { DemoHeading, Dropdown, ListingRow, ShowcaseList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { choices, readable } from './workflow-fields';
import { mutationPending, useMutationState } from './workflow-mutation';

export function BrowseFood({ detail = false }: { detail?: boolean }) {
  const view = useWorkflowAccess();
  const router = useRouter();
  const { id: raw } = useLocalSearchParams<{ id?: string }>();
  const id = routeRecordId(raw);
  const membership = view.supplyDemand.scope.membership().value;
  if (!view.scope || membership?.organisation.type !== 'RECIPIENT' ||
      membership.organisation.verification_status !== 'VERIFIED' || (detail && !id)) {
    return <Screen aboveTabs={!detail}>
      <DemoHeading title="Browse food" />
      {!view.lookup.checked ? <Busy label="Loading access" /> :
        <Message>{view.lookup.error || (detail ? 'This listing is unavailable.' : 'Your organisation needs verification to browse food.')}</Message>}
      <Button label="Manage organisation" secondary onPress={() => router.replace({ pathname: '/home', params: { manage: '1' } })} />
      {view.lookup.error ? <Button label="Try again" onPress={() => void view.refresh()} /> : null}
    </Screen>;
  }
  const scoped = { ...view, scope: view.scope };
  return detail && id ? <BrowseDetail key={`${scoped.scope.epoch}/${id}`} view={scoped} id={id} />
    : <BrowseList key={scoped.scope.epoch} view={scoped} />;
}

function BrowseList({ view }: { view: ScopedView }) {
  const [category, setCategory] = useState<Category | 'ALL'>('ALL');
  const { scope, supplyDemand, lookup, refresh } = view;
  const router = useRouter();
  const read = useCallback((limit: number, offset: number) => supplyDemand.donations.discover(scope, {
    limit, offset, category: category === 'ALL' ? undefined : category,
  }), [scope, supplyDemand, category]);
  const { snapshot, more } = useWorkflowPages(view, category, read);
  const now = useBrowseClock();
  const items = (snapshot?.items ?? []).filter((item) => Date.parse(item.collection_deadline) > now);
  return <ShowcaseList items={items} refreshing={snapshot?.status === 'refreshing'}
    refresh={() => void refresh()} header={<>
      <DemoHeading title="Browse food" />
      <Dropdown label="Meal type" value={category} options={[{ value: 'ALL', label: 'All meal types' }, ...choices(categories)]}
        onChange={setCategory} disabled={!lookup.fresh} />
      {lookup.error || snapshot?.error ? <Message tone="error">{lookup.error || snapshot?.error?.message}</Message> : null}
      {!snapshot && !lookup.error ? <Busy label="Loading food" /> : null}
      {items.length === 0 && snapshot?.status && ['empty', 'ready'].includes(snapshot.status) &&
        <Copy>No available food. Pull down to refresh.</Copy>}
      {items.length > 0 && (!lookup.fresh || snapshot?.readOnly) && <Copy>Showing the last loaded listings.</Copy>}
    </>} row={(item) => <ListingRow title={item.food_name} onPress={() => router.push(`/browse/${item.id}`)}>
      {item.donor_display_name} · {item.available_servings} servings
      {'\n'}{displayLocalTime(item.collection_deadline)}
    </ListingRow>}
    footer={snapshot?.nextOffset != null && <Button label="Load more" secondary
      disabled={!lookup.fresh} busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function BrowseDetail({ view, id }: { view: ScopedView; id: string }) {
  const router = useRouter();
  const { scope, supplyDemand, lookup, refresh } = view;
  const read = useCallback(() => supplyDemand.donations.discoverOne(scope, id), [scope, supplyDemand, id]);
  const detail = useWorkflowDetail<DiscoveryListing>(view, id, read);
  const [quantity, setQuantity] = useState('1');
  const [savedId, setSavedId] = useState<string>();
  useFocusEffect(useCallback(() => () => setSavedId(undefined), []));
  const mutation = useMutationState(view, 'reservations');
  const now = useBrowseClock();
  const elapsed = !!detail.data && Date.parse(detail.data.collection_deadline) <= now;
  const item = elapsed ? null : detail.data;
  const error = lookup.error || detail.error?.message;
  const servings = item ? servingQuantity(quantity, item.available_servings) : null;
  const canReserve = !!item && !savedId && !item.has_active_reservation && view.access.canWriteRequests &&
    lookup.fresh && !detail.readOnly && !mutationPending(mutation);
  return <Screen>
    <DemoHeading title={item?.food_name ?? 'Food details'} />
    <PickupRecovery view={view} completed={(pickupId) => { setSavedId(pickupId); void refresh(); }} />
    {savedId && <>
      <Message>Reservation recorded.</Message>
      <Button label="View pickup" onPress={() => router.push(`/pickups/${savedId}`)} />
    </>}
    {error && (!savedId || lookup.error) ? <Message tone="error">{error}</Message> : null}
    {elapsed ? <Message>This listing is no longer available.</Message> : null}
    {!item && !error && !elapsed && !savedId && <Busy label="Loading food details" />}
    {item && <>
      <Copy>{item.donor_display_name} · {readable(item.category)}</Copy>
      <Copy>{item.available_servings} servings available</Copy>
      <Copy>Available for pickup until {displayLocalTime(item.collection_deadline)}</Copy>
      {(detail.readOnly || !lookup.fresh) && <Copy>Showing the last loaded details.</Copy>}
      <Copy>Food safety information unavailable.</Copy>
      {item.has_active_reservation && !savedId && <Message>Your organisation already has an active reservation. Open Pickups to view it.</Message>}
      {canReserve && <>
        <Field label="Servings to reserve" keyboardType="number-pad" maxLength={10} value={quantity} onChangeText={setQuantity} />
        <Button label="Reserve food" disabled={servings === null} onPress={() => {
          if (servings !== null && view.ticket()() && Date.parse(item.collection_deadline) > Date.now() &&
              !mutationPending(supplyDemand.mutations.state('reservations'))) {
            void supplyDemand.mutations.submit(supplyDemand.reservations.reserve(scope, id, servings));
          }
        }} />
      </>}
    </>}
    {error ? <Button label="Refresh details" secondary onPress={() => void refresh()} /> : null}
    <Button label="Back to browse" secondary onPress={() => router.dismissTo('/browse')} />
  </Screen>;
}

function useBrowseClock() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
