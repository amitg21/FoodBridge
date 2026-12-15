import { useCallback, useRef, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { AppState } from 'react-native';

import { ApiError } from '../services/api';
import type { Membership, SavedPrimaryLocation, VerificationSubmission } from '../services/auth-api';
import { authMessage } from '../services/form-policy';
import type { FixtureSelection } from '../services/geography-contracts';
import { generateOperationKey } from '../services/secure-operation-key';
import { useSession } from '../services/session-provider';
import { Button, Checks, Copy, Field, Heading, Message, SectionLabel } from './form';
import { PickupLocationPicker } from './geography-fields';
import { GeographyMap } from './geography-map';

export function PrimaryLocation({ membership, refreshed, disabled = false, saved }: {
  membership: Membership; refreshed: () => Promise<void>; disabled?: boolean; saved?: SavedPrimaryLocation | null;
}) {
  const { api, session } = useSession();
  const { organisation, membership_role, location_review } = membership;
  const state = location_review?.review_state ?? 'NOT_SUBMITTED';
  const needsReview = organisation.type === 'RECIPIENT' ||
    organisation.verification_status === 'SUSPENDED' || organisation.verification_status === 'REJECTED';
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

  function closeEditor() {
    setEditing(false);
    setSelection(null);
    setPublished(false);
    setError('');
  }

  async function submit() {
    const version = organisation.verification_version;
    if (disabled || !selection || version === undefined || saving.current || membership_role !== 'OWNER') return;
    const cleaned = label.trim();
    if (!cleaned || Array.from(cleaned).length > 120 || /[\p{Cc}\p{Cs}]/u.test(cleaned)) {
      setError('Enter a location label with 1-120 characters.');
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
        closeEditor();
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
    {state === 'LEGACY_UNMAPPED' && <Copy>Set a real primary location to use nearby discovery.</Copy>}
    {state === 'NOT_SUBMITTED' && <Copy>{needsReview ? 'Confirm your primary location to request verification.' :
      'Confirm a primary location to find nearby recipients.'}</Copy>}
    {state === 'APPROVED' && <Copy>{location_review?.primary?.marker ? 'Primary location saved.' : 'Set a real primary location to use nearby discovery.'}</Copy>}
    {state === 'SUBMITTED' && <Copy>{needsReview ? 'Primary location submitted for review.' : 'Confirm your map pin to use nearby discovery.'}</Copy>}
    {state === 'REJECTED' && <Copy>Correct your primary location and resubmit it for review.</Copy>}
    {!editing && saved && <>
      <SectionLabel>Saved location</SectionLabel>
      <Copy>{saved.label}</Copy>
      {saved.point && <GeographyMap key={`${saved.point.latitude}/${saved.point.longitude}`}
        centre={saved.point} pins={[]} pin={{ point: saved.point, label: saved.label }} />}
    </>}
    {membership_role === 'OWNER' && !editing && <Button label={state === 'LEGACY_UNMAPPED' ? 'Set primary location' : 'Change primary location'}
      secondary disabled={disabled} onPress={() => {
        setLabel(saved?.label ?? '');
        setEditing(true);
      }} />}
    {membership_role === 'OWNER' && editing && <>
      {organisation.verification_status === 'SUSPENDED' && <Copy>You can submit a correction while your organisation remains suspended.</Copy>}
      {saved?.point && <Copy>Search for a place or move the pin to choose a new location.</Copy>}
      <PickupLocationPicker value={selection} initialPoint={saved?.point ?? undefined} onChange={setSelection} disabled={busy || disabled} />
      <Field label="Saved location label" value={label} maxLength={120} editable={!busy && !disabled} onChangeText={setLabel} />
      {organisation.type === 'RECIPIENT' && <Checks label="Discovery visibility" values={published ? ['publish'] : []}
        disabled={busy || disabled}
        options={[{ value: 'publish', label: 'Share this approximate area with donors' }]}
        onChange={(values) => setPublished(values.length > 0)} />}
      {error && <Message tone="error">{error}</Message>}
      <Button label="Confirm location" icon="check-circle" busy={busy}
        disabled={disabled || !selection || !label.trim()} onPress={() => void submit()} />
      {state !== 'NOT_SUBMITTED' && <Button label="Cancel location changes" secondary disabled={busy} onPress={closeEditor} />}
    </>}
  </>;
}
