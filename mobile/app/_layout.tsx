import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { colors } from '../constants/theme';
import { navigationAccess } from '../services/session';
import { SessionProvider, useSession } from '../services/session-provider';

function RootStack() {
  const { state } = useSession();
  const access = navigationAccess(state);
  return <>
    <StatusBar style="dark" />
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}>
      <Stack.Screen name="index" />
      <Stack.Protected guard={access.auth}><Stack.Screen name="(auth)" /></Stack.Protected>
      <Stack.Protected guard={access.app}><Stack.Screen name="(app)" /></Stack.Protected>
    </Stack>
  </>;
}

export default function RootLayout() {
  return <SessionProvider><RootStack /></SessionProvider>;
}
