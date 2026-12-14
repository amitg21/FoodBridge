import { useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { FlatList, Keyboard, KeyboardAvoidingView, Modal, Platform, Pressable, StyleSheet, Text, View } from 'react-native';

import { colors } from '../constants/theme';
import { ApiError } from '../services/api';
import { locationOptions, needsLocationPage } from '../services/location-picker-policy';
import { supplyDemandError } from '../services/supply-demand-errors';
import { Busy, Button, Card, Copy, Field, Heading, Message, Screen } from './form';
import { PickupLocationPicker } from './geography-fields';
import type { FixtureSelection } from '../services/geography-contracts';
import { useWorkflowAccess, useWorkflowPages } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { mutationPending, useMutationState, WorkflowMutation } from './workflow-mutation';
import { contractText } from '../services/supply-demand-contracts';
import type { LocationChoice } from '../services/supply-demand-contracts';
import { routeRecordId } from '../services/workflow-screen-policy';

export function LocationPicker({ view, selected, onSelect, onReady, disabled, keepOriginal, title = 'Owned locations' }: {
  view: ScopedView; selected: string; onSelect: (id: string) => void; onReady: (ready: boolean) => void;
  disabled: boolean; keepOriginal?: string; title?: string;
}) {
  const [adding, setAdding] = useState(false);
  const [visible, setVisible] = useState(false);
  const [search, setSearch] = useState('');
  const [previous, setPrevious] = useState<LocationChoice>();
  const [mapping, setMapping] = useState<{ id: string; mapped: boolean; primary: boolean }>();
  const { snapshot, more, reload } = useLocations(view, true);
  const { lookup } = view;
  const items = snapshot?.items ?? [];
  const fresh = lookup.fresh && snapshot?.readOnly === false;
  const chosen = items.find(({ id }) => id === selected);
  const shown = chosen?.label ?? (snapshot?.error?.action !== 'refresh-access' && previous?.id === selected ? previous?.label : undefined)
    ?? (selected === keepOriginal ? 'Current location' : 'Choose a location');
  const options = visible ? locationOptions(items, search) : [];
  const nextPage = snapshot?.nextOffset;
  const findMore = fresh && nextPage != null && needsLocationPage(items, selected, visible ? search : '', options.length);
  const valid = fresh && !!selected && (!!chosen || selected === keepOriginal);
  const loading = !snapshot || ['loading', 'refreshing', 'loading-more'].includes(snapshot.status);
  const loadError = lookup.error || snapshot?.error?.message;
  const locked = disabled || !lookup.fresh || adding;

  useEffect(() => { onReady(valid); }, [onReady, valid]);
  useEffect(() => {
    if (!selected || !lookup.fresh) return;
    let live = true;
    void view.supplyDemand.locations.geography(view.scope, selected).then((place) => {
      if (live) setMapping({ id: selected, mapped: !!place.fixture && 'source' in place.fixture && place.fixture.source === 'real', primary: place.is_primary });
    }, () => { if (live) setMapping(undefined); });
    return () => { live = false; };
  }, [selected, lookup.fresh, lookup.version, view.supplyDemand, view.scope]);
  useEffect(() => {
    if (findMore) void more();
  }, [findMore, more, nextPage]);

  function close() {
    Keyboard.dismiss();
    setVisible(false);
    setSearch('');
  }

  return <>
    <View style={styles.field}>
      <Text style={styles.label}>{title}</Text>
      <Pressable style={styles.select} accessibilityRole="button" accessibilityLabel={title + ', ' + shown}
        accessibilityHint="Opens saved locations" accessibilityState={{ expanded: visible, disabled: locked }}
        disabled={locked} onPress={() => {
          if (!view.ticket()()) return;
          if (chosen && fresh) setPrevious(chosen);
          void reload();
          setVisible(true);
        }}>
        <Text numberOfLines={1} style={styles.value}>{shown}</Text>
        <Text accessible={false} style={styles.accent}>{'\u2304'}</Text>
      </Pressable>
      {!visible && snapshot?.error && <Message tone="error">{snapshot.error.message}</Message>}
      {mapping?.id === selected && lookup.fresh && <Copy>{mapping.primary ? 'Primary location' :
        mapping.mapped ? 'Mapped pickup location' : 'Unmapped. Listings at this pickup location won’t appear in geographic discovery.'}</Copy>}
    </View>
    <Modal visible={visible} transparent animationType="fade" onRequestClose={close}>
      <KeyboardAvoidingView style={styles.overlay} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={styles.sheet} accessibilityViewIsModal>
          <View style={styles.actions}>
            <Heading>{title}</Heading>
            <TextAction label="Close" onPress={close} />
          </View>
          <Field label="Search saved locations" value={search} onChangeText={setSearch} maxLength={120}
            autoCorrect={false} autoCapitalize="none" />
          {loadError ? <>
            <Message tone="error">{loadError}</Message>
            <TextAction label="Retry locations" onPress={() => {
              if (lookup.fresh) void reload();
              else void view.refresh();
            }} />
          </> : loading || !lookup.fresh || findMore ? <Busy label="Loading saved locations." /> : null}
          <FlatList data={options} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" style={styles.options}
            accessibilityRole="radiogroup" keyExtractor={({ id }) => id}
            renderItem={({ item }) => {
              const checked = item.id === selected;
              const unavailable = disabled || !fresh;
              return <Pressable style={[styles.option, checked && styles.checked]} disabled={unavailable}
                accessibilityRole="radio" accessibilityState={{ checked, disabled: unavailable }}
                accessibilityLabel={item.disambiguator ? item.label + ', ID ' + item.disambiguator : item.label}
                onPress={() => {
                  if (!view.ticket()()) return;
                  setPrevious(item);
                  onSelect(item.id);
                  close();
                }}>
                <Text style={checked ? styles.accent : styles.label}>{item.label}</Text>
                {item.disambiguator && <Copy>{item.disambiguator}</Copy>}
              </Pressable>;
            }}
            ListEmptyComponent={fresh && !findMore ? <Copy>
              {search.trim() ? 'No matching locations.' : 'No saved locations yet.'}
            </Copy> : undefined}
            ListFooterComponent={fresh && nextPage != null && !findMore ? <TextAction
              label="Load more locations" onPress={() => { if (view.ticket()()) void more(); }} /> : undefined} />
          {view.access.canCreateLocation && <TextAction label="Add new location" disabled={disabled}
            onPress={() => {
              if (!view.ticket()()) return;
              close();
              setAdding(true);
            }} />}
        </View>
      </KeyboardAvoidingView>
    </Modal>
    {adding && <TextAction label="Cancel adding location" onPress={() => setAdding(false)} />}
    <LocationMutation view={view} showForm={adding} disabled={disabled} completed={(id) => {
      onSelect(id);
      setAdding(false);
      void reload();
    }} />
  </>;
}

function useLocations(view: ScopedView, realOnly = false) {
  const { scope, supplyDemand } = view;
  const read = useCallback((limit: number, offset: number) => supplyDemand.locations.list(scope, { limit, offset }, realOnly),
    [supplyDemand, scope, realOnly]);
  return useWorkflowPages(view, realOnly ? 'real-locations' : 'locations', read);
}

function LocationList({ view }: { view: ScopedView }) {
  const { lookup, refresh, scope, supplyDemand } = view;
  const { snapshot, more } = useLocations(view);
  const [edit, setEdit] = useState<LocationChoice>();
  const [selection, setSelection] = useState<FixtureSelection | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const items = snapshot?.items ?? [];
  const fresh = lookup.fresh && snapshot?.readOnly === false;
  async function mapLocation() {
    if (!edit || !selection || saving) return;
    const current = view.ticket();
    if (!current()) return;
    setSaving(true);
    setError('');
    try {
      await supplyDemand.locations.mapExisting(scope, edit.id, selection);
      if (current()) { setEdit(undefined); setSelection(null); }
    } catch (failure) {
      if (current()) setError(failure instanceof ApiError && failure.code === 'PRIMARY_LOCATION_REVIEW_REQUIRED' ?
        'Use Manage organisation to change the primary location.' : supplyDemandError(failure).message);
    } finally { setSaving(false); }
  }
  return <>
    {(!snapshot || snapshot.status === 'loading') && !lookup.error && <Busy label="Loading owned locations." />}
    {snapshot?.status === 'refreshing' && <Busy label="Refreshing locations." />}
    {snapshot?.error ? <Message tone="error">{snapshot.error.message}</Message> : null}
    {items.length > 0 && !fresh && <Copy>Previously loaded locations are read-only.</Copy>}
    {snapshot?.status === 'empty' && <Copy>No pickup locations yet.</Copy>}
    {snapshot?.total != null && snapshot.total > items.length && <Copy>{items.length} of {snapshot.total} locations loaded</Copy>}
    {locationOptions(items).map(({ id, label, disambiguator }) => <View key={id}>
      <Copy>{disambiguator ? label + ' (' + disambiguator + ')' : label}</Copy>
      {fresh && view.access.canCreateLocation && <TextAction label={`Assign map location for ${label}`} disabled={saving} onPress={() => {
        setEdit({ id, label }); setSelection(null); setError('');
      }} />}
    </View>)}
    {edit && fresh && <Card>
      <Heading>Map {edit.label}</Heading>
      <PickupLocationPicker key={edit.id} value={selection} onChange={setSelection} disabled={saving} />
      {error && <Message tone="error">{error}</Message>}
      <Button label="Save map assignment" busy={saving} disabled={!selection} onPress={() => void mapLocation()} />
      <Button label="Cancel map assignment" secondary disabled={saving} onPress={() => { setEdit(undefined); setSelection(null); }} />
    </Card>}
    {(snapshot?.nextOffset != null || snapshot?.status === 'loading-more') &&
      <Button label="Load more locations" secondary disabled={!fresh} busy={snapshot.status === 'loading-more'} onPress={() => void more()} />}
    <Button label="Refresh locations" secondary onPress={() => void refresh()} />
  </>;
}

function locationLabel(location: LocationChoice, items: readonly LocationChoice[]) {
  return items.some((other) => other.id !== location.id && other.label === location.label)
    ? `${location.label} · ${location.id}` : location.label;
}

function LocationMutation({ view, completed, showForm, disabled }: {
  view: ScopedView; completed: (id: string) => void; showForm: boolean; disabled?: boolean;
}) {
  const { scope, supplyDemand } = view;
  const state = useMutationState(view, 'locations');
  const [label, setLabel] = useState('');
  const [error, setError] = useState('');
  const [selection, setSelection] = useState<FixtureSelection | null>(null);
  const canCreate = view.access.canCreateLocation && !disabled;
  const ready = canCreate && !mutationPending(state);
  async function readSuccess(result: unknown) {
    const { id } = result as LocationChoice;
    await supplyDemand.locations.list(scope);
    return id;
  }
  return <>
    <WorkflowMutation view={view} workflow="locations" canRetry={false} readSuccess={readSuccess}
      readReview={async () => {
        const page = await supplyDemand.locations.list(scope);
        return {
          lines: page.items.length ? page.items.map((item) => locationLabel(item, page.items)) : ['There are no locations in the current list.'],
          more: page.total > page.items.length,
        };
      }} completed={(id) => { setLabel(''); setError(''); setSelection(null); completed(id); }} />
    {showForm && <Card>
      <Heading>Pickup location</Heading>
      <Field label="Location label" value={label} maxLength={120} onChangeText={setLabel}
        editable={ready} error={error || undefined} />
      <PickupLocationPicker value={selection} onChange={setSelection} disabled={!ready} />
      {!canCreate && <Copy>Location creation requires an owner of a pending or verified organisation.</Copy>}
      <Button label="Save location" disabled={!ready || !selection} onPress={() => {
        if (!view.ticket()() || !selection) return;
        try {
          const valid = contractText(label, 120, false);
          setError('');
          void supplyDemand.mutations.submit(supplyDemand.locations.createSynthetic(scope, valid, selection));
        } catch {
          setError('Enter a location label with 1-120 characters.');
        }
      }} />
    </Card>}
  </>;
}

export function LocationsScreen({ create = false }: { create?: boolean }) {
  const router = useRouter();
  const view = useWorkflowAccess();
  return <Screen>
    <Heading>{create ? 'Add a pickup location' : 'Owned locations'}</Heading>
    {!view.scope || !view.access.canReadLocations ? <>
      {!view.lookup.checked ? <Busy label="Checking your organisation." /> :
        <Message tone="error">{view.lookup.error || 'Join an organisation to see its owned locations.'}</Message>}
      <Button label="Refresh organisation" secondary onPress={() => void view.refresh()} />
    </> : <LocationContent key={view.scope.epoch} view={{ ...view, scope: view.scope }} create={create} />}
    <Button label={create ? 'Back to owned locations' : 'Back to organisation'} secondary
      onPress={() => router.dismissTo(create ? '/locations' : '/manage-organisation')} />
  </Screen>;
}

function LocationContent({ view, create }: { view: ScopedView; create: boolean }) {
  const router = useRouter();
  return <>
    {view.lookup.error ? <Message tone="error">{view.lookup.error}</Message> : null}
    <LocationMutation view={view} showForm={create} completed={(id) => {
      if (create && routeRecordId(id)) router.dismissTo('/locations');
      else void view.refresh();
    }} />
    {!create && view.access.canCreateLocation && <Button label="Add a pickup location" onPress={() => router.push('/locations/new')} />}
    <LocationList view={view} />
  </>;
}

function TextAction({ label, onPress, disabled }: { label: string; onPress: () => void; disabled?: boolean }) {
  return <Pressable accessibilityRole="button" accessibilityState={{ disabled }} disabled={disabled}
    onPress={onPress} style={styles.action}>
    <Text style={disabled ? styles.label : styles.accent}>{label}</Text>
  </Pressable>;
}

const styles = StyleSheet.create({
  field: { gap: 4 },
  label: { color: colors.text, fontSize: 15, fontWeight: '600' },
  value: { color: colors.text, fontSize: 16, flex: 1 },
  accent: { color: colors.primaryDark, fontSize: 15, fontWeight: '700' },
  select: {
    minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: 12,
    borderBottomWidth: 1, borderColor: colors.inputBorder,
  },
  overlay: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 16, backgroundColor: '#0007' },
  sheet: { width: '100%', maxWidth: 480, maxHeight: '88%', backgroundColor: colors.surface, borderRadius: 16, padding: 16, gap: 8 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', columnGap: 8 },
  action: { minHeight: 48, minWidth: 48, alignSelf: 'flex-start', justifyContent: 'center', paddingHorizontal: 4 },
  options: { flexGrow: 0, flexShrink: 1 },
  option: {
    minHeight: 48, paddingHorizontal: 8, paddingVertical: 8, justifyContent: 'center',
    borderBottomWidth: StyleSheet.hairlineWidth, borderColor: colors.border,
  },
  checked: { backgroundColor: colors.soft },
});
