import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ConnectionStatusPanel } from '../components/ConnectionStatusPanel';
import { colors, spacing, typography } from '../constants/theme';

export default function WelcomeScreen() {
  return (
    <SafeAreaView style={styles.screen}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.hero}>
          <View style={styles.accent} />
          <Text accessibilityRole="header" style={styles.title}>
            FoodBridge
          </Text>
          <Text style={styles.tagline}>Bridging surplus and need.</Text>
          {__DEV__ && <ConnectionStatusPanel />}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: colors.background,
  },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: spacing.large,
    paddingVertical: spacing.extraLarge,
  },
  hero: {
    alignSelf: 'center',
    width: '100%',
    maxWidth: 480,
  },
  accent: {
    width: 44,
    height: 4,
    borderRadius: 2,
    backgroundColor: colors.primary,
    marginBottom: spacing.large,
  },
  title: {
    ...typography.title,
    color: colors.primary,
    marginBottom: spacing.small,
  },
  tagline: {
    ...typography.body,
    color: colors.text,
  },
});
