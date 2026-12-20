import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { StyleSheet, Text } from 'react-native';

import { Busy, Button, Card, Copy, Field, Heading, Message, Screen } from '../../components/form';
import { colors } from '../../constants/theme';
import { isOrganisationRole } from '../../services/auth-api';
import type { Account, Membership, OrganisationType } from '../../services/auth-api';
import { authMessage, organisationMode, recipientVerification } from '../../services/form-policy';
import { useSession } from '../../services/session-provider';

type OrganisationState =
  | { kind: 'loading' }
  | { kind: 'failed'; message: string }
  | { kind: 'ready'; membership: Membership | null };

function OrganisationPanel({ account, role }: { account: Account; role: OrganisationType }) {
  const { api, session } = useSession();
  const router = useRouter();
  const [data, setData] = useState<OrganisationState>({ kind: 'loading' });
  const [name, setName] = useState('');
  const [editingName, setEditingName] = useState(false);
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const ticket = useRef(0);

  const load = useCallback(async () => {
    const request = ++ticket.current;
    setData({ kind: 'loading' });
    setEditingName(false);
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
    if (membership && invalidName) return;
    saving.current = true;
    const request = ++ticket.current;
    setBusy(true);
    try {
      const organisation = await session.authorized((access) => membership
        ? api.renameOrganisation(access, membership.organisation.id, name.trim())
        : api.createOrganisation(access, account.display_name, role));
      if (ticket.current === request) {
        setData({ kind: 'ready', membership: membership ? { ...membership, organisation } : { organisation, membership_role: 'OWNER' } });
        setName(organisation.name);
        setEditingName(false);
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
    <Heading>{role === 'DONOR' ? 'Set up your donor profile' : 'Set up your organisation'}</Heading>
    <Copy>{account.display_name}</Copy>
    {error ? <Message tone="error">{error} Check whether an organisation already exists before resubmitting.</Message> : null}
    <Button label={busy ? 'Creating…' : role === 'DONOR' ? 'Create donor profile' : 'Create organisation'} busy={busy} onPress={() => void save()} />
    {error ? <Button label="Check for an existing organisation" secondary disabled={busy} onPress={() => void load()} /> : null}
  </Card>;

  const verification = recipientVerification(membership.organisation);
  const verified = verification?.state === 'VERIFIED';
  const needsLocation = !membership.location_review || membership.location_review.review_state === 'NOT_SUBMITTED';
  return <Card>
    <Heading>{membership.organisation.name}</Heading>
    {verification && (verified ? <Text accessibilityLabel="Organisation verified" accessibilityLiveRegion="polite" style={styles.verified}>
      {'\u2713'} {verification.title}
    </Text> : <>
      <Message>{verification.state === 'PENDING' && needsLocation ? 'Verification setup required' : verification.title}</Message>
      {!(verification.state === 'PENDING' && needsLocation) && <Copy>{verification.detail}</Copy>}
    </>)}
    <Button label={needsLocation && mode === 'owner' ? 'Set location' : 'View location'} secondary
      onPress={() => router.push('/primary-location')} />
    {mode === 'owner' && (editingName ? <>
      <Field label="Organisation name" value={name} onChangeText={setName} editable={!busy} maxLength={160}
        error={submitted && invalidName ? 'Enter a name with 1–160 characters.' : undefined} />
      <Button label={busy ? 'Saving…' : 'Save name'} busy={busy}
        disabled={name.trim() === membership.organisation.name} onPress={() => void save()} />
      <Button label="Cancel name changes" secondary disabled={busy} onPress={() => {
        setName(membership.organisation.name);
        setEditingName(false);
        setSubmitted(false);
        setError('');
      }} />
    </> : <Button label="Edit organisation name" secondary onPress={() => setEditingName(true)} />)}
    {error ? <Message tone="error">{error}</Message> : null}
    {verification && !verified && <>
      <Button label="Refresh verification status" secondary disabled={busy} onPress={() => void load()} />
      <Copy>Verification is required to browse and reserve food.</Copy>
    </>}
  </Card>;
}

const styles = StyleSheet.create({
  verified: {
    alignSelf: 'flex-start', backgroundColor: colors.soft, color: colors.primaryDark,
    borderRadius: 12, paddingHorizontal: 10, paddingVertical: 4, fontSize: 14, fontWeight: '700',
  },
});

export default function ManageOrganisationScreen() {
  const { state } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  const { role } = account;
  if (!isOrganisationRole(role)) return null;
  return <Screen underHeader>
    <Heading>Manage organisation</Heading>
    <OrganisationPanel key={account.id} account={account} role={role} />
  </Screen>;
}
