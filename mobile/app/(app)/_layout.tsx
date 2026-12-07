import { Stack } from 'expo-router';
import { colors } from '../../constants/theme';
import { useSession } from '../../services/session-provider';

export default function AuthenticatedLayout() {
  const { state } = useSession();
  const role = state.status === 'signed-in' ? state.account.role : null;
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}>
    <Stack.Screen name="home" />
    <Stack.Screen name="profile" />
    <Stack.Protected guard={role === 'DONOR'}><Stack.Screen name="donations" /></Stack.Protected>
    <Stack.Protected guard={role === 'RECIPIENT'}><Stack.Screen name="requests" /></Stack.Protected>
    <Stack.Protected guard={role === 'DONOR' || role === 'RECIPIENT'}><Stack.Screen name="locations" /></Stack.Protected>
  </Stack>;
}
