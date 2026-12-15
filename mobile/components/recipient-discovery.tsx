import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';

import { geographyFromRoute, groupMarkers } from '../services/geography-contracts';
import type { Geography } from '../services/geography-contracts';
import { routeRecordId } from '../services/workflow-screen-policy';
import { Busy, Button, Card, Copy, Message, Screen, SectionLabel } from './form';
import { DiscoveryFilters, useDiscoveryFilters } from './geography-fields';
import { GeographyMap } from './geography-map';
import { DemoHeading, ListingRow, ShowcaseList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';

export function RecipientDiscovery({ detail = false }: { detail?: boolean }) {
  const view = useWorkflowAccess();
  const router = useRouter();
  const params = useLocalSearchParams();
  const id = routeRecordId(params.id);
  const context = geographyFromRoute(params);
  if (!view.scope || !view.lastAccess.canDiscoverRecipients ||
      (detail && (!id || !context))) return <Screen underHeader>
    <DemoHeading title="Recipient organisations" />
    {!view.lookup.checked ? <Busy label="Loading access" /> :
      <Message>{view.lookup.error || 'Recipient discovery is unavailable for this account.'}</Message>}
    {view.lookup.error && <Button label="Try again" secondary onPress={() => void view.refresh()} />}
    <Button label="Back" secondary onPress={() => router.back()} />
  </Screen>;
  const scoped = { ...view, scope: view.scope };
  return detail && id && context ? <RecipientDetail key={`${view.scope.epoch}/${id}`} view={scoped} id={id} filters={context} /> :
    <RecipientList key={view.scope.epoch} view={scoped} />;
}

function RecipientList({ view }: { view: ScopedView }) {
  const { scope, supplyDemand, lookup } = view;
  const router = useRouter();
  const settings = useDiscoveryFilters(supplyDemand.scope.membership().value?.location_review?.primary);
  const filters = settings.filters;
  const [areaId, setArea] = useState('');
  const read = useCallback((limit: number, offset: number) => filters ?
    supplyDemand.geography.recipients(scope, { ...filters, limit, offset }) : Promise.resolve({ items: [], limit, offset, total: 0 }),
  [scope, supplyDemand, filters]);
  const { snapshot, more } = useWorkflowPages(view, JSON.stringify([settings.area, filters]), read);
  const items = snapshot?.items ?? [];
  const groups = groupMarkers(items);
  const selected = groups.find((group) => group.id === areaId);
  const error = lookup.error || snapshot?.error?.message;
  return <ShowcaseList items={items} refreshing={snapshot?.status === 'refreshing'} refresh={() => void view.refresh()}
    header={<>
      <DemoHeading title="Discover" subtitle="Find verified recipient organisations near your primary location." />
      <DiscoveryFilters settings={settings} disabled={!lookup.fresh} />
      {settings.centre && filters && <>
        <GeographyMap key={`${settings.centre.latitude}/${settings.centre.longitude}/${filters.radius_km}`} centre={settings.centre}
          zoomSpan={(filters.radius_km ?? 10) / 38}
          pins={groups.map((group) => ({ ...group, label: `${group.label} · ${group.items.length} organisations` }))}
          selected={areaId} onSelect={setArea} />
        {selected && <Copy>{selected.label} · {selected.items.map((item) => item.display_name).join(', ')}</Copy>}
      </>}
      {error && <Message tone="error">{error}</Message>}
      {error && <Button label="Try again" secondary onPress={() => void view.refresh()} />}
      {filters && !snapshot && !error && <Busy label="Loading recipient organisations" />}
      {filters && snapshot?.status === 'empty' && <Copy>No eligible recipient organisations in this area.</Copy>}
      {items.length > 0 && (!lookup.fresh || snapshot?.readOnly) && <Copy>Showing the last loaded organisations.</Copy>}
      {items.length > 0 && <SectionLabel>Nearby organisations</SectionLabel>}
    </>}
    row={(item) => <ListingRow title={item.display_name} badge="Verified" onPress={() => {
      if (filters) router.push({ pathname: '/recipient-discovery/[id]', params: { ...filters, id: item.id } });
    }} action={view.access.canWriteDonations && lookup.fresh && !snapshot?.readOnly &&
      <Button label="Post food" icon="add" secondary onPress={() => router.push('/donations/new')} />
    }>{item.geography.area_label} · {item.geography.distance_band}</ListingRow>}
    footer={snapshot?.nextOffset != null && <Button label="Load more" secondary disabled={!lookup.fresh}
      busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function RecipientDetail({ view, id, filters }: { view: ScopedView; id: string; filters: Geography }) {
  const router = useRouter();
  const { scope, supplyDemand, lookup } = view;
  const context = JSON.stringify(filters);
  const read = useCallback(() => supplyDemand.geography.recipient(scope, id, JSON.parse(context)), [scope, supplyDemand, id, context]);
  const detail = useWorkflowDetail(view, `${id}/${context}`, read);
  const error = lookup.error || detail.error?.message;
  return <Screen underHeader>
    <DemoHeading title={detail.data?.display_name ?? 'Recipient organisation'} />
    {error && <Message tone="error">{error}</Message>}
    {!detail.data && !error && <Busy label="Loading recipient organisation" />}
    {detail.data && <>
      <Card>
        <Copy>{detail.data.geography.area_label} · {detail.data.geography.distance_band}</Copy>
        <Copy>{detail.readOnly || !lookup.fresh ? 'Showing last loaded details.' : 'Verified recipient organisation'}</Copy>
      </Card>
      {view.access.canWriteDonations && lookup.fresh && !detail.readOnly &&
        <Button label="Post food" icon="add" onPress={() => router.push('/donations/new')} />}
    </>}
    <Button label="Back to discovery" secondary onPress={() => router.dismissTo('/recipient-discovery')} />
  </Screen>;
}
