import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useState } from 'react';
import type { ReactNode } from 'react';
import {
  ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView,
  StyleSheet, Text, TextInput, View,
} from 'react-native';
import type { StyleProp, TextInputProps, ViewStyle } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors, spacing, typography } from '../constants/theme';

export function Screen({ children, centered = false, underHeader = false, aboveTabs = false, refresh, refreshing = false, footer }: {
  children: ReactNode; centered?: boolean; underHeader?: boolean; aboveTabs?: boolean;
  refresh?: () => void; refreshing?: boolean; footer?: ReactNode;
}) {
  const edges = ['left', 'right', ...(!underHeader ? ['top'] as const : []), ...(!aboveTabs ? ['bottom'] as const : [])] as const;
  return (
    <SafeAreaView style={styles.screen} edges={edges}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={styles.fill}>
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={[styles.scroll, centered && styles.centered]}
          refreshControl={refresh && <RefreshControl colors={[colors.primary]} refreshing={refreshing} onRefresh={refresh} />}>
          <View style={styles.column}>{children}</View>
        </ScrollView>
        {footer && <View style={styles.footer}><View style={styles.column}>{footer}</View></View>}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

export function Heading({ children, large = false }: { children: ReactNode; large?: boolean }) {
  return <Text accessibilityRole="header" style={large ? styles.brand : styles.heading}>{children}</Text>;
}

export function Brand({ compact = false }: { compact?: boolean }) {
  return <View style={styles.brandLockup}>
    <View accessible={false} importantForAccessibility="no-hide-descendants" style={styles.brandTile}>
      <MaterialIcons name="eco" size={24} color={colors.surface} />
    </View>
    <Text style={compact ? styles.brandCompact : styles.brand}>FoodBridge</Text>
  </View>;
}

export function Copy({ children }: { children: ReactNode }) {
  return <Text style={styles.copy}>{children}</Text>;
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return <Text accessibilityRole="header" style={styles.sectionLabel}>{children}</Text>;
}

export function Tag({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'success' | 'error' }) {
  return <Text style={[styles.tag, tone === 'success' && styles.tagSuccess, tone === 'error' && styles.error]}>{children}</Text>;
}

export function Message({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'error' }) {
  return <Text accessibilityLiveRegion="polite" style={[styles.message, tone === 'error' && styles.error]}>{children}</Text>;
}

export function Busy({ label }: { label: string }) {
  return <View accessible accessibilityLabel={label} accessibilityState={{ busy: true }} style={styles.loading}>
    <ActivityIndicator color={colors.primary} /><Copy>{label}</Copy>
  </View>;
}

export function Button({ label, onPress, secondary = false, busy = false, disabled = false, accessibilityLabel, icon }: {
  label: string; onPress: () => void; secondary?: boolean; busy?: boolean; disabled?: boolean; accessibilityLabel?: string;
  icon?: keyof typeof MaterialIcons.glyphMap;
}) {
  return <Pressable
    accessibilityRole="button" accessibilityLabel={accessibilityLabel} accessibilityState={{ disabled: disabled || busy, busy }}
    disabled={disabled || busy} onPress={onPress}
    style={({ pressed }) => [styles.button, secondary && styles.secondary, (pressed || disabled || busy) && styles.dimmed]}
  >
    {busy && <ActivityIndicator color={secondary ? colors.primaryDark : colors.surface} />}
    {!busy && icon && <MaterialIcons accessible={false} name={icon} size={21} color={secondary ? colors.primaryDark : colors.surface} />}
    <Text style={[styles.buttonText, secondary && styles.secondaryText]}>{label}</Text>
  </Pressable>;
}

export function Field({ label, hideLabel = false, password = false, error, ...props }: TextInputProps & {
  label: string; hideLabel?: boolean; password?: boolean; error?: string;
}) {
  const [visible, setVisible] = useState(false);
  const [focused, setFocused] = useState(false);
  return <View style={styles.field}>
    {!hideLabel && <Text style={styles.label}>{label}</Text>}
    <View style={[styles.inputRow, focused && styles.focused, error && styles.invalid]}>
      <TextInput {...props} style={styles.input}
        accessibilityLabel={label} accessibilityHint={error}
        placeholderTextColor={colors.muted}
        secureTextEntry={password && !visible}
        autoComplete={password ? 'off' : props.autoComplete}
        importantForAutofill={password ? 'no' : props.importantForAutofill}
        onFocus={(event) => { setFocused(true); props.onFocus?.(event); }}
        onBlur={(event) => { setFocused(false); props.onBlur?.(event); }}
      />
      {password && <Pressable accessibilityRole="button" accessibilityLabel={visible ? 'Hide password' : 'Show password'}
        disabled={props.editable === false} onPress={() => setVisible(!visible)} style={styles.toggle}>
        <Text style={styles.secondaryText}>{visible ? 'Hide' : 'Show'}</Text>
      </Pressable>}
    </View>
    {error && <Text style={styles.errorText} accessibilityLiveRegion="polite">{error}</Text>}
  </View>;
}

export function Choice<T extends string>({ label, value, options, onChange, disabled }: {
  label: string; value: T | undefined; options: readonly { value: T; label: string }[]; onChange: (value: T) => void; disabled?: boolean;
}) {
  return <View style={styles.field}>
    <Text style={styles.label}>{label}</Text>
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.choices}>
      {options.map((option) => <Pressable key={option.value} accessibilityRole="radio"
        accessibilityState={{ checked: option.value === value, disabled }}
        disabled={disabled} onPress={() => onChange(option.value)}
        style={[styles.choice, option.value === value && styles.selected]}>
        <Text style={styles.secondaryText}>{option.label}</Text>
      </Pressable>)}
    </View>
  </View>;
}

export function Checks<T extends string>({ label, values, options, onChange, disabled }: {
  label: string; values: readonly T[]; options: readonly { value: T; label: string }[];
  onChange: (values: T[]) => void; disabled?: boolean;
}) {
  return <View style={styles.field}>
    <Text style={styles.label}>{label}</Text>
    <View style={styles.choices}>
      {options.map((option) => {
        const checked = values.includes(option.value);
        return <Pressable key={option.value} accessibilityRole="checkbox" accessibilityState={{ checked, disabled }}
          accessibilityLabel={option.label} disabled={disabled}
          onPress={() => onChange(checked ? values.filter((value) => value !== option.value) : [...values, option.value])}
          style={[styles.choice, checked && styles.selected]}>
          <Text style={styles.secondaryText}>{checked ? '✓ ' : ''}{option.label}</Text>
        </Pressable>;
      })}
    </View>
  </View>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  fill: { flex: 1 },
  scroll: { flexGrow: 1, paddingHorizontal: spacing.medium, paddingTop: spacing.large, paddingBottom: spacing.medium },
  centered: { justifyContent: 'center' },
  column: { width: '100%', maxWidth: 448, alignSelf: 'center', gap: spacing.medium },
  footer: { padding: spacing.medium, backgroundColor: colors.surface, borderTopWidth: 1, borderColor: colors.border },
  brandLockup: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 10 },
  brandTile: { width: 40, height: 40, borderRadius: 12, backgroundColor: colors.primary,
    alignItems: 'center', justifyContent: 'center' },
  brand: { ...typography.title, color: colors.primaryDark },
  brandCompact: { color: colors.text, fontSize: 20, fontWeight: '700' },
  heading: { fontSize: 28, lineHeight: 34, fontWeight: '700', color: colors.text },
  copy: { fontSize: 16, lineHeight: 23, color: colors.muted },
  sectionLabel: { fontSize: 14, lineHeight: 19, color: colors.muted, fontWeight: '600' },
  tag: { fontSize: 14, fontWeight: '600', alignSelf: 'flex-start', color: colors.muted, paddingVertical: 3,
    paddingHorizontal: 10, borderRadius: 999, backgroundColor: colors.background },
  tagSuccess: { color: colors.primaryDark, backgroundColor: colors.soft },
  card: { padding: spacing.medium, gap: spacing.small, backgroundColor: colors.surface, borderColor: colors.border, borderWidth: 1, borderRadius: 16 },
  message: { padding: spacing.medium, borderRadius: 12, color: colors.primaryDark, backgroundColor: colors.soft, fontSize: 15, lineHeight: 22 },
  error: { color: colors.danger, backgroundColor: colors.errorBackground },
  loading: { flexDirection: 'row', alignItems: 'center', gap: spacing.small, flexWrap: 'wrap' },
  button: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', minHeight: 48, gap: spacing.small, padding: 12, borderRadius: 12, backgroundColor: colors.primary },
  buttonText: { fontSize: 14, fontWeight: '600', color: colors.surface, textAlign: 'center', flexShrink: 1 },
  secondary: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.inputBorder },
  secondaryText: { fontSize: 14, color: colors.primaryDark, fontWeight: '600', textAlign: 'center' },
  dimmed: { opacity: 0.7 },
  field: { gap: 6 },
  label: { color: colors.text, fontSize: 14, fontWeight: '600' },
  inputRow: { flexDirection: 'row', alignItems: 'center', backgroundColor: colors.surface, borderColor: colors.inputBorder, borderWidth: 1, borderRadius: 12 },
  input: { flex: 1, minHeight: 48, fontSize: 16, color: colors.text, paddingHorizontal: 16 },
  focused: { borderColor: colors.primary },
  toggle: { alignItems: 'center', justifyContent: 'center', minWidth: 58, minHeight: 48, paddingHorizontal: 8 },
  invalid: { borderColor: colors.danger },
  errorText: { fontSize: 14, color: colors.danger },
  choices: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.small },
  choice: { flexGrow: 1, minHeight: 48, padding: 12, justifyContent: 'center', borderRadius: 10, borderWidth: 1, borderColor: colors.inputBorder },
  selected: { borderColor: colors.primary, backgroundColor: colors.soft },
});
