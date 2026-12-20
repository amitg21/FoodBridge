import { useIsFocused, useRouter } from 'expo-router';
import { useEffect } from 'react';

import { Brand, Busy, Copy, Screen } from '../components/form';
import { useSession } from '../services/session-provider';

export default function EntryScreen() {
  const { state } = useSession();
  const router = useRouter();
  const focused = useIsFocused();
  const destination = state.status === 'restoring' ? null : state.status === 'signed-in' ? '/home' : '/login';

  // Expo Router 58.1.0 can miss the focus event when a guard falls back to this screen.
  useEffect(() => {
    if (focused && destination) router.replace(destination);
  }, [destination, focused, router]);

  return <Screen centered>
    <Brand />
    <Copy>Bridging surplus and need.</Copy>
    <Busy label={destination === null ? 'Restoring your session…' : 'Opening FoodBridge…'} />
  </Screen>;
}
