import { useRouter } from 'expo-router';
import { useCallback } from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { colors, spacing } from '../constants/theme';
import { isOrganisationRole } from '../services/auth-api';
import type { Membership, OrganisationType } from '../services/auth-api';
import { verificationLabels } from '../services/form-policy';
import { useSession } from '../services/session-provider';
import { AdminVerification } from './admin-verification';
import { Brand, Busy, Button, Card, Copy, Heading, Message, Screen } from './form';
import { useWorkflowAccess, useWorkflowDetail } from './use-workflow';
import type { ScopedView } from './use-workflow';

function Metric({ value, label }: { value: number; label: string }) {
  return <View accessible accessibilityLabel={`${value.toLocaleString()} ${label.toLowerCase()}`} style={styles.metric}>
    <Text style={styles.metricValue}>{value.toLocaleString()}</Text>
    <Text style={styles.metricLabel}>{label}</Text>
  </View>;
}

function Dashboard({ view, membership, role }: { view: ScopedView; membership: Membership; role: OrganisationType }) {
  const router = useRouter();
  const { width, fontScale } = useWindowDimensions();
  const { scope, supplyDemand, lookup } = view;
  const read = useCallback(() => supplyDemand.home(scope, role), [scope, supplyDemand, role]);
  const summary = useWorkflowDetail(view, 'home', read);
  const data = summary.data;
  const failure = lookup.error || summary.error?.message;
  const online = lookup.fresh && !summary.readOnly;
  const stale = data && !online;
  const verified = membership.organisation.verification_status === 'VERIFIED';
  const actionsAvailable = verified && online;
  const status = verificationLabels[membership.organisation.verification_status];
  const compact = width < 365 || fontScale > 1.25;

  return <>
    <View style={styles.identity}>
      <Heading>{membership.organisation.name}</Heading>
      <Text accessibilityLiveRegion="polite" style={styles.status}>{status.title}</Text>
    </View>
    {!verified && <Card>
      <Copy>{membership.location_review?.review_state === 'NOT_SUBMITTED'
        ? 'Confirm a primary map pin to request verification.' : status.detail}</Copy>
      <Button label="Manage organisation" secondary onPress={() => router.push('/manage-organisation')} />
    </Card>}
    {failure && <Message tone="error">{failure}</Message>}
    {stale && <Message>Showing last confirmed data from {new Date(data.server_time).toLocaleString()}.</Message>}
    {!data && !failure && <Busy label="Loading your Home summary." />}
    {data && <>
      <Card>
        <Heading>Confirmed handovers</Heading>
        <View style={[styles.metrics, compact && styles.stacked]}>
          <Metric value={data.confirmed_pickups} label="Confirmed pickups" />
        </View>
        {data.confirmed_pickups === 0 && <Copy>No pickups have been confirmed yet.</Copy>}
      </Card>
      <Card>
        <Heading>Current activity</Heading>
        <View style={[styles.metrics, compact && styles.stacked]}>
          {data.role === 'DONOR' && <Metric value={data.activity.active_listings} label="Active showcase listings" />}
          <Metric value={data.activity.active_pickups} label="Active pickups" />
        </View>
        <Button label={role === 'DONOR' ? 'Manage donations' : 'View pickups'} secondary
          onPress={() => router.navigate(role === 'DONOR' ? '/donations' : '/pickups')} />
      </Card>
    </>}
    {actionsAvailable && <Card>
      <Heading>{role === 'DONOR' ? 'Share food' : 'Find food'}</Heading>
      {role === 'DONOR' ? <>
        {view.access.canWriteDonations && <Button label="Post food" onPress={() => router.push('/donations/new')} />}
        <Button label="Discover recipient organisations" secondary={view.access.canWriteDonations}
          onPress={() => router.push('/recipient-discovery')} />
      </> : <Button label="Browse food" onPress={() => router.navigate('/browse')} />}
    </Card>}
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
    <Heading>Set up your organisation</Heading>
      <Copy>Add your organisation and confirm its primary location to request verification.</Copy>
    <Button label="Set up organisation" onPress={() => router.push('/manage-organisation')} />
  </Card>;
}

export function Home() {
  const { state, session } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  const role = account.role;
  const organisationRole = isOrganisationRole(role);
  if (role === 'ADMIN') return <Screen>
    <Brand compact />
    <AdminVerification key={account.id} accountId={account.id} />
    <Button label="Sign out" secondary onPress={() => void session.logout()} />
  </Screen>;
  return <Screen aboveTabs={organisationRole}>
    <Brand compact />
    <Heading>Home</Heading>
    {organisationRole ? <OrganisationHome key={`${account.id}/${role}`} role={role} /> : <Card>
      <Copy>Collection features are planned for a later phase.</Copy>
      <Button label="Sign out" secondary onPress={() => void session.logout()} />
    </Card>}
  </Screen>;
}

const styles = StyleSheet.create({
  identity: { gap: spacing.small, alignItems: 'flex-start' },
  status: { color: colors.primaryDark, backgroundColor: colors.soft, paddingHorizontal: 12, paddingVertical: 5,
    borderRadius: 16, fontSize: 14, fontWeight: '700' },
  metrics: { flexDirection: 'row', gap: spacing.small },
  stacked: { flexDirection: 'column' },
  metric: { flex: 1, minWidth: 0, padding: spacing.medium, gap: 4, backgroundColor: colors.soft, borderRadius: 14 },
  metricValue: { color: colors.primaryDark, fontSize: 28, fontWeight: '800', fontVariant: ['tabular-nums'] },
  metricLabel: { color: colors.text, fontSize: 15, fontWeight: '600' },
});
