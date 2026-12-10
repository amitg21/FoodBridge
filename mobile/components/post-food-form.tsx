import { useState } from 'react';

import { categories, readFields, syntheticDonationFields } from '../services/supply-demand-contracts';
import type { Category, DonationDetail, SyntheticDonation } from '../services/supply-demand-contracts';
import { servingQuantity } from '../services/supply-demand-form-policy';
import { compareTimestamps } from '../services/supply-demand-time';
import { requireSelectedTime } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';
import { Button, Field, Message } from './form';
import { LocationPicker } from './location-picker';
import { Dropdown } from './showcase';
import type { ScopedView } from './use-workflow';
import { choices, DateTimeField } from './workflow-fields';

export function PostFoodForm({ view, current, disabled, post, edit }: {
  view: ScopedView; current?: DonationDetail; disabled: boolean;
  post: (input: SyntheticDonation) => void; edit: (input: Partial<SyntheticDonation>) => void;
}) {
  const [base] = useState(current);
  const [name, setName] = useState(base?.food_name ?? '');
  const [category, setCategory] = useState<Category | undefined>(base?.category);
  const [servings, setServings] = useState(base ? String(base.total_servings) : '');
  const [location, setLocation] = useState(base?.location_id ?? '');
  const [locationReady, setLocationReady] = useState(false);
  const [deadline, setDeadline] = useState<LocalSelection>();
  const [error, setError] = useState('');

  function submit() {
    if (disabled || !view.ticket()()) return;
    if (!name.trim() || !category || !locationReady) {
      setError('Enter a meal name and choose a meal type and pickup location.');
      return;
    }
    try {
      const input = readFields(syntheticDonationFields, {
        food_name: name, category, total_servings: servingQuantity(servings), location_id: location,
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
          : value !== base[key] && value !== current[key];
      }));
      if (Object.keys(patch).length) edit(patch);
      else setError('There are no changes to save.');
    } catch (failure) {
      setError(failure instanceof RangeError ? failure.message : 'Check the meal details and try again.');
    }
  }

  return <>
    <Field label="Meal name" value={name} onChangeText={setName} editable={!disabled} maxLength={160} />
    <Dropdown label="Meal type" value={category} options={choices(categories)} onChange={setCategory} disabled={disabled} />
    <Field label="Number of servings" value={servings} onChangeText={setServings} editable={!disabled} inputMode="numeric" />
    <LocationPicker view={view} title="Pickup location" selected={location} onSelect={setLocation}
      onReady={setLocationReady} disabled={disabled} keepOriginal={base?.location_id} />
    <DateTimeField label="Available for pickup until" selection={deadline} original={base?.collection_deadline}
      onChange={setDeadline} disabled={disabled} ticket={view.ticket} />
    {error ? <Message tone="error">{error}</Message> : null}
    <Button label={current ? 'Save changes' : 'Post food'} disabled={disabled} onPress={submit} />
  </>;
}
