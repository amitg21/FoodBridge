import { useRef, useState } from 'react';

import { categories, maxFoodItems, readFields, syntheticDonationFields } from '../services/supply-demand-contracts';
import type { FoodItem, ShowcaseDonation, SyntheticDonation } from '../services/supply-demand-contracts';
import { compareTimestamps } from '../services/supply-demand-time';
import { requireSelectedTime } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';
import { Button, Card, Field, Heading, Message } from './form';
import { LocationPicker } from './location-picker';
import { Dropdown } from './showcase';
import type { ScopedView } from './use-workflow';
import { choices, DateTimeField } from './workflow-fields';

export function PostFoodForm({ view, current, disabled, post, edit }: {
  view: ScopedView; current?: ShowcaseDonation; disabled: boolean;
  post: (input: SyntheticDonation) => void; edit: (input: Partial<SyntheticDonation>) => void;
}) {
  const [base] = useState(current);
  const [items, setItems] = useState(() => (base?.items ?? [{ name: '', category: null }])
    .map((item, id) => ({ ...item, id })));
  const nextItem = useRef(items.length);
  const [location, setLocation] = useState(base?.location_id ?? '');
  const [locationReady, setLocationReady] = useState(false);
  const [deadline, setDeadline] = useState<LocalSelection>();
  const [error, setError] = useState('');

  function submit() {
    if (disabled || !view.ticket()()) return;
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
      if (!base || !current) { post(input); return; }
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
    <Heading>Food items</Heading>
    {items.map((item, index) => <Card key={item.id}>
      <Field label={`Food item ${index + 1}`} value={item.name} onChangeText={(name) => changeItem(item.id, { name })}
        editable={!disabled} maxLength={160} />
      <Dropdown label="Meal type (optional)" value={item.category ?? 'NONE'}
        options={[{ value: 'NONE', label: 'Unspecified' }, ...choices(categories)]}
        onChange={(value) => changeItem(item.id, { category: value === 'NONE' ? null : value })} disabled={disabled} />
      {items.length > 1 && <Button label="Remove item" accessibilityLabel={`Remove food item ${index + 1}`}
        secondary disabled={disabled} onPress={() => setItems((rows) => rows.filter(({ id }) => id !== item.id))} />}
    </Card>)}
    <Button label="Add food item" secondary disabled={disabled || items.length >= maxFoodItems} onPress={() => {
      const id = nextItem.current++;
      setItems((rows) => [...rows, { id, name: '', category: null }]);
    }} />
    <LocationPicker view={view} title="Pickup location" selected={location} onSelect={setLocation}
      onReady={setLocationReady} disabled={disabled} keepOriginal={base?.location_id} />
    <DateTimeField label="Available for pickup until" selection={deadline} original={base?.collection_deadline}
      onChange={setDeadline} disabled={disabled} ticket={view.ticket} />
    {error ? <Message tone="error">{error}</Message> : null}
    <Button label={current ? 'Save changes' : 'Post food'} disabled={disabled} onPress={submit} />
  </>;
}
