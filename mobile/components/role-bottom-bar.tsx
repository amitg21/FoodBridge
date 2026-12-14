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
          <TabIcon label={label} color={selected ? colors.primary : colors.muted} />
        </View>
        <Text style={[styles.label, selected && styles.selectedLabel]}>{label}</Text>
      </Pressable>;
    })}
  </View>;
}

function TabIcon({ label, color }: { label: TabLabel; color: string }) {
  const outline = { borderColor: color, borderWidth: 1.7 };
  const line = { backgroundColor: color };
  return <View style={styles.icon}>
    {label === 'Home' && <>
      <View style={[styles.roof, outline]} />
      <View style={[styles.house, outline]} />
    </>}
    {label === 'Donations' && <>
      <View style={[styles.bagHandle, outline]} />
      <View style={[styles.bag, outline]} />
    </>}
    {label === 'History' && <>
      <View style={[styles.clock, outline]} />
      <View style={[styles.clockHand, line]} />
      <View style={[styles.clockFoot, line]} />
    </>}
    {label === 'Browse' && <>
      <View style={[styles.searchGlass, outline]} />
      <View style={[styles.searchHandle, line]} />
    </>}
    {label === 'Pickups' && <>
      <View style={[styles.pickupBox, outline]} />
      <View style={[styles.pickupFold, line]} />
    </>}
    {label === 'Profile' && <>
      <View style={[styles.personHead, outline]} />
      <View style={[styles.personBody, outline]} />
    </>}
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
  icon: { width: 20, height: 20 },
  roof: { position: 'absolute', top: 2, left: 4, width: 12, height: 12, transform: [{ rotate: '45deg' }], borderRightWidth: 0, borderBottomWidth: 0 },
  house: { position: 'absolute', top: 8, left: 3, width: 14, height: 10, borderTopWidth: 0, borderBottomLeftRadius: 2, borderBottomRightRadius: 2 },
  bagHandle: { position: 'absolute', top: 1, left: 6, width: 8, height: 8, borderRadius: 4 },
  bag: { position: 'absolute', top: 6, left: 2, width: 16, height: 13, borderRadius: 3 },
  clock: { position: 'absolute', top: 1, left: 1, width: 18, height: 18, borderRadius: 9 },
  clockHand: { position: 'absolute', top: 5, left: 9, width: 2, height: 6, borderRadius: 1 },
  clockFoot: { position: 'absolute', top: 9, left: 9, width: 5, height: 2, borderRadius: 1 },
  searchGlass: { position: 'absolute', top: 1, left: 1, width: 14, height: 14, borderRadius: 7 },
  searchHandle: { position: 'absolute', top: 14, left: 12, width: 8, height: 2, borderRadius: 1, transform: [{ rotate: '45deg' }] },
  pickupBox: { position: 'absolute', top: 3, left: 2, width: 16, height: 14, borderRadius: 2 },
  pickupFold: { position: 'absolute', top: 4, left: 9, width: 2, height: 6, borderRadius: 1 },
  personHead: { position: 'absolute', top: 1, left: 6, width: 8, height: 8, borderRadius: 4 },
  personBody: { position: 'absolute', top: 11, left: 2, width: 16, height: 8, borderRadius: 4 },
});
