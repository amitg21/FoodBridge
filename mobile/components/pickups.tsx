import { useLocalSearchParams, useRouter } from 'expo-router';
import { Fragment, useCallback, useEffect, useState } from 'react';
import { Alert, Linking } from 'react-native';

import { foodItemNames } from '../services/donation-display';
import type { PickupSummary, PickupView } from '../services/reservations-api';
import { canShowPickupDetails, pickupDisplayAddress } from '../services/pickup-policy';
import { displayLocalTime, routeRecordId } from '../services/workflow-screen-policy';
import { FoodItemList } from './food-listing-details';
import { Busy, Button, Card, Copy, Heading, Message, Screen, SectionLabel, Tag } from './form';
import { PickupOtp } from './pickup-otp';
import { PickupDirections } from './pickup-directions';
import { DemoHeading, ListingRow, ShowcaseList } from './showcase';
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
  return `${readable(item.status)}\n${item.ended_at ? '' : 'Pickup by '}${displayLocalTime(timestamp)}`;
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
      return { lines: items.length ? items.map((item) => `${foodItemNames(item.items)} · ${itemStatus(item)}`) : ['No pickups are currently visible.'],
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
  const active = usePickupPage(view, 'active');
  const { snapshot, more } = usePickupPage(view, 'history');
  const router = useRouter();
  const { lookup, refresh } = view;
  const [notice, setNotice] = useState('');
  const [first, ...other] = active.snapshot?.items ?? [];
  return <ShowcaseList items={snapshot?.items ?? []} refreshing={snapshot?.status === 'refreshing' || active.snapshot?.status === 'refreshing'} refresh={() => void refresh()}
    header={<>
      <DemoHeading title="Pickups" />
      <SectionLabel>Active reservation</SectionLabel>
      <PickupRecovery view={view} completed={() => { setNotice('Pickups updated.'); void refresh(); }} />
      {notice && <Message>{notice}</Message>}
      {lookup.error || active.snapshot?.error || snapshot?.error ?
        <Message tone="error">{lookup.error || active.snapshot?.error?.message || snapshot?.error?.message}</Message> : null}
      {!active.snapshot && !lookup.error && <Busy label="Loading pickups" />}
      {first && active.snapshot?.readOnly === false && lookup.fresh &&
        <PickupContent view={view} id={first.id} confirmed={() => setNotice('Pickup confirmed.')} />}
      {first && (active.snapshot?.readOnly || !lookup.fresh) && <Copy>Pickup location and handover code are hidden until access is confirmed.</Copy>}
      {other.map((item) => <ListingRow key={item.id} title={item.organisation_name} badge="Ready for pickup"
        onPress={() => router.push(`/pickups/${item.id}`)}>{foodItemNames(item.items)}</ListingRow>)}
      {active.snapshot?.nextOffset != null && <Button label="Load more active pickups" secondary disabled={!lookup.fresh}
        busy={active.snapshot.status === 'loading-more'} onPress={() => void active.more()} />}
      {active.snapshot?.status === 'empty' && <Copy>No upcoming pickups.</Copy>}
      <SectionLabel>Pickup history</SectionLabel>
      {snapshot?.status === 'empty' && <Copy>No reservation history.</Copy>}
      {snapshot?.readOnly && snapshot.items.length > 0 && <Copy>Showing the last loaded pickups.</Copy>}
    </>}
    row={(item) => <ListingRow title={foodItemNames(item.items)} badge={readable(item.status)} onPress={() => router.push(`/pickups/${item.id}`)}>
      {item.organisation_name} · {displayLocalTime(item.ended_at ?? item.expires_at)}
    </ListingRow>}
    footer={snapshot?.nextOffset != null && <Button label="Load more" secondary disabled={!lookup.fresh}
      busy={snapshot.status === 'loading-more'} onPress={() => void more()} />} />;
}

function PickupDetail({ view, id }: { view: ScopedView; id: string }) {
  return <Screen underHeader>
    <DemoHeading title="Pickup details" />
    <PickupRecovery view={view} completed={() => void view.refresh()} />
    <PickupContent view={view} id={id} />
    <Button label="Refresh pickup" onPress={() => void view.refresh()} secondary />
  </Screen>;
}

