import { Tabs } from 'expo-router/js-tabs';

import { RoleBottomBar } from '../../../components/role-bottom-bar';
import { roleTabRouter, roleTabs } from '../../../services/role-navigation';
import { useSession } from '../../../services/session-provider';

export default function ShowcaseLayout() {
  const { state } = useSession();
  const account = state.status === 'signed-in' ? state.account : undefined;
  const visible: readonly string[] = roleTabs(account?.role);
  const screens = [...visible, ...['donations/index', 'donations/history', 'browse/index', 'pickups/index', 'profile']
    .filter((name) => !visible.includes(name))];

  return <Tabs key={account && account.id + '/' + account.role} backBehavior="history" UNSTABLE_router={roleTabRouter(visible)}
    tabBar={(props) => <RoleBottomBar {...props} visibleTabs={visible} />} screenOptions={{ headerShown: false }}>
    {screens.map((name) => <Tabs.Protected key={name} guard={visible.includes(name)}>
      <Tabs.Screen name={name} />
    </Tabs.Protected>)}
  </Tabs>;
}
