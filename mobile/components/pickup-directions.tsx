import { useRef, useState } from 'react';
import { Linking } from 'react-native';

import { supplyDemandError } from '../services/supply-demand-errors';
import { Button, Copy, Message } from './form';
import type { ScopedView } from './use-workflow';

export function PickupDirections({ view, id, expiresAt }: { view: ScopedView; id: string; expiresAt: string }) {
  const [guidance, setGuidance] = useState<{ text: string; canOpen: boolean }>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);

  async function read(open: boolean) {
    const current = view.ticket();
    const fresh = () => current() && Date.now() < Date.parse(expiresAt);
    if (pending.current || !fresh()) return;
    pending.current = true;
    setBusy(true);
    setError('');
    setGuidance(undefined);
    try {
      const result = await view.supplyDemand.reservations.directions(view.scope, id);
      if (!fresh()) return;
      const destination = result.destination;
      setGuidance({ text: result.guidance, canOpen: destination !== null });
      if (open && destination) {
        const target = encodeURIComponent(`${destination.latitude},${destination.longitude}`);
        if (fresh()) await Linking.openURL(`https://www.google.com/maps/dir/?api=1&destination=${target}`);
      }
    } catch (failure) {
      if (fresh()) setError(open ? 'Directions could not be opened. Refresh the pickup and try again.' : supplyDemandError(failure).message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return <>
    <Button label="Show pickup directions" busy={busy} secondary onPress={() => void read(false)} />
    {guidance && <Copy>{guidance.text}</Copy>}
    {guidance?.canOpen && <Button label="Open synthetic destination in Maps" secondary disabled={busy} onPress={() => void read(true)} />}
    {error && <Message tone="error">{error}</Message>}
  </>;
}
