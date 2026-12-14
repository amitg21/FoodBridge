import { Redirect } from 'expo-router';

import { Brand, Busy, Copy, Screen } from '../components/form';
import { useSession } from '../services/session-provider';

export default function EntryScreen() {
  const { state } = useSession();
  if (state.status === 'signed-in') return <Redirect href="/home" />;
  if (state.status === 'signed-out') return <Redirect href="/login" />;
  return <Screen centered>
    <Brand />
    <Copy>Bridging surplus and need.</Copy>
    <Busy label="Restoring your session…" />
  </Screen>;
}
