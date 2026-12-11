import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Alert } from 'react-native';

import { isPickupOtpRevoked } from '../services/donor-otp-memory';
import type { PickupSummary, PickupView } from '../services/reservations-api';
import { canShowPickupDetails } from '../services/pickup-policy';
import { displayLocalTime, routeRecordId } from '../services/workflow-screen-policy';
import { Busy, Button, Copy, Heading, Message, Screen } from './form';
import { PickupOtp } from './pickup-otp';
import { PickupDirections } from './pickup-directions';
import { DemoHeading, Dropdown, ListingRow, ShowcaseList } from './showcase';
import { useWorkflowAccess, useWorkflowDetail, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { readable } from './workflow-fields';
import { mutationPending, useMutationState, WorkflowMutation } from './workflow-mutation';

export const pickupViews = [
  { value: 'active', label: 'Upcoming pickups' }, { value: 'history', label: 'Reservation history' },
] as const;

function usePickupPage(view: ScopedView, category: PickupView, donationId?: string) {
  const { scope, supplyDemand } = view;
  const read = useCallback((limit: number, offset: number) =>
    supplyDemand.reservations.list(scope, category, { limit, offset }, donationId),
  [scope, supplyDemand, category, donationId]);
  return useWorkflowPages(view, `${donationId ?? 'mine'}/${category}`, read);
}

function itemStatus(item: PickupSummary) {
  const timestamp = item.ended_at ?? item.expires_at;
  return `${readable(item.status)} · ${item.servings} servings\n${item.ended_at ? '' : 'Pickup by '}${displayLocalTime(timestamp)}`;
}

export function PickupRecovery({ view, completed }: { view: ScopedView; completed: (id: string) => void }) {
  const { scope, supplyDemand } = view;
  return <WorkflowMutation view={view} workflow="reservations" canRetry={view.access.canWriteRequests} completed={completed}
    readSuccess={async (result) => {
      const id = routeRecordId((result as { receipt?: { id: string } }).receipt?.id);
      if (!id) throw new Error('Invalid pickup receipt.');
      return (await supplyDemand.reservations.detail(scope, id)).id;
    }}
    readReview={async () => {
      const [active, history] = await Promise.all([
        supplyDemand.reservations.list(scope, 'active'), supplyDemand.reservations.list(scope, 'history'),
      ]);
      const items = [...active.items, ...history.items];
      return { lines: items.length ? items.map((item) => `${item.food_name} · ${itemStatus(item)}`) : ['No pickups are currently visible.'],
        more: items.length < active.total + history.total };
    }} />;
}

export function Pickups({ detail = false }: { detail?: boolean }) {
  const view = useWorkflowAccess();
  const { id: raw } = useLocalSearchParams<{ id?: string }>();
  const id = routeRecordId(raw);
  if (!view.scope || !view.access.canReadRequests || (detail && !id)) return <Screen aboveTabs={!detail} underHeader={detail}>
    <DemoHeading title="Pickups" />
    {!view.lookup.checked ? <Busy label="Checking your organisation" /> :
      <Message>{view.lookup.error || 'Pickups are unavailable for this account.'}</Message>}
    {view.lookup.error ? <Button label="Try again" onPress={() => void view.refresh()} /> : null}
  </Screen>;
  const scoped = { ...view, scope: view.scope };
  return detail && id ? <PickupDetail key={`${scoped.scope.epoch}/${id}`} view={scoped} id={id} /> :
    <PickupList key={scoped.scope.epoch} view={scoped} />;
}

function PickupList({ view }: { view: ScopedView }) {
  const [category, setCategory] = useState<PickupView>('active');
  const { snapshot, more } = usePickupPage(view, category);
  const router = useRouter();
  const { lookup, refresh } = view;
  const [updated, setUpdated] = useState(false);
  return <ShowcaseList items={snapshot?.items ?? []} refreshing={snapshot?.status === 'refreshing'} refresh={() => void refresh()}
    header={<>
      <DemoHeading title="Pickups" />
      <PickupRecovery view={view} completed={() => { setUpdated(true); void refresh(); }} />
      {updated && <Message>Pickups updated.</Message>}
      <Dropdown label="Show" value={category} options={[...pickupViews]} onChange={setCategory} />
      {lookup.error || snapshot?.error ? <Message tone="error">{lookup.error || snapshot?.error?.message}</Message> : null}
      {!snapshot && !lookup.error && <Busy label="Loading pickups" />}
      {snapshot?.status === 'empty' && <Copy>{category === 'active' ? 'No upcoming pickups.' : 'No reservation history.'}</Copy>}
      {snapshot?.readOnly && snapshot.items.length > 0 && <Copy>Showing the last loaded pickups.</Copy>}
    </>}
    row={(item) => <ListingRow title={item.food_name} onPress={() => router.push(`/pickups/${item.id}`)}>
      {item.organisation_name}{'\n'}{itemStatus(item)}
    </ListingRow>}
    footer={snapshot?.nextOffset != null && <Button label="Load more" secondary disabled={!lookup.fresh}
      busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function PickupDetail({ view, id }: { view: ScopedView; id: string }) {
  const { scope, supplyDemand, lookup, refresh } = view;
  const { reservations, mutations } = supplyDemand;
  const read = useCallback(() => reservations.detail(scope, id), [scope, reservations, id]);
  const detail = useWorkflowDetail(view, id, read, false);
  const row = detail.data;
  const state = useMutationState(view, 'reservations');
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!row || row.status !== 'ACTIVE') return;
    const end = Date.parse(row.expires_at);
    let timer: ReturnType<typeof setTimeout>;
    function schedule() {
      const current = Date.now();
      setNow(current);
      if (current < end) timer = setTimeout(schedule, Math.min(60_000, end - current));
    }
    schedule();
    return () => clearTimeout(timer);
  }, [row]);
  const active = row?.status === 'ACTIVE' && Date.parse(row.expires_at) > now;
  const membership = supplyDemand.scope.membership().value;
  const fresh = lookup.fresh && !detail.readOnly;
  const pending = mutationPending(state);
  const visible = row && canShowPickupDetails(active, fresh && membership?.organisation.verification_status === 'VERIFIED',
    pending, row.expires_at, now);
  const canCancel = active && fresh && view.access.canWriteRequests && !pending;

  function confirmCancel() {
    if (!row || !canCancel) return;
    const stillHere = view.ticket();
    Alert.alert('Cancel this pickup?', 'The servings will become available again.', [
      { text: 'Keep pickup', style: 'cancel' },
      { text: 'Cancel pickup', style: 'destructive', onPress: () => {
        if (stillHere() && Date.parse(row.expires_at) > Date.now() && !mutationPending(mutations.state('reservations')))
          void mutations.submit(reservations.cancel(scope, id));
      } },
    ]);
  }

  const error = lookup.error || detail.error?.message;
  useEffect(() => {
    if (row && row.status !== 'ACTIVE') reservations.clearOtpRecovery(scope, id);
  }, [id, reservations, row, scope]);
  return <Screen underHeader>
    <DemoHeading title={row?.food_name ?? 'Pickup details'} />
    <PickupRecovery view={view} completed={() => void refresh()} />
    {error ? <Message tone="error">{error}</Message> : null}
    {!row && !error && <Busy label="Loading pickup" />}
    {row && <>
      <Copy>{row.organisation_name}</Copy>
      <Copy>{itemStatus(row.status === 'ACTIVE' && !active ? { ...row, status: 'EXPIRED', ended_at: row.expires_at } : row)}</Copy>
      {visible && row.pickup ? <>
        <Heading>Pickup location</Heading>
        <Copy>{row.pickup.label}{'\n'}{row.pickup.address}</Copy>
        <PickupDirections key={`${id}/${lookup.version}`} view={view} id={id} expiresAt={row.expires_at} />
      </> : active && <Copy>Pickup details are currently unavailable. Refresh to check access.</Copy>}
      {canCancel && <Button label="Cancel pickup" onPress={confirmCancel} secondary />}
      {canCancel && visible && <PickupOtp view={view} id={id} donor={false} reconcile={refresh} />}
    </>}
    <Button label="Refresh pickup" onPress={() => void refresh()} secondary />
  </Screen>;
}

