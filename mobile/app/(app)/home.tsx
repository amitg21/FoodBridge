import { Redirect, useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { StyleSheet, Text } from 'react-native';

import { Busy, Button, Card, Copy, Field, Heading, Message, Screen } from '../../components/form';
import { PrimaryLocation } from '../../components/primary-location';
import { colors } from '../../constants/theme';
import { isOrganisationRole } from '../../services/auth-api';
import type { Account, Membership, OrganisationType } from '../../services/auth-api';
import { authMessage, organisationMode, verificationLabels } from '../../services/form-policy';
import { useSession } from '../../services/session-provider';

type OrganisationState =
  | { kind: 'loading' }
  | { kind: 'failed'; message: string }
  | { kind: 'ready'; membership: Membership | null };

function OrganisationPanel({ account, role, manage }: { account: Account; role: OrganisationType; manage: boolean }) {
  const { api, session } = useSession();
  const router = useRouter();
  const [data, setData] = useState<OrganisationState>({ kind: 'loading' });
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const ticket = useRef(0);

  const load = useCallback(async () => {
    const request = ++ticket.current;
    setData({ kind: 'loading' });
    setError('');
    setSubmitted(false);
    try {
      const membership = await session.authorized(api.ownOrganisation);
      if (ticket.current !== request) return;
      setName(membership?.organisation.name ?? '');
      setData({ kind: 'ready', membership });
    } catch (failure) {
      if (ticket.current === request) setData({ kind: 'failed', message: authMessage(failure) });
    }
  }, [api, session]);

  useFocusEffect(useCallback(() => {
    void load();
    return () => { ++ticket.current; };
  }, [load]));

  if (data.kind === 'loading') return <Card><Busy label="Loading your organisation…" /></Card>;
  if (data.kind === 'failed') return <Card>
    <Message tone="error">{data.message}</Message>
    <Button label="Retry organisation lookup" secondary disabled={busy} onPress={() => void load()} />
  </Card>;

  const membership = data.membership;
  const mode = organisationMode(account, membership);
  if (mode === 'unavailable') return <Card>
    <Message tone="error">Your organisation could not be confirmed.</Message>
    <Button label="Refresh organisation" secondary onPress={() => void load()} />
  </Card>;

  const invalidName = !name.trim() || Array.from(name.trim()).length > 160 || /[\p{Cc}\p{Cs}]/u.test(name.trim());

  async function save() {
    if (saving.current || (mode !== 'onboard' && mode !== 'owner')) return;
    setSubmitted(true);
    setError('');
    if (invalidName) return;
    saving.current = true;
    const request = ++ticket.current;
    setBusy(true);
    try {
      const organisation = await session.authorized((access) => membership
        ? api.renameOrganisation(access, membership.organisation.id, name.trim())
        : api.createOrganisation(access, name.trim(), role));
      if (ticket.current === request) {
        setData({ kind: 'ready', membership: membership ? { ...membership, organisation } : { organisation, membership_role: 'OWNER' } });
        setName(organisation.name);
        setSubmitted(false);
      }
    } catch (failure) {
      if (ticket.current === request) setError(authMessage(failure));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  if (!membership) return <Card>
    <Heading>Set up your organisation</Heading>
    <Copy>Create a fictional {role.toLowerCase()} organisation to request verification.</Copy>
    <Field label="Organisation name" value={name} onChangeText={setName} editable={!busy} maxLength={160}
      error={submitted && invalidName ? 'Enter a name with 1–160 characters.' : undefined} />
    {error ? <Message tone="error">{error} Check whether an organisation already exists before resubmitting.</Message> : null}
    <Button label={busy ? 'Creating…' : 'Create organisation'} busy={busy} onPress={() => void save()} />
    {error ? <Button label="Check for an existing organisation" secondary disabled={busy} onPress={() => void load()} /> : null}
  </Card>;

  const verification = membership.organisation.verification_status;
  const status = verificationLabels[verification];
  const verified = verification === 'VERIFIED';
  if (!manage && verified) {
    return <Redirect href={role === 'DONOR' ? '/donations' : '/browse'} />;
  }
  return <Card>
    <Heading>{membership.organisation.name}</Heading>
    {verified ? <Text accessibilityLabel="Organisation verified" accessibilityLiveRegion="polite" style={styles.verified}>
      {'\u2713'} {status.title}
    </Text> : <>
      <Message>{verification === 'PENDING' && (!membership.location_review || membership.location_review.review_state === 'NOT_SUBMITTED')
        ? 'Verification setup required' : status.title}</Message>
      {(verification !== 'PENDING' || membership.location_review?.review_state === 'SUBMITTED') && <Copy>{status.detail}</Copy>}
    </>}
    <PrimaryLocation key={membership.organisation.id} membership={membership} refreshed={load} />
    {manage && role === 'DONOR' && <Button label="Manage pickup locations" secondary onPress={() => router.push('/locations')} />}
    {mode === 'owner' && <>
      <Field label="Organisation name" value={name} onChangeText={setName} editable={!busy} maxLength={160}
        error={submitted && invalidName ? 'Enter a name with 1–160 characters.' : undefined} />
      <Button label={busy ? 'Saving…' : 'Save name'} busy={busy}
        disabled={name.trim() === membership.organisation.name} onPress={() => void save()} />
    </>}
    {error ? <Message tone="error">{error}</Message> : null}
    {!verified && <>
      <Button label="Refresh verification status" secondary disabled={busy} onPress={() => void load()} />
      <Copy>Verification is required to publish or manage records.</Copy>
    </>}
  </Card>;
}

const styles = StyleSheet.create({
  verified: {
    alignSelf: 'flex-start', backgroundColor: colors.soft, color: colors.primaryDark,
    borderRadius: 12, paddingHorizontal: 10, paddingVertical: 4, fontSize: 14, fontWeight: '700',
  },
});

export default function HomeScreen() {
  const { manage } = useLocalSearchParams<{ manage?: string }>();
  const { session, state } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  const { role } = account;
  return <Screen>
    <Heading large>FoodBridge</Heading>
    <Copy>{role === 'DONOR' ? 'Donor home' : role === 'RECIPIENT' ? 'Recipient home' : 'Account home'} · {account.display_name}</Copy>
    {isOrganisationRole(role)
      ? <OrganisationPanel key={account.id} account={account} role={role} manage={manage === '1'} />
      : <Card><Copy>{role === 'ADMIN'
          ? 'Use the documented backend workflow to verify organisations.'
          : 'Collection features are planned for a later phase.'}</Copy></Card>}
    <Button label="Sign out" secondary onPress={() => void session.logout()} />
  </Screen>;
}
