import { useLocalSearchParams, useRouter } from 'expo-router';
import { useRef, useState } from 'react';

import { ConnectionStatusPanel } from '../../components/ConnectionStatusPanel';
import { Button, Card, Copy, Field, Heading, Message, Screen } from '../../components/form';
import { authMessage, credentialsFields } from '../../services/form-policy';
import { useSession } from '../../services/session-provider';

export default function LoginScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ registered?: string }>();
  const { session, state } = useSession();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const fields = credentialsFields(email, password, false);

  async function submit() {
    if (inFlight.current) return;
    setSubmitted(true);
    setError('');
    if (fields.email || fields.password) return;
    inFlight.current = true;
    setBusy(true);
    try {
      await session.login({ email: email.trim(), password });
      setPassword('');
    } catch (failure) {
      setError(authMessage(failure));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return <Screen centered>
    <Heading large>FoodBridge</Heading>
    <Copy>Bridging surplus and need.</Copy>
    <Card>
      <Heading>Sign in</Heading>
      {params.registered === '1' && <Message>Account created. Sign in to continue.</Message>}
      {state.status === 'signed-out' && state.notice && <Message>{state.notice}</Message>}
      {error ? <Message tone="error">{error}</Message> : null}
      <Field label="Email" value={email} onChangeText={setEmail} editable={!busy} autoCapitalize="none"
        autoCorrect={false} keyboardType="email-address" autoComplete="email" maxLength={320}
        error={submitted ? fields.email : undefined} />
      <Field label="Password" value={password} onChangeText={setPassword} editable={!busy} password
        autoCapitalize="none" autoCorrect={false} returnKeyType="go"
        onSubmitEditing={() => void submit()} error={submitted ? fields.password : undefined} />
      <Button label={busy ? 'Signing in…' : 'Sign in'} busy={busy} onPress={() => void submit()} />
      <Button label="Create an account" secondary disabled={busy} onPress={() => router.push('/register')} />
    </Card>
    {__DEV__ && <ConnectionStatusPanel />}
  </Screen>;
}
