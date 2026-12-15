import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { FlatList, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors } from '../constants/theme';
import { Button, Copy, Heading, Tag } from './form';

export function DemoHeading({ title, subtitle }: { title: string; subtitle?: string }) {
  return <View style={styles.header}>
    <Heading>{title}</Heading>
    {subtitle && <Copy>{subtitle}</Copy>}
  </View>;
}

export function FilterChips<T extends string>({ label, value, options, onChange, disabled }: {
  label: string; value: T; options: readonly { value: T; label: string }[];
  onChange: (value: T) => void; disabled?: boolean;
}) {
  return <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.chips}>
    {options.map((option) => {
      const checked = value === option.value;
      return <Pressable key={option.value} accessibilityRole="radio" accessibilityState={{ checked, disabled }}
        style={[styles.chip, checked && styles.activeChip]} disabled={disabled} onPress={() => onChange(option.value)}>
        <Text style={checked ? styles.brand : styles.filterLabel}>{option.label}</Text>
      </Pressable>;
    })}
  </View>;
}

export function Dropdown<T extends string>({ label, value, options, disabled, onChange }: {
  label: string; value?: T; options: readonly { value: T; label: string }[]; disabled?: boolean;
  onChange: (value: T) => void;
}) {
  const [visible, setVisible] = useState(false);
  const shown = options.find((option) => option.value === value)?.label;

  return <>
    <Pressable style={styles.select} disabled={disabled} accessibilityRole="button"
      accessibilityLabel={shown ? `${label}, ${shown}` : label}
      accessibilityState={{ expanded: visible && !disabled, disabled }} onPress={() => setVisible(true)}>
      <View style={styles.selectText}>
        <Text style={styles.filterLabel}>{label}</Text>
        {shown && <Text style={styles.label}>{shown}</Text>}
      </View>
      <MaterialIcons accessible={false} importantForAccessibility="no" name="expand-more" size={23} color={colors.primaryDark} />
    </Pressable>
    <Modal visible={visible && !disabled} transparent animationType="fade" onRequestClose={() => setVisible(false)}>
      <View style={styles.overlay}>
        <View style={styles.sheet} accessibilityViewIsModal>
          <Heading>{label}</Heading>
          <FlatList data={options} keyExtractor={(option) => option.value} renderItem={({ item }) =>
            <Pressable accessibilityRole="radio" accessibilityState={{ checked: item.value === value }}
              style={styles.option} onPress={() => { onChange(item.value); setVisible(false); }}>
              <Text style={item.value === value ? styles.brand : styles.label}>{item.label}</Text>
            </Pressable>} />
          <Button label="Close" secondary onPress={() => setVisible(false)} />
        </View>
      </View>
    </Modal>
  </>;
}

export function ListingRow({ title, children, onPress, badge, action }: {
  title: string; children: ReactNode; onPress: () => void; badge?: string; action?: ReactNode;
}) {
  return <View style={styles.row}>
    <Pressable accessibilityRole="button" onPress={onPress}
      style={({ pressed }) => [styles.rowBody, pressed && styles.rowPressed]}>
    <View style={styles.rowHeading}>
      <Text style={styles.title}>{title}</Text>
      {badge && <Tag tone={badge === 'Completed' || badge === 'Available' ? 'success' : 'neutral'}>{badge}</Tag>}
    </View>
    <Copy>{children}</Copy>
    </Pressable>
    {action && <View style={styles.rowAction}>{action}</View>}
  </View>;
}

export function ShowcaseList<T extends { id: string }>({ items, header, footer, aboveTabs = true, refreshing, refresh, row }: {
  items: readonly T[]; header: ReactNode; footer?: ReactNode; aboveTabs?: boolean; refreshing: boolean;
  refresh: () => void; row: (item: T) => ReactNode;
}) {
  return <SafeAreaView style={styles.screen} edges={aboveTabs ? ['top', 'left', 'right'] : undefined}>
    <FlatList data={items} keyExtractor={(item) => item.id} renderItem={({ item }) => row(item)}
      contentContainerStyle={styles.list} ListHeaderComponent={<View style={styles.header}>{header}</View>}
      ListFooterComponent={footer ? <View style={styles.footer}>{footer}</View> : undefined}
      onRefresh={refresh} refreshing={refreshing} />
  </SafeAreaView>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  header: { gap: 8, paddingBottom: 10 },
  brand: { color: colors.primaryDark, fontWeight: '700', fontSize: 15 },
  filterLabel: { color: colors.muted, fontWeight: '600', fontSize: 14 },
  label: { color: colors.text, fontWeight: '600', fontSize: 15 },
  list: { width: '100%', maxWidth: 448, alignSelf: 'center', paddingHorizontal: 16, paddingTop: 24, paddingBottom: 16 },
  row: { minHeight: 48, marginBottom: 8, borderWidth: 1, overflow: 'hidden',
    borderRadius: 16, borderColor: colors.border, backgroundColor: colors.surface },
  rowBody: { padding: 14, gap: 3, minHeight: 48 },
  rowAction: { paddingHorizontal: 14, paddingBottom: 14 },
  rowPressed: { backgroundColor: colors.soft, borderColor: colors.primary },
  rowHeading: { flexDirection: 'row', alignItems: 'flex-start', gap: 8, flexWrap: 'wrap', justifyContent: 'space-between' },
  title: { color: colors.text, fontSize: 16, fontWeight: '600', flexShrink: 1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { minHeight: 48, justifyContent: 'center', borderRadius: 999, paddingHorizontal: 14,
    borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  activeChip: { backgroundColor: colors.soft, borderColor: colors.primary },
  footer: { paddingTop: 12 },
  select: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 48,
    borderWidth: 1, borderRadius: 12, borderColor: colors.inputBorder, backgroundColor: colors.surface, gap: 8, padding: 10 },
  selectText: { flex: 1, gap: 2 },
  overlay: { flex: 1, justifyContent: 'center', backgroundColor: '#0007', padding: 24 },
  sheet: { backgroundColor: colors.surface, borderRadius: 16, padding: 16, maxHeight: '85%', gap: 10 },
  option: { minHeight: 48, justifyContent: 'center', paddingVertical: 8 },
});
