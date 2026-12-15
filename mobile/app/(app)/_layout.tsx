import { Stack } from 'expo-router';
import { colors } from '../../constants/theme';
import { useSession } from '../../services/session-provider';

export const unstable_settings = { anchor: '(showcase)' };

const donationHeader = {
  headerShown: true,
  headerTitle: '',
  headerShadowVisible: false,
  headerTintColor: colors.primaryDark,
  headerStyle: { backgroundColor: colors.background },
};

export default function AuthenticatedLayout() {
  const { state } = useSession();
  const role = state.status === 'signed-in' ? state.account.role : null;
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}>
    <Stack.Screen name="(showcase)" />
    <Stack.Protected guard={role === 'DONOR' || role === 'RECIPIENT'}>
      <Stack.Screen name="manage-organisation" options={donationHeader} />
    </Stack.Protected>
    <Stack.Protected guard={role === 'DONOR' || role === 'RECIPIENT'}>
      <Stack.Screen name="primary-location" options={donationHeader} />
    </Stack.Protected>
    <Stack.Protected guard={role === 'DONOR'}>
      <Stack.Screen name="recipient-discovery/index" options={donationHeader} />
      <Stack.Screen name="recipient-discovery/[id]" options={donationHeader} />
      <Stack.Screen name="donations/new" options={donationHeader} />
      <Stack.Screen name="donations/[id]/index" options={donationHeader} />
      <Stack.Screen name="donations/[id]/edit" options={donationHeader} />
    </Stack.Protected>
    <Stack.Protected guard={role === 'RECIPIENT'}><Stack.Screen name="browse/[id]" /></Stack.Protected>
    <Stack.Protected guard={role === 'RECIPIENT'}><Stack.Screen name="pickups/[id]" options={donationHeader} /></Stack.Protected>
    <Stack.Protected guard={false}><Stack.Screen name="requests" /></Stack.Protected>
    <Stack.Protected guard={role === 'DONOR'}><Stack.Screen name="locations" /></Stack.Protected>
  </Stack>;
}
