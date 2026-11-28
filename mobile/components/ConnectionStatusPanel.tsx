import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, spacing } from '../constants/theme';
import { checkConnection, type ConnectionStatus } from '../services/api';

const backendLabels: Record<ConnectionStatus['backend'], string> = {
  connected: 'Connected',
  unreachable: 'Unreachable',
  unconfigured: 'API URL required',
  'unexpected-response': 'Unexpected response',
};

const databaseLabels: Record<ConnectionStatus['database'], string> = {
  ready: 'Ready',
  unavailable: 'Unavailable',
  unknown: 'Could not verify',
  unchecked: 'Not checked',
};

export function ConnectionStatusPanel() {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<ConnectionStatus | null>(null);

  useEffect(() => {
    let active = true;
    void checkConnection(process.env.EXPO_PUBLIC_API_BASE_URL).then((status) => {
      if (active) setResult(status);
    });
    return () => {
      active = false;
    };
  }, [attempt]);

  const loading = result === null;

  return (
    <View style={styles.panel}>
      <Text accessibilityRole="header" style={styles.heading}>Development connection</Text>
      <View accessible accessibilityLiveRegion="polite">
        <Text style={styles.status}>Backend: {result ? backendLabels[result.backend] : 'Checking…'}</Text>
        <Text style={styles.status}>Database: {result ? databaseLabels[result.database] : 'Waiting…'}</Text>
        {result?.backend === 'unreachable' && (
          <Text style={styles.status}>Check that FastAPI is running and the phone can reach it.</Text>
        )}
        {result?.backend === 'unconfigured' && (
          <Text style={styles.status}>Set EXPO_PUBLIC_API_BASE_URL in mobile/.env.local and restart Expo.</Text>
        )}
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Retry connection check"
        disabled={loading}
        onPress={() => {
          setResult(null);
          setAttempt((previous) => previous + 1);
        }}
        style={({ pressed }) => [styles.button, (pressed || loading) && styles.buttonDimmed]}
      >
        <Text style={styles.buttonText}>{loading ? 'Checking…' : 'Retry'}</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  panel: {
    marginTop: spacing.large,
    padding: spacing.medium,
    borderWidth: 1,
    borderColor: colors.primary,
    borderRadius: 12,
    gap: spacing.small,
  },
  heading: {
    color: colors.primary,
    fontSize: 17,
    fontWeight: '700',
  },
  status: {
    color: colors.text,
    fontSize: 15,
    marginVertical: 2,
  },
  button: {
    alignSelf: 'flex-start',
    justifyContent: 'center',
    minHeight: 48,
    paddingHorizontal: spacing.medium,
    borderRadius: 8,
    backgroundColor: colors.primary,
  },
  buttonDimmed: {
    opacity: 0.75,
  },
  buttonText: {
    fontWeight: '700',
    color: colors.background,
  },
});
