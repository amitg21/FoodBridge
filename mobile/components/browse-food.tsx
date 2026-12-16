import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useState } from 'react';

import { foodItemNames } from '../services/donation-display';
import type { DiscoveryListing } from '../services/donations-api';
import { geographyFromRoute, groupMarkers, radii } from '../services/geography-contracts';
import type { Geography } from '../services/geography-contracts';
import { categories } from '../services/supply-demand-contracts';
import type { Category } from '../services/supply-demand-contracts';
import { displayLocalTime, routeRecordId } from '../services/workflow-screen-policy';
import { FoodListingDetails } from './food-listing-details';
import { Busy, Button, Card, Copy, Message, Screen, SectionLabel } from './form';
import { DiscoveryFilters, useDiscoveryFilters } from './geography-fields';
import { GeographyMap } from './geography-map';
import { PickupRecovery } from './pickups';
import { PageHeading, FilterChips, ListingRow, ResultsList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { choices } from './workflow-fields';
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
      <PageHeading title="Browse food" />
      {!view.lookup.checked ? <Busy label="Loading access" /> :
        <Message>{view.lookup.error || (detail ? 'This listing is unavailable.' : 'Your organisation needs verification to browse food.')}</Message>}
      {detail ? <Button label="Back to browse" secondary onPress={() => router.dismissTo('/browse')} /> :
        <Button label="Manage organisation" secondary onPress={() => router.push('/manage-organisation')} />}
      {view.lookup.error ? <Button label="Try again" onPress={() => void view.refresh()} /> : null}
    </Screen>;
  }
  const scoped = { ...view, scope: view.scope };
  const category = categories.find((item) => item === params.category);
  return detail && id && filterContext ? <BrowseDetail key={`${scoped.scope.epoch}/${id}`} view={scoped} id={id}
    geography={filterContext} category={category} />
    : <BrowseList key={scoped.scope.epoch} view={scoped} />;
}

