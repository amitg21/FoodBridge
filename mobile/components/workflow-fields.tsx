import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { Button, Choice, Message } from './form';
import { spacing } from '../constants/theme';
import { dismissAndroidPicker, openAndroidPicker } from '../services/android-date-time-picker';
import type { PickerMode } from '../services/android-date-time-picker';
import { displayLocalTime, localSelectionStatus, pickerSelection, seedForSelection } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';

const labels: Record<string, string> = {
  COOKED_VEG: 'Cooked vegetarian', COOKED_NON_VEG: 'Cooked non-vegetarian',
  GLUTEN_CEREALS: 'Gluten-containing cereals', HOT_CONTROLLED: 'Hot controlled',
};

export function readable(code: string) {
  const words = code.toLowerCase().replaceAll('_', ' ');
  return labels[code] ?? words.charAt(0).toUpperCase() + words.slice(1);
}

export function choices<T extends string>(values: readonly T[]) {
  return values.map((value) => ({ value, label: readable(value) }));
}

export function DateTimeField({ label, selection, original, onChange, disabled, ticket, action }: {
  label: string; selection?: LocalSelection; original?: string; onChange: (value: LocalSelection) => void;
  disabled: boolean; ticket: () => () => boolean; action?: string;
}) {
  const current = useRef<{ mode: PickerMode } | null>(null);
  const [failure, setFailure] = useState(false);
  const [busy, setBusy] = useState(false);
  const status = useMemo(() => selection ? localSelectionStatus(selection) : undefined, [selection]);
  const value = selection ? status?.value : original;

  const dismiss = useCallback(() => {
    const pending = current.current;
    current.current = null;
    if (pending) void dismissAndroidPicker(pending.mode).catch(() => undefined);
  }, []);
  useFocusEffect(useCallback(() => {
    setBusy(false);
    return dismiss;
  }, [dismiss]));
  useEffect(() => {
    if (disabled) dismiss();
  }, [disabled, dismiss]);

  async function select() {
    if (current.current || disabled) return;
    const stillHere = ticket();
    if (!stillHere()) return;
    const pending = { mode: 'date' as PickerMode };
    current.current = pending;
    setFailure(false);
    setBusy(true);
    try {
      const seed = seedForSelection(selection, original);
      const day = await openAndroidPicker('date', seed);
      if (day === undefined || current.current !== pending || !stillHere()) return;
      pending.mode = 'time';
      const time = await openAndroidPicker('time', seed);
      if (time !== undefined && current.current === pending && stillHere()) onChange(pickerSelection(day, time));
    } catch {
      if (current.current === pending && stillHere()) setFailure(true);
    } finally {
      if (current.current === pending) current.current = null;
      if (!current.current) setBusy(false);
    }
  }

  return <View style={styles.field}>
    <Button label={value ? `${label}\n${displayLocalTime(value)}` : action ?? label}
      accessibilityLabel={value ? `${label}, ${displayLocalTime(value)}, change date and time` : `${label}, choose date and time`}
      secondary disabled={disabled} busy={busy && !disabled} onPress={() => void select()} />
    {selection && status && status.offsets.length > 1 && <Choice label="This time occurs twice. Choose which one."
      value={selection.offset} options={status.offsets.map((offset) => ({ value: offset, label: `UTC${offset}` }))}
      onChange={(offset) => { if (ticket()()) onChange({ ...selection, offset }); }} disabled={disabled} />}
    {status?.offsets.length === 0 && <Message tone="error">That local time is skipped. Choose another time.</Message>}
    {failure && <Message tone="error">The date or time picker could not open. Try again in Expo Go.</Message>}
  </View>;
}

const styles = StyleSheet.create({ field: { gap: spacing.small } });
