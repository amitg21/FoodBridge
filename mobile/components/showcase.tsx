import { useState } from 'react';
import type { ReactNode } from 'react';
import { FlatList, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors } from '../constants/theme';
import { Brand, Button, Copy, Heading } from './form';

export function DemoHeading({ title }: { title: string }) {
  return <View style={styles.header}>
    <Brand compact />
    <Heading>{title}</Heading>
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
      <Text accessible={false} importantForAccessibility="no" style={styles.brand}>⌄</Text>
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

export function ListingRow({ title, children, onPress }: { title: string; children: ReactNode; onPress: () => void }) {
  return <Pressable accessibilityRole="button" onPress={onPress}
    style={({ pressed }) => [styles.row, pressed && styles.rowPressed]}>
    <Text style={styles.title}>{title}</Text>
    <Copy>{children}</Copy>
  </Pressable>;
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
  list: { width: '100%', maxWidth: 548, alignSelf: 'center', padding: 20 },
  row: { minHeight: 48, padding: 14, marginBottom: 8, gap: 3, borderWidth: 1,
    borderRadius: 14, borderColor: colors.border, backgroundColor: colors.surface },
  rowPressed: { backgroundColor: colors.soft, borderColor: colors.primary },
  title: { color: colors.text, fontSize: 18, fontWeight: '700' },
  footer: { paddingTop: 12 },
  select: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 48,
    borderWidth: 1, borderRadius: 12, borderColor: colors.inputBorder, backgroundColor: colors.surface, gap: 8, padding: 10 },
  selectText: { flex: 1, gap: 2 },
  overlay: { flex: 1, justifyContent: 'center', backgroundColor: '#0007', padding: 24 },
  sheet: { backgroundColor: colors.surface, borderRadius: 16, padding: 16, maxHeight: '85%', gap: 10 },
  option: { minHeight: 48, justifyContent: 'center', paddingVertical: 8 },
});
