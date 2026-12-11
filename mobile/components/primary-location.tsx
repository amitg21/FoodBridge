import { useCallback, useRef, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { AppState } from 'react-native';

import { ApiError } from '../services/api';
import type { Membership, VerificationSubmission } from '../services/auth-api';
import { authMessage } from '../services/form-policy';
import type { FixtureSelection } from '../services/geography-contracts';
import { generateOperationKey } from '../services/secure-operation-key';
import { useSession } from '../services/session-provider';
import { Button, Checks, Copy, Field, Heading, Message } from './form';
import { FixturePicker } from './geography-fields';

export function PrimaryLocation({ membership, refreshed }: { membership: Membership; refreshed: () => Promise<void> }) {
  const { api, session } = useSession();
  const { organisation, membership_role, location_review } = membership;
  const state = location_review?.review_state ?? 'NOT_SUBMITTED';
  const [editing, setEditing] = useState(state === 'NOT_SUBMITTED');
  const [selection, setSelection] = useState<FixtureSelection | null>(null);
  const [label, setLabel] = useState('');
  const [published, setPublished] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const retry = useRef<{ fingerprint: string; key: string } | undefined>(undefined);
  const change = useRef(0);
  const saving = useRef(false);

  useFocusEffect(useCallback(() => {
    const listener = AppState.addEventListener('change', (next) => { if (next !== 'active') change.current += 1; });
    return () => { change.current += 1; listener.remove(); };
  }, []));

  async function submit() {
    const version = organisation.verification_version;
    if (!selection || version === undefined || saving.current || membership_role !== 'OWNER') return;
    const cleaned = label.trim();
    if (!cleaned || Array.from(cleaned).length > 120 || /[\p{Cc}\p{Cs}]/u.test(cleaned)) {
      setError('Enter a fictional location label with 1–120 characters.');
      return;
    }
    const body: VerificationSubmission = { fixture: selection.fixture, expected_verification_version: version,
      label: cleaned, publish_coarse_area: organisation.type === 'RECIPIENT' && published };
    const fingerprint = JSON.stringify(body);
    const ticket = change.current;
    saving.current = true;
    setBusy(true);
    setError('');
    try {
      if (retry.current?.fingerprint !== fingerprint) retry.current = { fingerprint, key: generateOperationKey() };
      const key = retry.current.key;
      await session.authorized((access) => {
        if (ticket !== change.current) throw new Error('The location editor is no longer active.');
        return api.submitOrganisationLocation(access, organisation.id, body, key);
      });
      if (ticket === change.current) {
        retry.current = undefined;
        setEditing(false);
        await refreshed();
      }
    } catch (failure) {
      if (ticket === change.current) setError(failure instanceof ApiError && failure.code === 'PRIMARY_LOCATION_ACTIVE_PICKUPS'
        ? 'Resolve existing pickups before changing your primary location.' : authMessage(failure));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <>
    <Heading>Primary location</Heading>
    {state === 'LEGACY_UNMAPPED' && <Copy>Choose a city manually for discovery until your primary location is approved.</Copy>}
    {state === 'NOT_SUBMITTED' && <Copy>Choose a synthetic primary location before submitting for verification.</Copy>}
    {state === 'APPROVED' && location_review?.primary && <Copy>Approved area · {location_review.primary.area_label}</Copy>}
    {state === 'SUBMITTED' && <Copy>Primary location submitted for review.</Copy>}
    {state === 'REJECTED' && <Copy>Correct your primary location and resubmit it for review.</Copy>}
    {membership_role === 'OWNER' && !editing && <Button label={state === 'LEGACY_UNMAPPED' ? 'Set primary location' : 'Change primary location'}
      secondary onPress={() => setEditing(true)} />}
    {membership_role === 'OWNER' && editing && <>
      {organisation.verification_status === 'VERIFIED' && <Copy>A material change requires a new review. Resolve active pickups before changing it.</Copy>}
      {organisation.verification_status === 'SUSPENDED' && <Copy>You can submit a correction while your organisation remains suspended.</Copy>}
      <Field label="Fictional location label" value={label} maxLength={120} editable={!busy} onChangeText={setLabel} />
      <FixturePicker value={selection} onChange={setSelection} disabled={busy} />
      {organisation.type === 'RECIPIENT' && <Checks label="Discovery visibility" values={published ? ['publish'] : []}
        options={[{ value: 'publish', label: 'Share this coarse area with verified donors after approval' }]}
        onChange={(values) => setPublished(values.length > 0)} disabled={busy} />}
      {error && <Message tone="error">{error}</Message>}
      <Button label="Submit for verification" busy={busy} disabled={!selection || !label.trim()} onPress={() => void submit()} />
      {state !== 'NOT_SUBMITTED' && <Button label="Cancel location changes" secondary disabled={busy} onPress={() => {
        setEditing(false); setLabel(''); setSelection(null); setError('');
      }} />}
    </>}
  </>;
}
