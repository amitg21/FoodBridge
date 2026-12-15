import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import type { BottomTabBarProps } from 'expo-router/js-tabs';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors } from '../constants/theme';

const tabs = {
  home: 'Home',
  'donations/index': 'Donations',
  'donations/history': 'History',
  'browse/index': 'Browse',
  'pickups/index': 'Pickups',
  profile: 'Profile',
} as const;

type TabLabel = typeof tabs[keyof typeof tabs];
const icons = {
  Home: 'home', Donations: 'volunteer-activism', History: 'history',
  Browse: 'explore', Pickups: 'shopping-bag', Profile: 'person-outline',
} as const satisfies Record<TabLabel, keyof typeof MaterialIcons.glyphMap>;

function tabLabel(name: string) {
  return Object.hasOwn(tabs, name) ? tabs[name as keyof typeof tabs] : undefined;
}

export function RoleBottomBar({ state, descriptors, emitter, navigateToTab, insets, visibleTabs }: BottomTabBarProps & {
  visibleTabs: readonly string[];
}) {
  const routes = visibleTabs.flatMap((name) => {
    const route = state.routes.find((entry) => entry.name === name);
    const label = tabLabel(name);
    return route && label && !descriptors[route.key]?.options.hidden ? [{ key: route.key, label }] : [];
  });
  if (routes.length < 2) return null;

  const active = state.routes[state.index]?.key;
  return <View accessibilityRole="tablist" style={[styles.bar, {
    paddingBottom: insets.bottom + 5, paddingLeft: insets.left, paddingRight: insets.right,
  }]}>
    {routes.map(({ key, label }) => {
      const selected = key === active;
      return <Pressable key={key} testID={`role-tab-${label.toLowerCase()}`} style={styles.tab}
        accessibilityRole="tab" accessibilityLabel={label} accessibilityState={{ selected }}
        onPress={() => {
          const event = emitter.emit({ type: 'tabPress', target: key, canPreventDefault: true });
          if (!selected && !event.defaultPrevented) navigateToTab(key);
        }}>
        <View accessible={false} importantForAccessibility="no-hide-descendants"
          style={[styles.iconBadge, selected && styles.selectedIcon]}>
          <MaterialIcons name={icons[label]} size={23} color={selected ? colors.primaryDark : colors.muted} />
        </View>
        <Text style={[styles.label, selected && styles.selectedLabel]}>{label}</Text>
      </Pressable>;
    })}
  </View>;
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row', backgroundColor: colors.surface, borderTopColor: colors.border,
    borderTopWidth: StyleSheet.hairlineWidth, paddingTop: 5,
  },
  tab: { flex: 1, minHeight: 52, alignItems: 'center', justifyContent: 'center', gap: 3 },
  iconBadge: { width: 48, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
  selectedIcon: { backgroundColor: colors.soft },
  label: { color: colors.muted, fontSize: 11, fontWeight: '500', textAlign: 'center' },
  selectedLabel: { color: colors.primaryDark, fontWeight: '700' },
});
