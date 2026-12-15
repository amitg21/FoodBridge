import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import { launchImageLibraryAsync } from 'expo-image-picker';
import { useRef, useState } from 'react';

import { categories, maxDonationPhotoChars, maxFoodItems, readFields, syntheticDonationFields } from '../services/supply-demand-contracts';
import type { FoodItem, ShowcaseDonation, SyntheticDonation } from '../services/supply-demand-contracts';
import { compareTimestamps } from '../services/supply-demand-time';
import { requireSelectedTime } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';
import { DonationPhoto } from './food-listing-details';
import { Button, Card, Copy, Field, Message, SectionLabel } from './form';
import { LocationPicker } from './location-picker';
import { Dropdown } from './showcase';
import type { ScopedView } from './use-workflow';
import { choices, DateTimeField } from './workflow-fields';

export function PostFoodForm({ view, current, disabled, post, edit }: {
  view: ScopedView; current?: ShowcaseDonation; disabled: boolean;
  post: (input: SyntheticDonation, photo?: string) => void; edit: (input: Partial<SyntheticDonation>) => void;
}) {
  const [base] = useState(current);
  const [items, setItems] = useState(() => (base?.items ?? [{ name: '', category: null }])
    .map((item, id) => ({ ...item, id })));
  const nextItem = useRef(items.length);
  const [location, setLocation] = useState(base?.location_id ?? '');
  const [locationReady, setLocationReady] = useState(false);
  const [deadline, setDeadline] = useState<LocalSelection>();
  const [error, setError] = useState('');
  const [photo, setPhoto] = useState<string>();
  const [photoError, setPhotoError] = useState('');
  const [photoBusy, setPhotoBusy] = useState(false);
  const picking = useRef(false);

  async function pickPhoto() {
    if (disabled || picking.current) return;
    picking.current = true;
    setPhotoBusy(true);
    setPhotoError('');
    try {
      const result = await launchImageLibraryAsync({ mediaTypes: ['images'] });
      if (result.canceled || !view.supplyDemand.scope.isCurrent(view.scope)) return;
      const { uri, width, height } = result.assets[0];
      const editor = ImageManipulator.manipulate(uri);
      try {
        if (Math.max(width, height) > 1200) editor.resize(width >= height ? { width: 1200 } : { height: 1200 });
        const image = await editor.renderAsync();
        try {
          for (const compress of [0.7, 0.48]) {
            const { base64 } = await image.saveAsync({ format: SaveFormat.JPEG, compress, base64: true });
            if (!view.supplyDemand.scope.isCurrent(view.scope)) return;
            if (base64 && base64.length <= maxDonationPhotoChars) {
              setPhoto(base64);
              return;
            }
          }
          setPhotoError('This photo is too large. Choose a smaller photo.');
        } finally { image.release(); }
      } finally { editor.release(); }
    } catch {
      if (view.supplyDemand.scope.isCurrent(view.scope)) setPhotoError('This photo could not be loaded. Choose another image.');
    } finally {
      picking.current = false;
      setPhotoBusy(false);
    }
  }

  function submit() {
    if (disabled || picking.current || !view.ticket()()) return;
    if (items.some((item) => !item.name.trim()) || !locationReady) {
      setError('Name every food item and choose a pickup location.');
      return;
    }
    try {
      const input = readFields(syntheticDonationFields, {
        items: items.map(({ name, category }) => ({ name, category })), location_id: location,
        collection_deadline: requireSelectedTime('a pickup deadline', deadline, base?.collection_deadline),
      });
      if (compareTimestamps(input.collection_deadline, new Date().toISOString()) <= 0) {
        setError('Choose a pickup deadline in the future.');
        return;
      }
      setError('');
      if (!base || !current) { post(input, photo); return; }
      const patch = Object.fromEntries(Object.entries(input).filter(([field, value]) => {
        const key = field as keyof SyntheticDonation;
        return key === 'collection_deadline'
          ? compareTimestamps(input.collection_deadline, base.collection_deadline) !== 0 &&
            compareTimestamps(input.collection_deadline, current.collection_deadline) !== 0
          : key === 'items'
            ? JSON.stringify(input.items) !== JSON.stringify(base.items) && JSON.stringify(input.items) !== JSON.stringify(current.items)
            : value !== base[key] && value !== current[key];
      }));
      if (Object.keys(patch).length) edit(patch);
      else setError('There are no changes to save.');
    } catch (failure) {
      setError(failure instanceof RangeError ? failure.message : 'Check the food items and try again.');
    }
  }

  function changeItem(id: number, change: Partial<FoodItem>) {
    setItems((current) => current.map((item) => item.id === id ? { ...item, ...change } : item));
  }

  return <>
    <SectionLabel>Food items</SectionLabel>
    {items.map((item, index) => <Card key={item.id}>
      <Field label={`Food item ${index + 1}`} value={item.name} onChangeText={(name) => changeItem(item.id, { name })}
        editable={!disabled} maxLength={160} />
      <Dropdown label="Meal type (optional)" value={item.category ?? 'NONE'}
        options={[{ value: 'NONE', label: 'Unspecified' }, ...choices(categories)]}
        onChange={(value) => changeItem(item.id, { category: value === 'NONE' ? null : value })} disabled={disabled} />
      {items.length > 1 && <Button label="Remove item" accessibilityLabel={`Remove food item ${index + 1}`}
        secondary disabled={disabled} onPress={() => setItems((rows) => rows.filter(({ id }) => id !== item.id))} />}
    </Card>)}
    <Button label="Add food item" icon="add" secondary disabled={disabled || items.length >= maxFoodItems} onPress={() => {
      const id = nextItem.current++;
      setItems((rows) => [...rows, { id, name: '', category: null }]);
    }} />
    {!current && <Card>
      <SectionLabel>Photo (optional)</SectionLabel>
      {photo && <DonationPhoto photo={photo} />}
      {!photo && <Copy>You can post without a photo.</Copy>}
      <Button label={photo ? 'Change photo' : 'Add photo'} icon="add-a-photo" secondary disabled={disabled} busy={photoBusy}
        onPress={() => void pickPhoto()} />
      {photo && <Button label="Remove photo" secondary disabled={disabled || photoBusy}
        onPress={() => { setPhoto(undefined); setPhotoError(''); }} />}
      {!!photoError && <Message tone="error">{photoError}</Message>}
    </Card>}
    <LocationPicker view={view} title="Pickup location" selected={location} onSelect={setLocation}
      onReady={setLocationReady} disabled={disabled} keepOriginal={base?.location_id} />
    <Copy>Exact pickup details are shared after a reservation is confirmed.</Copy>
    <DateTimeField label="Available for pickup until" selection={deadline} original={base?.collection_deadline}
      onChange={setDeadline} disabled={disabled} ticket={view.ticket} />
    {error ? <Message tone="error">{error}</Message> : null}
    <Button label={current ? 'Save changes' : 'Post food'} disabled={disabled || photoBusy} onPress={submit} />
  </>;
}