export function DonationPickups({ view, donationId }: { view: ScopedView; donationId: string }) {
  const [category, setCategory] = useState<PickupView>('active');
  const { snapshot, more } = usePickupPage(view, category, donationId);
  const router = useRouter();
  const { scope, supplyDemand: { donorOtp } } = view;
  useEffect(() => {
    if (snapshot?.readOnly === false && category === 'history') {
      for (const item of snapshot.items) donorOtp.discard(scope, item.id);
    }
  }, [snapshot, category, donorOtp, scope]);
  return <>
    <Heading>Reservations</Heading>
    <Dropdown label="Show" value={category} options={[...pickupViews]} onChange={setCategory} />
    {!snapshot && view.lookup.fresh && <Busy label="Loading reservations" />}
    {snapshot?.error && <Message tone="error">{snapshot.error.message}</Message>}
    {snapshot?.status === 'empty' && <Copy>{category === 'active' ? 'No upcoming pickups.' : 'No reservation history.'}</Copy>}
    {snapshot?.items.map((item) => <ListingRow key={item.id} title={item.organisation_name} onPress={() =>
      router.push({ pathname: '/donations/[id]/reservations/[pickup]', params: { id: donationId, pickup: item.id } })}>
      {itemStatus(item)}
    </ListingRow>)}
    {snapshot?.nextOffset != null && <Button label="Load more" disabled={!view.lookup.fresh} secondary
      busy={snapshot.status === 'loading-more'} onPress={() => void more()} />}
  </>;
}

