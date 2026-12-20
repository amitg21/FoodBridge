import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';

import { Brand, Button, Choice, Copy, Field, Heading, Message, Screen } from '../../components/form';
import { authMessage, credentialsFields } from '../../services/form-policy';
import type { OrganisationType } from '../../services/auth-api';
import { useSession } from '../../services/session-provider';

const roles = [{ label: 'Donor', value: 'DONOR' }, { label: 'Recipient', value: 'RECIPIENT' }] as const;

export default function RegistrationScreen() {
  const router = useRouter();
  const { api } = useSession();
  const [role, setRole] = useState<OrganisationType>('DONOR');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const fields = credentialsFields(email, password, true);
  const organisationName = name.trim();
  const nameError = !organisationName || Array.from(organisationName).length > 120 ||
    /[\p{Cc}\p{Cs}]/u.test(organisationName) ? 'Enter an organisation name with 1-120 characters.' : undefined;

  async function submit() {
    if (inFlight.current) return;
    setSubmitted(true);
    setError('');
    if (fields.email || fields.password || nameError) return;
    inFlight.current = true;
    setBusy(true);
    try {
      await api.register({ display_name: organisationName, email: email.trim(), password, role });
      setPassword('');
      router.dismissTo({ pathname: '/login', params: { registered: '1' } });
    } catch (failure) {
      setError(authMessage(failure));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return <Screen>
    <Brand compact />
    <Heading>Create an account</Heading>
    <Copy>Choose your role and enter your account details.</Copy>
    <Choice label="Account role" value={role} options={roles} onChange={setRole} disabled={busy} />
    <Field label="Organisation name" value={name} onChangeText={setName} editable={!busy} maxLength={128}
      error={submitted ? nameError : undefined} />
    <Field label="Email" placeholder="you@example.com" value={email} onChangeText={setEmail} editable={!busy} autoCapitalize="none"
      autoCorrect={false} autoComplete="email" keyboardType="email-address" maxLength={320}
      error={submitted ? fields.email : undefined} />
    <Field label="Password" placeholder="Create a password" value={password} onChangeText={setPassword} editable={!busy} password
      autoCapitalize="none" autoCorrect={false} returnKeyType="go"
      onSubmitEditing={() => void submit()} error={submitted ? fields.password : undefined} />
    {!(submitted && fields.password) && <Copy>Use at least 8 characters.</Copy>}
    {error ? <Message tone="error">{error}</Message> : null}
    <Button label={busy ? 'Creating account…' : 'Create account'} busy={busy} onPress={() => void submit()} />
    <Button label="Back to sign in" secondary disabled={busy} onPress={() => router.dismissTo('/login')} />
  </Screen>;
}
