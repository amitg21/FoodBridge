import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useState } from 'react';

import type { DiscoveryListing } from '../services/donations-api';
import { geographyFromRoute, groupMarkers } from '../services/geography-contracts';
import type { Geography } from '../services/geography-contracts';
import { servingQuantity } from '../services/pickup-policy';
import { categories, maxServings } from '../services/supply-demand-contracts';
import type { Category } from '../services/supply-demand-contracts';
import { displayLocalTime, routeRecordId } from '../services/workflow-screen-policy';
import { Busy, Button, Choice, Copy, Field, Message, Screen } from './form';
import { DiscoveryFilters, useDiscoveryFilters } from './geography-fields';
import { GeographyMap } from './geography-map';
import { PickupRecovery } from './pickups';
import { DemoHeading, Dropdown, ListingRow, ShowcaseList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { choices, readable } from './workflow-fields';
import { mutationPending, useMutationState } from './workflow-mutation';

export function BrowseFood({ detail = false }: { detail?: boolean }) {
  const view = useWorkflowAccess();
  const router = useRouter();
  const params = useLocalSearchParams();
  const id = routeRecordId(params.id);
  const filterContext = geographyFromRoute(params);
  const membership = view.supplyDemand.scope.membership().value;
  if (!view.scope || membership?.organisation.type !== 'RECIPIENT' ||
      membership.organisation.verification_status !== 'VERIFIED' || (detail && (!id || !filterContext))) {
    return <Screen aboveTabs={!detail}>
      <DemoHeading title="Browse food" />
      {!view.lookup.checked ? <Busy label="Loading access" /> :
        <Message>{view.lookup.error || (detail ? 'This listing is unavailable.' : 'Your organisation needs verification to browse food.')}</Message>}
      {detail ? <Button label="Back to browse" secondary onPress={() => router.dismissTo('/browse')} /> :
        <Button label="Manage organisation" secondary onPress={() => router.replace({ pathname: '/home', params: { manage: '1' } })} />}
      {view.lookup.error ? <Button label="Try again" onPress={() => void view.refresh()} /> : null}
    </Screen>;
  }
  const scoped = { ...view, scope: view.scope };
  const category = categories.find((item) => item === params.category);
  const minimum = typeof params.min_available_servings === 'string' ? Number(params.min_available_servings) : undefined;
  return detail && id && filterContext ? <BrowseDetail key={`${scoped.scope.epoch}/${id}`} view={scoped} id={id}
    geography={filterContext} category={category} minimum={minimum} />
    : <BrowseList key={scoped.scope.epoch} view={scoped} />;
}

function BrowseList({ view }: { view: ScopedView }) {
  const [category, setCategory] = useState<Category | 'ALL'>('ALL');
  const [minimum, setMinimum] = useState('1');
  const [mode, setMode] = useState<'list' | 'map'>('map');
  const [selectedArea, setSelectedArea] = useState('');
  const { scope, supplyDemand, lookup, refresh } = view;
  const settings = useDiscoveryFilters(supplyDemand.scope.membership().value?.location_review?.primary);
  const geo = settings.filters;
  const minimumServings = /^[0-9]{1,10}$/.test(minimum) && Number(minimum) >= 1 && Number(minimum) <= maxServings ? Number(minimum) : null;
  const query = useMemo(() => geo && minimumServings !== null ? { ...geo, min_available_servings: minimumServings,
    ...(category === 'ALL' ? {} : { category }) } : null, [geo, minimumServings, category]);
  const router = useRouter();
  const read = useCallback((limit: number, offset: number) => query ? supplyDemand.donations.discover(scope, { ...query, limit, offset }) :
    Promise.resolve({ items: [], limit, offset, total: 0 }), [scope, supplyDemand, query]);
  const { snapshot, more } = useWorkflowPages(view, JSON.stringify(query), read);
  const now = useBrowseClock();
  const items = (snapshot?.items ?? []).filter((item) => Date.parse(item.collection_deadline) > now);
  const groups = groupMarkers(items);
  const picked = groups.find((group) => group.id === selectedArea);
  function open(item: DiscoveryListing) {
    if (query) router.push({ pathname: '/browse/[id]', params: { id: item.id, ...query } });
  }
  return <ShowcaseList items={items} refreshing={snapshot?.status === 'refreshing'}
    refresh={() => void refresh()} header={<>
      <DemoHeading title="Browse food" />
      <DiscoveryFilters settings={settings} disabled={!lookup.fresh} />
      <Dropdown label="Meal type" value={category} options={[{ value: 'ALL', label: 'All meal types' }, ...choices(categories)]}
        onChange={setCategory} disabled={!lookup.fresh} />
      <Field label="Minimum available servings" value={minimum} onChangeText={setMinimum} keyboardType="number-pad"
        maxLength={10} editable={lookup.fresh} error={minimumServings === null ? 'Enter a positive whole number of servings.' : undefined} />
      <Choice label="Browse view" value={mode} options={[{ value: 'list', label: 'List' }, { value: 'map', label: 'Map' }]} onChange={setMode} />
      {mode === 'map' && settings.centre && query && <>
        <GeographyMap key={`${query.city_id}/${query.origin}/${query.origin_area_id ?? ''}`} centre={settings.centre}
          pins={groups.map((group) => ({ ...group, label: `${group.label} · ${group.items.length} listings` }))}
          selected={selectedArea} onSelect={setSelectedArea} />
        {picked && <Copy>{picked.label} · {picked.items.map((item) => item.food_name).join(', ')}</Copy>}
      </>}
      {lookup.error || snapshot?.error ? <Message tone="error">{lookup.error || snapshot?.error?.message}</Message> : null}
      {query && !snapshot && !lookup.error ? <Busy label="Loading food" /> : null}
      {query && items.length === 0 && snapshot?.status && ['empty', 'ready'].includes(snapshot.status) &&
        <Copy>No available food. Pull down to refresh.</Copy>}
      {items.length > 0 && (!lookup.fresh || snapshot?.readOnly) && <Copy>Showing the last loaded listings.</Copy>}
    </>} row={(item) => <ListingRow title={item.food_name} onPress={() => open(item)}>
      {item.donor_display_name} · {item.available_servings} servings
      {'\n'}{item.geography.area_label} · {item.geography.distance_band}
      {'\n'}{displayLocalTime(item.collection_deadline)}
    </ListingRow>}
    footer={snapshot?.nextOffset != null && <Button label="Load more" secondary
      disabled={!lookup.fresh} busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function BrowseDetail({ view, id, geography, category, minimum }: {
  view: ScopedView; id: string; geography: Geography; category?: Category; minimum?: number;
}) {
  const router = useRouter();
  const { scope, supplyDemand, lookup, refresh } = view;
  const context = JSON.stringify({ ...geography, category, min_available_servings: minimum });
  const read = useCallback(() => supplyDemand.donations.discoverOne(scope, id, JSON.parse(context)), [scope, supplyDemand, id, context]);
  const detail = useWorkflowDetail<DiscoveryListing>(view, `${id}/${context}`, read);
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
      <Copy>{item.geography.area_label} · {item.geography.distance_band}</Copy>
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
