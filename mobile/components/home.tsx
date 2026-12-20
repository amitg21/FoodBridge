import { useRouter } from 'expo-router';
import { useCallback } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, spacing } from '../constants/theme';
import { isOrganisationRole } from '../services/auth-api';
import type { Membership, OrganisationType } from '../services/auth-api';
import { foodItemNames } from '../services/donation-display';
import { recipientVerification } from '../services/form-policy';
import { useSession } from '../services/session-provider';
import { isDonorActive } from '../services/supply-demand-access';
import { displayLocalTime } from '../services/workflow-screen-policy';
import { AdminVerification } from './admin-verification';
import { Busy, Button, Card, Copy, Heading, Message, Screen, SectionLabel, Tag } from './form';
import { ListingRow } from './showcase';
import { useWorkflowAccess, useWorkflowDetail } from './use-workflow';
import type { ScopedView } from './use-workflow';

function Dashboard({ view, membership, role }: { view: ScopedView; membership: Membership; role: OrganisationType }) {
  const router = useRouter();
  const { scope, supplyDemand, lookup } = view;
  const read = useCallback(() => supplyDemand.home(scope, role), [scope, supplyDemand, role]);
  const summary = useWorkflowDetail(view, 'home', read);
  const data = summary.data;
  const failure = lookup.error || summary.error?.message;
  const online = lookup.fresh && !summary.readOnly;
  const stale = data && !online;
  const verification = recipientVerification(membership.organisation);
  const verified = verification?.state === 'VERIFIED';
  const active = data?.active_pickup;
  const activePickups = data?.activity.active_pickups ?? 0;
  const donor = role === 'DONOR';
  const pending = verification?.state === 'PENDING';
  const donorRestricted = donor && !isDonorActive(membership.organisation);
  const actionsAvailable = online && (donor ? view.access.canDiscoverRecipients : verified);

  return <>
    <View style={styles.identity}>
      {verification && <Tag tone={verified ? 'success' : 'neutral'}>
        {verified ? 'Verified organisation' : pending ? 'Pending approval' : verification.title}
      </Tag>}
      <Heading>{membership.organisation.name}</Heading>
    </View>
    {donorRestricted && <Message>Your donor profile is currently unavailable for sharing food.</Message>}
    {verification && !verified && <Card style={styles.highlight}>
      <SectionLabel>{pending ? 'Verification in review' : verification.title}</SectionLabel>
      <Copy>{pending && (!membership.location_review || membership.location_review.review_state === 'NOT_SUBMITTED')
        ? 'Confirm your map pin to request verification.' : verification.detail}</Copy>
      <Button label="Review location" secondary onPress={() => router.push('/primary-location')} />
    </Card>}
    {pending && <>
      <Button label="Browse food" disabled icon="lock-outline" onPress={() => undefined} />
      <Button label="View pickups" secondary icon="inventory-2" onPress={() => router.navigate('/pickups')} />
      <SectionLabel>Verification steps</SectionLabel>
      <Card>
        <Copy>{membership.location_review?.review_state === 'NOT_SUBMITTED' ? 'Confirm your location' : 'Organisation and location saved'}</Copy>
        <Copy>Administrator verification</Copy>
        <Copy>Browse and reserve nearby food after approval</Copy>
      </Card>
    </>}
    {failure && <Message tone="error">{failure}</Message>}
    {stale && <Message>Showing last confirmed data from {new Date(data.server_time).toLocaleString()}.</Message>}
    {!data && !failure && <Busy label="Loading your Home summary." />}
    {data && !pending && <Card style={styles.highlight}>
      <View style={styles.between}><SectionLabel>Current activity</SectionLabel>
        <Tag>{activePickups} active {activePickups === 1 ? 'pickup' : 'pickups'}</Tag>
      </View>
      {active ? <>
        <Text style={styles.partner}>{active.organisation_name}</Text>
        <Copy>{foodItemNames(active.items)} · Pickup by {displayLocalTime(active.expires_at)}</Copy>
      </> : <Copy>{data.role === 'DONOR' && data.activity.active_listings ?
        `${data.activity.active_listings} donation${data.activity.active_listings === 1 ? '' : 's'} available` : 'No upcoming pickups.'}</Copy>}
    </Card>}
    {actionsAvailable && (donor ? <>
      {view.access.canWriteDonations && <Button label="Post food" icon="add-circle-outline" onPress={() => router.push('/donations/new')} />}
      <Button label="Discover recipient organisations" icon="explore" secondary onPress={() => router.push('/recipient-discovery')} />
    </> : <>
      <Button label="Browse food" icon="search" onPress={() => router.navigate('/browse')} />
      <Button label="View pickups" icon="inventory-2" secondary onPress={() => router.navigate('/pickups')} />
    </>)}
    {data && !pending && <>
      <Card style={styles.between}>
        <View style={styles.metricText}><SectionLabel>Confirmed pickups</SectionLabel><Copy>Completed handovers</Copy></View>
        <Text style={styles.metricValue}>{data.confirmed_pickups.toLocaleString()}</Text>
      </Card>
      <View style={styles.between}>
        <SectionLabel>Recent handovers</SectionLabel>
        <Pressable accessibilityRole="button" style={styles.link} onPress={() => router.navigate(donor ? '/donations/history' : '/pickups')}>
          <Text style={styles.linkText}>See all</Text>
        </Pressable>
      </View>
      {data.recent_handovers?.length ? data.recent_handovers.map((pickup) =>
        <ListingRow key={pickup.id} title={foodItemNames(pickup.items)} badge="Completed"
          onPress={() => router.push(donor ? `/donations/${pickup.donation_id}` : `/pickups/${pickup.id}`)}>
          {pickup.organisation_name} · {displayLocalTime(pickup.ended_at ?? pickup.expires_at)}
        </ListingRow>) : <Copy>No pickups have been confirmed yet.</Copy>}
    </>}
    <Button label={failure ? 'Retry Home summary' : 'Refresh Home'} secondary
      disabled={!failure && !online} onPress={() => void view.refresh()} />
  </>;
}

