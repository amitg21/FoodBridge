import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Busy, Button, Card, Checks, Copy, Field, Heading, Message, Screen, SectionLabel, Tag } from '../../../components/form';
import { useWorkflowAccess, useWorkflowDetail } from '../../../components/use-workflow';
import type { ScopedView } from '../../../components/use-workflow';
import { colors } from '../../../constants/theme';
import type { Membership, OrganisationContact } from '../../../services/auth-api';
import { authMessage, verificationLabels } from '../../../services/form-policy';
import { useSession } from '../../../services/session-provider';

function ProfileRow({ icon, title, caption, onPress, danger = false }: {
  icon: keyof typeof MaterialIcons.glyphMap; title: string; caption?: string; onPress: () => void; danger?: boolean;
}) {
  return <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
    <MaterialIcons name={icon} color={danger ? colors.danger : colors.primaryDark} size={22} accessible={false} />
    <View style={styles.rowText}>
      <Text style={[styles.label, danger && styles.danger]}>{title}</Text>
      {caption && <Copy>{caption}</Copy>}
    </View>
    <MaterialIcons name="chevron-right" size={22} color={danger ? colors.danger : colors.muted} accessible={false} />
  </Pressable>;
}

function OrganisationProfile({ membership, view }: { membership: Membership; view: ScopedView }) {
  const { api, session } = useSession();
  const router = useRouter();
  const { scope, supplyDemand, refresh, lookup } = view;
  const { organisation, membership_role } = membership;
  const donor = organisation.type === 'DONOR';
  const read = useCallback(() => session.authorized((access) => api.organisationContact(access, organisation.id)),
    [api, organisation.id, session]);
  const placesRead = useCallback(() => donor ? supplyDemand.locations.list(scope, { limit: 1 }, true) : Promise.resolve(null),
    [donor, scope, supplyDemand]);
  const details = useWorkflowDetail(view, 'organisation-contact', read, false);
  const places = useWorkflowDetail(view, 'organisation-location-count', placesRead);
  const [draft, setDraft] = useState<OrganisationContact>();
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);
  const contact = lookup.fresh && !details.readOnly ? details.data : null;
  const canEdit = membership_role === 'OWNER' && !!contact;

  async function save() {
    const current = view.ticket();
    if (!draft || !canEdit || sending.current || !current()) return;
    const phone = draft.phone?.trim().replace(/[\s()-]/g, '') || null;
    if ((phone && !/^\+[1-9][0-9]{7,14}$/.test(phone)) || (draft.share_phone && !phone)) {
      setNotice('Enter a phone number with its country code, such as +91.');
      return;
    }
    sending.current = true;
    setBusy(true);
    setNotice('');
    try {
      await session.authorized((access) => {
        if (!current()) throw new Error('The profile changed.');
        return api.saveOrganisationContact(access, organisation.id, { name: draft.name?.trim() || null,
          email: draft.email?.trim() || null, phone, share_phone: draft.share_phone });
      });
      if (current()) { setDraft(undefined); void refresh(); }
    } catch (error) {
      if (current()) setNotice(authMessage(error));
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  const status = organisation.verification_status;
  const contactError = lookup.error || details.error?.message;
  const count = places.data?.total;
  return <>
    {(!donor || status !== 'PENDING') && <Tag tone={status === 'VERIFIED' ? 'success' : 'neutral'}>
      {status === 'VERIFIED' ? 'Verified organisation' : verificationLabels[status].title}
    </Tag>}
    <Copy>{organisation.name} · {donor ? 'Donor' : 'Recipient'}</Copy>
    <Card>
      <View style={styles.cardHeading}>
        <Text style={styles.label}>Contact details</Text>
        {canEdit && !draft && <Pressable style={styles.edit} accessibilityRole="button" onPress={() => {
          if (contact) setDraft(contact);
          setNotice('');
        }}><Text style={styles.editText}>Edit</Text></Pressable>}
      </View>
      {contactError ? <Message tone="error">{contactError}</Message> : !contact && <Busy label="Loading contact details" />}
      {draft && canEdit ? <>
        <Field label="Name" value={draft.name ?? ''} maxLength={160} editable={!busy}
          onChangeText={(name) => setDraft({ ...draft, name })} />
        <Field label="Phone number" value={draft.phone ?? ''} maxLength={24} keyboardType="phone-pad" editable={!busy}
          onChangeText={(phone) => setDraft({ ...draft, phone })} />
        <Field label="Email address" value={draft.email ?? ''} maxLength={254} keyboardType="email-address"
          autoCapitalize="none" autoCorrect={false} editable={!busy} onChangeText={(email) => setDraft({ ...draft, email })} />
        <Checks label="Pickup phone sharing" values={draft.share_phone ? ['phone'] : []} disabled={busy}
          options={[{ value: 'phone', label: 'Share phone with the assigned pickup partner' }]}
          onChange={(enabled) => setDraft({ ...draft, share_phone: enabled.length > 0 })} />
        {notice && <Message tone="error">{notice}</Message>}
        <View style={styles.actions}>
          <Button label="Cancel" secondary disabled={busy} onPress={() => { setDraft(undefined); setNotice(''); }} />
          <Button label="Save changes" busy={busy} onPress={() => void save()} />
        </View>
      </> : contact && <>
        <ContactValue label="Name" value={contact.name} />
        <ContactValue label="Phone number" value={contact.phone} />
        <ContactValue label="Email address" value={contact.email} last />
        {contact.share_phone && <Copy>Phone sharing is on for active pickups.</Copy>}
      </>}
    </Card>
    <SectionLabel>{donor ? 'Locations' : 'Location'}</SectionLabel>
    <ProfileRow icon="place" title="Primary location" caption={contact?.primary_location_label ?? 'Set or change your location'}
      onPress={() => router.push('/primary-location')} />
    {donor && <ProfileRow icon="storefront" title="Pickup locations"
      caption={count === undefined ? 'Manage saved pickup places' : `${count} saved pickup ${count === 1 ? 'place' : 'places'}`}
      onPress={() => router.push('/locations')} />}
    {contactError && <Button label="Try again" secondary onPress={() => void refresh()} />}
  </>;
}

function ContactValue({ label, value, last = false }: { label: string; value: string | null; last?: boolean }) {
  return <View style={[styles.contactValue, !last && styles.divider]}>
    <Copy>{label}</Copy><Text style={styles.label}>{value ?? 'Not added'}</Text>
  </View>;
}

export default function ProfileScreen() {
  const router = useRouter();
  const { state, session } = useSession();
  const view = useWorkflowAccess();
  if (state.status !== 'signed-in') return null;
  const membership = view.scope && view.supplyDemand.scope.membership().value;
  return <Screen aboveTabs>
    <Heading>Profile</Heading>
    {membership && view.scope ? <OrganisationProfile key={view.scope.epoch} membership={membership} view={{ ...view, scope: view.scope }} /> :
      view.lookup.error ? <>
        <Message tone="error">{view.lookup.error}</Message>
        <Button label="Try again" secondary onPress={() => void view.refresh()} />
      </> : view.lookup.checked ? <Button label="Set up your profile" onPress={() => router.push('/manage-organisation')} /> :
        <Busy label="Loading profile" />}
    <ProfileRow icon="logout" title="Sign out" danger onPress={() => void session.logout()} />
  </Screen>;
}

const styles = StyleSheet.create({
  row: { borderRadius: 16, padding: 14, minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: 12,
    borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  pressed: { backgroundColor: colors.soft }, rowText: { flex: 1, gap: 2 },
  label: { color: colors.text, fontSize: 16, fontWeight: '600' }, danger: { color: colors.danger },
  cardHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, minHeight: 40 },
  edit: { minHeight: 48, minWidth: 48, justifyContent: 'center', alignItems: 'center' },
  editText: { color: colors.primaryDark, fontSize: 14, fontWeight: '600' },
  contactValue: { paddingVertical: 8, paddingBottom: 12, gap: 2 },
  divider: { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border },
  actions: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'flex-end', gap: 8 },
});