function BrowseList({ view }: { view: ScopedView }) {
  const [category, setCategory] = useState<Category | 'ALL'>('ALL');
  const [showFilters, setShowFilters] = useState(false);
  const [selectedArea, setSelectedArea] = useState('');
  const { scope, supplyDemand, lookup, refresh } = view;
  const settings = useDiscoveryFilters(supplyDemand.scope.membership().value?.location_review?.primary);
  const geo = settings.filters;
  const query = useMemo(() => geo ? { ...geo,
    ...(category === 'ALL' ? {} : { category }) } : null, [geo, category]);
  const router = useRouter();
  const read = useCallback((limit: number, offset: number) => query ? supplyDemand.donations.discover(scope, { ...query, limit, offset }) :
    Promise.resolve({ items: [], limit, offset, total: 0 }), [scope, supplyDemand, query]);
  const { snapshot, more } = useWorkflowPages(view, JSON.stringify([settings.area, query]), read);
  const deadlines = useMemo(() => snapshot?.items.map((item) => item.collection_deadline) ?? [], [snapshot?.items]);
  const now = useBrowseClock(deadlines);
  const items = (snapshot?.items ?? []).filter((item) => Date.parse(item.collection_deadline) > now);
  const groups = groupMarkers(items);
  const picked = groups.find((group) => group.id === selectedArea);
  const widerRadius = radii.find((radius) => radius > (query?.radius_km ?? 0));
  function open(item: DiscoveryListing) {
    if (query) router.push({ pathname: '/browse/[id]', params: { id: item.id, ...query } });
  }
  return <ResultsList items={items} refreshing={snapshot?.status === 'refreshing'}
    refresh={() => void refresh()} header={<>
      <PageHeading title="Browse food" subtitle="Find food available for pickup near you." />
      <DiscoveryFilters settings={settings} disabled={!lookup.fresh} />
      {geo && <Button label={showFilters ? 'Hide filters' : 'Filters'} icon="tune" secondary
        onPress={() => setShowFilters(!showFilters)} />}
      {geo && showFilters && <FilterChips label="Meal type" value={category}
        options={[{ value: 'ALL', label: 'All meal types' }, ...choices(categories)]}
        onChange={setCategory} disabled={!lookup.fresh} />}
      {settings.centre && query && <>
        <GeographyMap key={`${settings.centre.latitude}/${settings.centre.longitude}/${query.radius_km}`} centre={settings.centre}
          zoomSpan={(query.radius_km ?? 10) / 38}
          pins={groups.map((group) => ({ ...group, label: `${group.label} · ${group.items.length} listings` }))}
          selected={selectedArea} onSelect={setSelectedArea} />
        {picked && <Copy>{picked.label} · {picked.items.map((item) => foodItemNames(item.items)).join(' / ')}</Copy>}
      </>}
      {lookup.error || snapshot?.error ? <Message tone="error">{lookup.error || snapshot?.error?.message}</Message> : null}
      {(lookup.error || snapshot?.error) && <Button label="Try again" secondary onPress={() => void refresh()} />}
      {query && !snapshot && !lookup.error ? <Busy label="Loading food" /> : null}
      {query && items.length === 0 && snapshot?.status && ['empty', 'ready'].includes(snapshot.status) &&
        <Card><SectionLabel>No food available nearby</SectionLabel>
          {widerRadius && <Button label={`Search within ${widerRadius} km`} secondary disabled={!lookup.fresh}
            onPress={() => settings.setRadius(widerRadius)} />}
        </Card>}
      {items.length > 0 && (!lookup.fresh || snapshot?.readOnly) && <Message>Showing the last loaded listings.</Message>}
      {items.length > 0 && <SectionLabel>Available food nearby</SectionLabel>}
      {items.length > 0 && !snapshot?.readOnly && lookup.fresh &&
        <Copy>{snapshot?.total ?? items.length} within {query?.radius_km} km</Copy>}
    </>} row={(item) => <ListingRow title={item.donor_display_name} onPress={() => open(item)} badge="Available">
      {item.items.map(({ name }) => name).join(', ')}
      {'\n'}{item.geography.area_label} · {item.geography.distance_band}
      {'\n'}Pickup by {displayLocalTime(item.collection_deadline)}
    </ListingRow>}
    footer={snapshot?.nextOffset != null && <Button label="Load more" secondary
      disabled={!lookup.fresh} busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function BrowseDetail({ view, id, geography, category }: {
  view: ScopedView; id: string; geography: Geography; category?: Category;
}) {
  const router = useRouter();
  const { scope, supplyDemand, lookup, refresh } = view;
  const context = JSON.stringify({ ...geography, category });
  const read = useCallback(() => supplyDemand.donations.discoverOne(scope, id, JSON.parse(context)), [scope, supplyDemand, id, context]);
  const detail = useWorkflowDetail<DiscoveryListing>(view, `${id}/${context}`, read);
  const [savedId, setSavedId] = useState<string>();
  useFocusEffect(useCallback(() => () => setSavedId(undefined), []));
  const mutation = useMutationState(view, 'reservations');
  const deadline = detail.data?.collection_deadline;
  const deadlines = useMemo(() => deadline ? [deadline] : [], [deadline]);
  const now = useBrowseClock(deadlines);
  const elapsed = !!detail.data && Date.parse(detail.data.collection_deadline) <= now;
  const item = elapsed ? null : detail.data;
  const error = lookup.error || detail.error?.message;
  const canReserve = !!item && !savedId && !item.has_active_reservation && view.access.canWriteRequests &&
    lookup.fresh && !detail.readOnly && !mutationPending(mutation);
  return <Screen footer={canReserve && <Button label="Reserve" onPress={() => {
    if (view.ticket()() && Date.parse(item.collection_deadline) > Date.now() &&
        !mutationPending(supplyDemand.mutations.state('reservations'))) {
      const { radius_km } = JSON.parse(context) as Geography;
      void supplyDemand.mutations.submit(supplyDemand.reservations.reserve(scope, id, radius_km));
    }
  }} />}>
    <PageHeading title="Donation details" />
    <PickupRecovery view={view} completed={(pickupId) => { setSavedId(pickupId); void refresh(); }} />
    {savedId && <>
      <Message>Donation reserved. Open Pickups for the location and handover code.</Message>
      <Button label="View pickup" onPress={() => router.push(`/pickups/${savedId}`)} />
    </>}
    {error && (!savedId || lookup.error) ? <Message tone="error">{error}</Message> : null}
    {elapsed ? <Message>This listing is no longer available.</Message> : null}
    {!item && !error && !elapsed && !savedId && <Busy label="Loading food details" />}
    {item && <>
      <FoodListingDetails items={item.items} deadline={item.collection_deadline} photo={item.photo_base64}>
        <SectionLabel>Donor</SectionLabel>
        <Copy>{item.donor_display_name}</Copy>
        <SectionLabel>Approximate area</SectionLabel>
        <Copy>{item.geography.area_label} · {item.geography.distance_band}</Copy>
      </FoodListingDetails>
      {(detail.readOnly || !lookup.fresh) && <Copy>Showing the last loaded details.</Copy>}
      {item.has_active_reservation && !savedId && <Message>Your organisation already has an active reservation. Open Pickups to view it.</Message>}
    </>}
    {error ? <Button label="Refresh details" secondary onPress={() => void refresh()} /> : null}
    <Button label="Back to browse" secondary onPress={() => router.dismissTo('/browse')} />
  </Screen>;
}

function useBrowseClock(deadlines: readonly string[]) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const next = Math.min(...deadlines.map(Date.parse).filter((time) => time > now));
    if (!Number.isFinite(next)) return;
    const delay = Math.min(Math.max(0, next - Date.now()), 2_147_483_647);
    const timer = setTimeout(() => setNow(Date.now()), delay);
    return () => clearTimeout(timer);
  }, [deadlines, now]);
  return now;
}
