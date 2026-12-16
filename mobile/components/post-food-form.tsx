import { useRouter } from 'expo-router';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import { launchImageLibraryAsync } from 'expo-image-picker';
import { useRef, useState } from 'react';

import { realGeographyId } from '../services/geography-contracts';
import { categories, maxDonationPhotoChars, maxFoodItems, readFields, syntheticDonationFields } from '../services/supply-demand-contracts';
import type { FoodItem, ShowcaseDonation, SyntheticDonation, SyntheticDonationEdit } from '../services/supply-demand-contracts';
import { compareTimestamps } from '../services/supply-demand-time';
import { requireSelectedTime } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';
import { DonationPhoto } from './food-listing-details';
import { Busy, Button, Card, Copy, Field, Message, SectionLabel } from './form';
import { Dropdown } from './showcase';
import { useSavedPrimaryLocation } from './use-workflow';
import type { ScopedView } from './use-workflow';
import { choices, DateTimeField } from './workflow-fields';

export function PostFoodForm({ view, current, disabled, post, edit }: {
  view: ScopedView; current?: ShowcaseDonation; disabled: boolean;
  post: (input: SyntheticDonation, photo?: string) => void; edit: (input: SyntheticDonationEdit) => void;
}) {
  const [base] = useState(current);
  const [items, setItems] = useState(() => (base?.items ?? [{ name: '', category: null }])
    .map((item, id) => ({ ...item, id })));
  const nextItem = useRef(items.length);
  const router = useRouter();
  const membership = view.supplyDemand.scope.membership().value;
  const hasPrimaryPin = membership?.location_review?.primary?.city_id === realGeographyId;
  const primary = useSavedPrimaryLocation(view, !current && hasPrimaryPin);
  const primaryChecked = view.lookup.fresh && (!hasPrimaryPin || !primary.readOnly);
  const pickupLocation = view.lookup.fresh && hasPrimaryPin && !primary.readOnly && primary.data?.point
    ? primary.data : null;
  const locationId = current?.location_id ?? pickupLocation?.id;
  const [deadline, setDeadline] = useState<LocalSelection>();
  const [error, setError] = useState('');
  const [photoEdit, setPhotoEdit] = useState<string | null>();
  const photo = photoEdit === undefined ? current?.photo_base64 : photoEdit;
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
              setPhotoEdit(base64);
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
    if (disabled || !locationId || picking.current || !view.ticket()()) return;
    if (items.some((item) => !item.name.trim())) {
      setError('Name every food item.');
      return;
    }
    try {
      const input = readFields(syntheticDonationFields, {
        items: items.map(({ name, category }) => ({ name, category })), location_id: locationId,
        collection_deadline: requireSelectedTime('a pickup deadline', deadline, base?.collection_deadline),
      });
      if (compareTimestamps(input.collection_deadline, new Date().toISOString()) <= 0) {
        setError('Choose a pickup deadline in the future.');
        return;
      }
      setError('');
      if (!base || !current) { post(input, photo ?? undefined); return; }
      const patch: SyntheticDonationEdit = {};
      if (compareTimestamps(input.collection_deadline, base.collection_deadline) !== 0 &&
          compareTimestamps(input.collection_deadline, current.collection_deadline) !== 0) {
        patch.collection_deadline = input.collection_deadline;
      }
      if (JSON.stringify(input.items) !== JSON.stringify(base.items) && JSON.stringify(input.items) !== JSON.stringify(current.items)) {
        patch.items = input.items;
      }
      if (photoEdit !== undefined && photoEdit !== (current.photo_base64 ?? null)) {
        patch.photo_base64 = photoEdit;
      }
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
    <Card>
      <SectionLabel>Photo (optional)</SectionLabel>
      {photo && <DonationPhoto photo={photo} />}
      <Copy>Nearby recipients can see this photo before reserving. Keep faces and address details out of the image.</Copy>
      <Button label={photo ? 'Change photo' : 'Add photo'} icon="add-a-photo" secondary disabled={disabled} busy={photoBusy}
        onPress={() => void pickPhoto()} />
      {photo && <Button label="Remove photo" secondary disabled={disabled || photoBusy}
        onPress={() => { setPhotoEdit(null); setPhotoError(''); }} />}
      {!!photoError && <Message tone="error">{photoError}</Message>}
    </Card>
    <Card>
      <SectionLabel>Pickup location</SectionLabel>
      {current ? <Copy>This donation uses its saved pickup location.</Copy> :
        pickupLocation ? <>
          <Copy>{pickupLocation.label}</Copy>
          <Copy>Exact pickup details are shared after a reservation is confirmed.</Copy>
        </> : primary.error ? <>
          <Message tone="error">{primary.error.message}</Message>
          <Button label="Retry location" secondary onPress={() => void view.refresh()} />
        </> : primaryChecked ? <>
          <Copy>Set your location before posting food.</Copy>
          <Button label="Set location" icon="place" secondary disabled={disabled} onPress={() => router.push('/primary-location')} />
        </> : !view.lookup.error && <Busy label="Loading location" />}
    </Card>
    <DateTimeField label="Available for pickup until" selection={deadline} original={base?.collection_deadline}
      onChange={setDeadline} disabled={disabled} ticket={view.ticket} />
    {error ? <Message tone="error">{error}</Message> : null}
    <Button label={current ? 'Save changes' : 'Post food'} disabled={disabled || !locationId || photoBusy} onPress={submit} />
  </>;
}
