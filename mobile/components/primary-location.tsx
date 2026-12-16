import { useCallback, useRef, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { AppState } from 'react-native';

import { ApiError } from '../services/api';
import type { Membership, SavedPrimaryLocation, VerificationSubmission } from '../services/auth-api';
import { authMessage } from '../services/form-policy';
import { realGeographyId } from '../services/geography-contracts';
import type { GeoPoint } from '../services/geography-contracts';
import { generateOperationKey } from '../services/secure-operation-key';
import { useSession } from '../services/session-provider';
import { Button, Checks, Copy, Field, Heading, Message, SectionLabel } from './form';
import { LocationPicker } from './geography-fields';
import { GeographyMap } from './geography-map';

export function PrimaryLocation({ membership, refreshed, disabled = false, saved }: {
  membership: Membership; refreshed: () => Promise<void>; disabled?: boolean; saved?: SavedPrimaryLocation | null;
}) {
  const { api, session } = useSession();
  const { organisation, membership_role, location_review } = membership;
  const state = location_review?.review_state ?? 'NOT_SUBMITTED';
  const recipient = organisation.type === 'RECIPIENT';
  const [editing, setEditing] = useState(state === 'NOT_SUBMITTED');
  const [selection, setSelection] = useState<GeoPoint | null>(null);
  const [label, setLabel] = useState('');
  const [published, setPublished] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const retry = useRef<{ fingerprint: string; key: string } | undefined>(undefined);
  const change = useRef(0);
  const saving = useRef(false);
  const currentPoint = location_review?.primary?.city_id === realGeographyId ? saved?.point : undefined;
  const point = selection ?? currentPoint;
  const pinChanged = !!selection && (selection.latitude !== currentPoint?.latitude || selection.longitude !== currentPoint?.longitude);
  const changed = pinChanged || label.trim() !== saved?.label ||
    (recipient && published !== !!saved?.publish_coarse_area);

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
    if (disabled || !changed || !point || version === undefined || saving.current || membership_role !== 'OWNER') return;
    const cleaned = label.trim();
    if (!cleaned || Array.from(cleaned).length > 120 || /[\p{Cc}\p{Cs}]/u.test(cleaned)) {
      setError('Enter a location name with 1-120 characters.');
      return;
    }
    const body: VerificationSubmission = { fixture: { source: 'real', ...point }, expected_verification_version: version,
      label: cleaned, publish_coarse_area: recipient && published };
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
        ? 'Resolve existing pickups before changing your location.' : authMessage(failure));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <>
    <Heading>Location</Heading>
    {recipient ? <>
      {state === 'LEGACY_UNMAPPED' && <Copy>Set your location on the map to use nearby discovery.</Copy>}
      {state === 'NOT_SUBMITTED' && <Copy>Confirm your location to request verification.</Copy>}
      {state === 'APPROVED' && <Copy>{location_review?.primary?.marker ? 'Location saved.' : 'Set your location on the map to use nearby discovery.'}</Copy>}
      {state === 'SUBMITTED' && <Copy>Location submitted for review.</Copy>}
      {state === 'REJECTED' && <Copy>Correct your location and resubmit it for review.</Copy>}
    </> : <Copy>{currentPoint ? 'Location saved.' : 'Confirm your location to post food and find nearby recipients.'}</Copy>}
    {!editing && saved && <>
      <SectionLabel>Saved location</SectionLabel>
      <Copy>{saved.label}</Copy>
      {!recipient && currentPoint &&
        <Copy>New donations use this location for pickup.</Copy>}
      {saved.point && <GeographyMap key={`${saved.point.latitude}/${saved.point.longitude}`}
        centre={saved.point} pins={[]} pin={{ point: saved.point, label: saved.label }} />}
    </>}
    {membership_role === 'OWNER' && !editing && <Button label={state === 'LEGACY_UNMAPPED' ? 'Set location' : 'Change location'}
      secondary disabled={disabled} onPress={() => {
        setLabel(saved?.label ?? '');
        setPublished(saved?.publish_coarse_area ?? false);
        setEditing(true);
      }} />}
    {membership_role === 'OWNER' && editing && <>
      {recipient && organisation.verification_status === 'SUSPENDED' && <Copy>You can submit a correction while your organisation remains suspended.</Copy>}
      {saved?.point && <Copy>Search for a place or move the pin to choose a new location.</Copy>}
      <LocationPicker value={selection} initialPoint={saved?.point ?? undefined} onChange={setSelection} disabled={busy || disabled} />
      <Field label="Location name" value={label} maxLength={120} editable={!busy && !disabled} onChangeText={setLabel} />
      {recipient && <Checks label="Discovery visibility" values={published ? ['publish'] : []}
        disabled={busy || disabled}
        options={[{ value: 'publish', label: 'Share this approximate area with donors' }]}
        onChange={(values) => setPublished(values.length > 0)} />}
      {error && <Message tone="error">{error}</Message>}
      <Button label="Confirm location" icon="check-circle" busy={busy}
        disabled={disabled || !changed || !point || !label.trim()} onPress={() => void submit()} />
      {state !== 'NOT_SUBMITTED' && <Button label="Cancel location changes" secondary disabled={busy} onPress={closeEditor} />}
    </>}
  </>;
}