function PickupContent({ view, id, confirmed }: { view: ScopedView; id: string; confirmed?: () => void }) {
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
  const address = row?.pickup && pickupDisplayAddress(row.pickup.address);

  function confirmCancel() {
    if (!row || !canCancel) return;
    const stillHere = view.ticket();
    Alert.alert('Cancel this pickup?', row.legacy_pickup ? 'This ends your reservation.' : 'The donation will become available again until its pickup deadline.', [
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
  return <>
    {error ? <Message tone="error">{error}</Message> : null}
    {!row && !error && <Busy label="Loading pickup" />}
    {row && <Card>
      <Heading>{row.organisation_name}</Heading>
      <Tag tone={active ? 'success' : 'neutral'}>{active ? 'Ready for pickup' : readable(row.status === 'ACTIVE' ? 'EXPIRED' : row.status)}</Tag>
      <Copy>{itemStatus(row.status === 'ACTIVE' && !active ? { ...row, status: 'EXPIRED', ended_at: row.expires_at } : row)}</Copy>
      <FoodItemList items={row.items} />
      {visible && row.pickup ? <>
        <SectionLabel>Pickup location</SectionLabel>
        <Copy>{row.pickup.label}{address ? `\n${address}` : ''}</Copy>
        <PickupDirections key={`${id}/${lookup.version}`} view={view} id={id} expiresAt={row.expires_at} />
      </> : active && <Copy>Pickup details are currently unavailable. Refresh to check access.</Copy>}
      {visible && row.pickup_phone && <PartnerCall view={view} expiresAt={row.expires_at} read={read} />}
      {canCancel && <Button label="Cancel pickup" onPress={confirmCancel} secondary />}
      {canCancel && visible && <PickupOtp view={view} id={id} donor={false} reconcile={refresh} confirmed={confirmed} />}
    </Card>}
  </>;
}

function PartnerCall({ view, expiresAt, read }: {
  view: ScopedView; expiresAt: string; read: () => Promise<{ pickup_phone?: string }>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function call() {
    const ticket = view.ticket();
    if (!ticket() || Date.parse(expiresAt) <= Date.now()) return;
    setBusy(true);
    setError('');
    try {
      const { pickup_phone } = await read();
      if (!ticket() || Date.parse(expiresAt) <= Date.now()) return;
      if (pickup_phone) await Linking.openURL(`tel:${pickup_phone}`);
      else setError('The pickup partner is no longer sharing a phone number.');
    } catch { if (ticket()) setError('The pickup phone is unavailable. Refresh and try again.'); }
    finally { setBusy(false); }
  }
  return <>
    <Button label="Call pickup partner" icon="phone" busy={busy} secondary onPress={() => void call()} />
    {error && <Message tone="error">{error}</Message>}
  </>;
}

function DonorPartnerPhone({ view, donationId, item }: { view: ScopedView; donationId: string; item: PickupSummary }) {
  const { scope, supplyDemand } = view;
  const read = useCallback(() => supplyDemand.reservations.donorDetail(scope, donationId, item.id),
    [scope, supplyDemand, donationId, item.id]);
  const detail = useWorkflowDetail(view, item.id, read, false);
  return detail.data?.pickup_phone && !detail.readOnly && view.lookup.fresh
    ? <PartnerCall view={view} expiresAt={item.expires_at} read={read} /> : null;
}

export function DonationPickups({ view, donationId, category, now }: {
  view: ScopedView; donationId: string; category: PickupView; now: number;
}) {
  const { snapshot, more } = usePickupPage(view, category, donationId);
  const { scope, supplyDemand: { donorOtp }, lookup, access, refresh } = view;
  const history = category === 'history';
  const fresh = lookup.fresh && snapshot?.readOnly === false;
  const pickups = (snapshot?.items ?? []).filter((item) => history || Date.parse(item.expires_at) > now);
  useEffect(() => {
    if (snapshot?.readOnly === false && history) {
      for (const item of snapshot.items) donorOtp.discard(scope, item.id);
    }
  }, [snapshot, history, donorOtp, scope]);
  return <>
    {history && pickups.length > 0 && <Heading>Pickup history</Heading>}
    {lookup.fresh && (!snapshot || snapshot.status === 'loading') && <Busy label="Loading pickups" />}
    {snapshot?.error && <Message tone="error">{snapshot.error.message}</Message>}
    {!history && fresh && pickups.length === 0 && <Copy>No upcoming pickup.</Copy>}
    {(history || fresh) && pickups.map((item) => <Fragment key={item.id}>
      <Copy>{item.organisation_name}{'\n'}{itemStatus(item)}</Copy>
      {!history && <DonorPartnerPhone view={view} donationId={donationId} item={item} />}
      {!history && access.canWriteDonations && <PickupOtp view={view} id={item.id} donor reconcile={refresh} />}
    </Fragment>)}
    {snapshot?.nextOffset != null && <Button label="Load more" disabled={!lookup.fresh} secondary
      busy={snapshot.status === 'loading-more'} onPress={() => void more()} />}
  </>;
}
