import { Platform, TurboModuleRegistry } from 'react-native';
import type { TurboModule } from 'react-native';

export type PickerMode = 'date' | 'time';
type PickerResult = { action: string; timestamp?: number; utcOffset?: number };
interface NativePicker extends TurboModule {
  open(options: { value: number; display: 'default'; timeZoneName: 'UTC' }): Promise<PickerResult>;
  dismiss(): Promise<boolean>;
}

const modules = {
  date: { name: 'RNCDatePicker', selected: 'dateSetAction' },
  time: { name: 'RNCTimePicker', selected: 'timeSetAction' },
} as const;

function nativePicker(mode: PickerMode) {
  if (Platform.OS !== 'android') return null;
  return TurboModuleRegistry.get<NativePicker>(modules[mode].name);
}

export async function openAndroidPicker(mode: PickerMode, value: number) {
  // Expo Go SDK 58 includes the community picker. Use its Android module rather than adding a JS wrapper.
  const picker = nativePicker(mode);
  if (!picker) throw new Error('The native picker is unavailable.');
  // The dialog uses a neutral calendar so Android cannot silently normalize a skipped device-local time.
  // The selected wall time is resolved in the device zone before it reaches the API.
  const result = await picker.open({ value, display: 'default', timeZoneName: 'UTC' });
  if (result.action === 'dismissedAction') return undefined;
  if (result.action !== modules[mode].selected || typeof result.timestamp !== 'number' ||
      !Number.isFinite(result.timestamp) || result.utcOffset !== 0) throw new Error('Invalid native selection.');
  return result.timestamp;
}

export async function dismissAndroidPicker(mode: PickerMode) {
  await nativePicker(mode)?.dismiss();
}