export function DonorPickup() {
  const { id: donation, pickup } = useLocalSearchParams<{ id?: string; pickup?: string }>();
  const donationId = routeRecordId(donation);
  const id = routeRecordId(pickup);
  const view = useWorkflowAccess();
  if (!id || !donationId || !view.scope || !view.access.canReadDonations) return <Screen underHeader>
    <DemoHeading title="Reservation" />
    {!view.lookup.checked ? <Busy label="Checking your organisation" /> :
      <Message>{view.lookup.error || 'This reservation is unavailable.'}</Message>}
  </Screen>;
  return <DonorPickupDetail key={`${view.scope.epoch}/${id}`} view={{ ...view, scope: view.scope }} id={id} donationId={donationId} />;
}

function DonorPickupDetail({ view, id, donationId }: { view: ScopedView; id: string; donationId: string }) {
  const { scope, supplyDemand: { reservations, donorOtp }, lookup, refresh, access } = view;
  const read = useCallback(() => reservations.donorDetail(scope, donationId, id), [scope, reservations, donationId, id]);
  const detail = useWorkflowDetail(view, id, read, false);
  const row = detail.data;
  const error = lookup.error || detail.error?.message;
  useEffect(() => {
    if ((detail.error && isPickupOtpRevoked(detail.error.code)) || (row && row.status !== 'ACTIVE')) {
      donorOtp.discard(scope, id);
    }
  }, [detail.error, donorOtp, id, row, scope]);
  return <Screen underHeader>
    <DemoHeading title={row?.food_name ?? 'Reservation'} />
    {error ? <Message tone="error">{error}</Message> : null}
    {!row && !error && <Busy label="Loading reservation" />}
    {row && <>
      <Copy>{row.organisation_name}</Copy>
      <Copy>{itemStatus(row)}</Copy>
      {row.status === 'ACTIVE' && lookup.fresh && !detail.readOnly && access.canWriteDonations &&
        <PickupOtp view={view} id={id} donor reconcile={refresh} />}
    </>}
    <Button label="Refresh reservation" onPress={() => void refresh()} secondary />
  </Screen>;
}
