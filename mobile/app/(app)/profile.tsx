import { useRouter } from 'expo-router';

import { Button, Card, Copy, Heading, Screen } from '../../components/form';
import { useSession } from '../../services/session-provider';

export default function ProfileScreen() {
  const router = useRouter();
  const { state, session } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  return <Screen>
    <Heading>Profile</Heading>
    <Card>
      <Heading>{account.display_name}</Heading>
      <Copy>{account.email}</Copy>
      <Copy>Role · {account.role.toLowerCase()}</Copy>
    </Card>
    <Button label="Back to home" secondary onPress={() => router.dismissTo('/home')} />
    <Button label="Sign out" onPress={() => void session.logout()} />
  </Screen>;
}
