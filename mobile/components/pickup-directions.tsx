import { useEffect, useRef, useState } from 'react';
import { Linking } from 'react-native';

import { supplyDemandError } from '../services/supply-demand-errors';
import { Button, Message } from './form';
import type { ScopedView } from './use-workflow';

export function PickupDirections({ view, id, expiresAt }: { view: ScopedView; id: string; expiresAt: string }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  async function openDirections() {
    const current = view.ticket();
    const fresh = () => mounted.current && current() && Date.now() < Date.parse(expiresAt);
    if (pending.current || !fresh()) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const { destination } = await view.supplyDemand.reservations.directions(view.scope, id);
      if (!fresh()) return;
      if (!destination) {
        setError('Map directions are unavailable for this pickup. Check the pickup location above.');
        return;
      }
      const target = encodeURIComponent(`${destination.latitude},${destination.longitude}`);
      await Linking.openURL(`https://www.google.com/maps/dir/?api=1&destination=${target}`).catch(() => {
        if (fresh()) setError('Google Maps could not be opened. Try again.');
      });
    } catch (failure) {
      if (fresh()) setError(supplyDemandError(failure).message);
    } finally {
      pending.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  return <>
    <Button label="Directions" accessibilityLabel="Open directions in Google Maps" busy={busy} secondary
      onPress={() => void openDirections()} />
    {error && <Message tone="error">{error}</Message>}
  </>;
}
