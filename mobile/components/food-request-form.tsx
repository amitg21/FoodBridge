import { useState } from 'react';

import { Button, Card, Checks, Choice, Copy, Field, Heading, Message } from './form';
import { LocationPicker } from './location-picker';
import type { ScopedView } from './use-workflow';
import { choices, DateTimeField } from './workflow-fields';
import { allergenCodes, categories, storageCodes, urgencies } from '../services/supply-demand-contracts';
import type { Allergen, Category, FoodRequestCreate, FoodRequestDetail, FoodRequestPatch, Storage, Urgency } from '../services/supply-demand-contracts';
import { buildFoodRequestCreate } from '../services/supply-demand-form-policy';
import type { FoodRequestDraft } from '../services/supply-demand-form-policy';
import { rebaseRequestEdit, requireSelectedTime } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';

export function FoodRequestForm({ view, current, disabled, create, edit }: {
  view: ScopedView; current?: FoodRequestDetail; disabled: boolean;
  create: (input: FoodRequestCreate) => void; edit: (input: FoodRequestPatch) => void;
}) {
  const [base] = useState(current);
  const [location, setLocation] = useState(current?.location_id ?? '');
  const [locationReady, setLocationReady] = useState(false);
  const [requested, setRequested] = useState(current ? String(current.requested_servings) : '');
  const [capacity, setCapacity] = useState(current ? String(current.capacity_servings) : '');
  const [distance, setDistance] = useState(current ? String(current.max_distance_km) : '');
  const [urgency, setUrgency] = useState<Urgency | undefined>(current?.urgency);
  const [accepted, setAccepted] = useState<Category[]>(current?.accepted_categories ?? []);
  const [supported, setSupported] = useState<Storage[]>(current?.supported_storage ?? []);
  const [excluded, setExcluded] = useState<Allergen[]>(current?.excluded_allergens ?? []);
  const [start, setStart] = useState<LocalSelection>();
  const [end, setEnd] = useState<LocalSelection>();
  const [choosingExclusions, setChoosingExclusions] = useState(false);
  const [message, setMessage] = useState('');

  function submit() {
    if (disabled || !locationReady) return;
    setMessage('');
    if (!location || !urgency || !accepted.length || !supported.length) {
      setMessage('Choose a location and urgency, at least one food category and at least one storage capability.');
      return;
    }
    try {
      const draft: FoodRequestDraft = {
        location_id: location, requested_servings: requested, capacity_servings: capacity, urgency,
        accepted_categories: accepted, supported_storage: supported, excluded_allergens: excluded,
        availability_start: requireSelectedTime('an availability start', start, base?.availability_start),
        availability_end: requireSelectedTime('an availability end', end, base?.availability_end),
        max_distance_km: distance,
      };
      if (!base || !current) { create(buildFoodRequestCreate(draft)); return; }
      const patch = rebaseRequestEdit(base, current, draft);
      if (patch) edit(patch);
      else setMessage('There are no changes to save.');
    } catch (error) {
      setMessage(error instanceof RangeError ? error.message : 'Capacity must be at most the requested servings, and availability must start before it ends.');
    }
  }

  return <>
    {base && current && base.updated_at !== current.updated_at &&
      <Message>This request changed while the form was open. Only your edited fields will be sent.</Message>}
    <LocationPicker view={view} selected={location} onSelect={setLocation} onReady={setLocationReady}
      disabled={disabled} keepOriginal={base?.location_id} />
    <Card>
      <Heading>Serving needs</Heading>
      <Field label="Requested servings" value={requested} onChangeText={setRequested} inputMode="numeric" editable={!disabled} />
      <Field label="Capacity servings" value={capacity} onChangeText={setCapacity} inputMode="numeric" editable={!disabled} />
      <Choice label="Urgency" value={urgency} options={choices(urgencies)} onChange={setUrgency} disabled={disabled} />
      <Field label="Maximum distance in kilometres" value={distance} onChangeText={setDistance} inputMode="decimal" editable={!disabled} />
      <Copy>Enter a positive distance with up to three decimal places.</Copy>
    </Card>
    <Card>
      <Heading>Availability</Heading>
      <DateTimeField label="Available from" selection={start} original={base?.availability_start} onChange={setStart}
        disabled={disabled} ticket={view.ticket} />
      <DateTimeField label="Available until" selection={end} original={base?.availability_end} onChange={setEnd}
        disabled={disabled} ticket={view.ticket} />
    </Card>
    <Card>
      <Heading>Food and storage compatibility</Heading>
      <Checks label="Accepted categories" values={accepted} options={choices(categories)} onChange={setAccepted} disabled={disabled} />
      <Checks label="Supported storage" values={supported} options={choices(storageCodes)} onChange={setSupported} disabled={disabled} />
      <Button label={excluded.length ? `Allergen exclusions · ${excluded.length}` : 'Allergen exclusions · None declared'}
        secondary disabled={disabled} onPress={() => setChoosingExclusions(!choosingExclusions)} />
      {choosingExclusions && <Checks label="Excluded allergens" values={excluded}
        options={choices(allergenCodes)} onChange={setExcluded} disabled={disabled} />}
    </Card>
    {message ? <Message tone="error">{message}</Message> : null}
    <Button label={current ? 'Save request changes' : 'Publish request'} disabled={disabled || !locationReady} onPress={submit} />
  </>;
}
