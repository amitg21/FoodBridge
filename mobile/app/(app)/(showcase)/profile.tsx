import { useRouter } from 'expo-router';

import { Button, Copy, Heading, Screen } from '../../../components/form';
import { isOrganisationRole } from '../../../services/auth-api';
import { useSession } from '../../../services/session-provider';

export default function ProfileScreen() {
  const router = useRouter();
  const { state, session } = useSession();
  if (state.status !== 'signed-in') return null;
  const { account } = state;
  return <Screen aboveTabs={isOrganisationRole(account.role)}>
    <Heading>Profile</Heading>
      <Heading>{account.display_name}</Heading>
      <Copy>{account.email}</Copy>
      <Copy>Role · {account.role.toLowerCase()}</Copy>
    {isOrganisationRole(account.role) && <Button label="Manage organisation" secondary onPress={() => router.push({ pathname: '/home', params: { manage: '1' } })} />}
    <Button label="Sign out" onPress={() => void session.logout()} />
  </Screen>;
}
