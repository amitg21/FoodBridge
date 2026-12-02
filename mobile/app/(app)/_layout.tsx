import { Stack } from 'expo-router';
import { colors } from '../../constants/theme';

export default function AuthenticatedLayout() {
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}>
    <Stack.Screen name="home" />
    <Stack.Screen name="profile" />
  </Stack>;
}
