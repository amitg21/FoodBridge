import { useRouter } from 'expo-router';

import { Button, Card, Copy, Heading, Screen } from '../../../components/form';
import { isOrganisationRole } from '../../../services/auth-api';
import { useSession } from '../../../services/session-provider';

export default function ProfileScreen() {
  const router = useRouter();
  const { state, session } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  return <Screen aboveTabs={isOrganisationRole(account.role)}>
    <Heading>Profile</Heading>
    <Card>
      <Heading>{account.display_name}</Heading>
      <Copy>{account.email}</Copy>
      <Copy>{account.role === 'DONOR' ? 'Donor account' : 'Recipient account'}</Copy>
      {isOrganisationRole(account.role) && <Button label="Manage organisation" secondary onPress={() => router.push('/manage-organisation')} />}
    </Card>
    <Button label="Sign out" secondary onPress={() => void session.logout()} />
  </Screen>;
}
