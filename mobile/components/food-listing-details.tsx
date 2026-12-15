import type { ReactNode } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';

import { colors, spacing } from '../constants/theme';
import type { FoodItem } from '../services/supply-demand-contracts';
import { displayLocalTime } from '../services/workflow-screen-policy';
import { Card, Copy, SectionLabel, Tag } from './form';
import { readable } from './workflow-fields';

export function FoodItemList({ items }: { items: readonly FoodItem[] }) {
  return <View style={styles.items}>
    {items.map((item, index) => <View key={`${index}/${item.name}`} style={styles.row}>
      <Text style={styles.name}>{item.name}</Text>
      {item.category && <Text style={styles.label}>{readable(item.category)}</Text>}
    </View>)}
  </View>;
}

export function DonationPhoto({ photo }: { photo: string }) {
  return <Image accessible accessibilityLabel="Donation food photo" resizeMode="contain"
    style={styles.photo} source={{ uri: `data:image/jpeg;base64,${photo}` }} />;
}

export function FoodListingDetails({ items, deadline, status, photo, children }: {
  items: readonly FoodItem[]; deadline: string; status?: string; photo?: string; children?: ReactNode;
}) {
  return <Card>
    {status && <Tag tone={status === 'Completed' || status === 'Available' ? 'success' : 'neutral'}>{status}</Tag>}
    {photo && <DonationPhoto photo={photo} />}
    {children}
    <View>
      <Text style={styles.caption}>Pickup by</Text>
      <Copy>{displayLocalTime(deadline)}</Copy>
    </View>
    <SectionLabel>Food items</SectionLabel>
    <FoodItemList items={items} />
  </Card>;
}

const styles = StyleSheet.create({
  photo: { width: '100%', aspectRatio: 16 / 10, borderRadius: 12, backgroundColor: colors.soft },
  items: { gap: spacing.small },
  row: { flexDirection: 'row', alignItems: 'flex-start', flexWrap: 'wrap', gap: spacing.small,
    paddingVertical: 5 },
  label: { color: colors.primaryDark, backgroundColor: colors.soft, borderRadius: 12, paddingHorizontal: 10,
    paddingVertical: 4, fontSize: 14, fontWeight: '600', alignSelf: 'flex-start' },
  name: { color: colors.text, fontSize: 17, fontWeight: '700', flexShrink: 1 },
  caption: { color: colors.text, fontSize: 14, fontWeight: '700' },
});