function OrganisationHome({ role }: { role: OrganisationType }) {
  const router = useRouter();
  const view = useWorkflowAccess();
  const { scope, lookup, supplyDemand } = view;
  const membership = scope ? supplyDemand.scope.membership().value : null;

  if (scope && membership) return <Dashboard key={scope.epoch} view={{ ...view, scope }} membership={membership} role={role} />;
  if (lookup.error) return <Card>
    <Message tone="error">{lookup.error}</Message>
    <Button label="Retry organisation lookup" secondary onPress={() => void view.refresh()} />
  </Card>;
  if (!lookup.fresh) return <Busy label="Checking your organisation." />;
  return <Card>
    <Heading>{role === 'DONOR' ? 'Set up your donor profile' : 'Set up your organisation'}</Heading>
    <Copy>{role === 'DONOR' ? 'Set a display name and pickup location to share food.' :
      'Add your organisation and confirm its location to request verification.'}</Copy>
    <Button label={role === 'DONOR' ? 'Set up donor profile' : 'Set up organisation'} onPress={() => router.push('/manage-organisation')} />
  </Card>;
}

export function Home() {
  const { state, session } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  const role = account.role;
  const organisationRole = isOrganisationRole(role);
  if (role === 'ADMIN') return <Screen>
    <Heading>Administrator</Heading>
    <AdminVerification key={account.id} accountId={account.id} />
    <Button label="Sign out" secondary onPress={() => void session.logout()} />
  </Screen>;
  return <Screen aboveTabs={organisationRole}>
    <Text style={styles.screenLabel}>Home</Text>
    {organisationRole ? <OrganisationHome key={`${account.id}/${role}`} role={role} /> : <Card>
      <Copy>FoodBridge is unavailable for this account role.</Copy>
      <Button label="Sign out" secondary onPress={() => void session.logout()} />
    </Card>}
  </Screen>;
}

const styles = StyleSheet.create({
  identity: { gap: spacing.small, alignItems: 'flex-start' },
  screenLabel: { fontSize: 20, color: colors.muted, fontWeight: '700' },
  highlight: { backgroundColor: colors.soft, borderColor: colors.primary, padding: spacing.large },
  between: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', justifyContent: 'space-between', gap: spacing.small },
  metricText: { flexShrink: 1, gap: 3 },
  metricValue: { color: colors.primaryDark, fontSize: 36, fontWeight: '800', fontVariant: ['tabular-nums'] },
  partner: { color: colors.text, fontSize: 16, fontWeight: '600' },
  link: { minHeight: 48, justifyContent: 'center' }, linkText: { color: colors.primaryDark, fontSize: 14, fontWeight: '600' },
});
