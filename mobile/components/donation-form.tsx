import { useState } from 'react';
import { Alert } from 'react-native';

import { Button, Card, Checks, Choice, Copy, Field, Heading, Message } from './form';
import { LocationPicker } from './location-picker';
import type { ScopedView } from './use-workflow';
import { choices, DateTimeField, readable } from './workflow-fields';
import { allergenCodes, categories, storageCodes } from '../services/supply-demand-contracts';
import type { Allergen, Category, DonationCreate, DonationDetail, DonationPatch, Storage } from '../services/supply-demand-contracts';
import { buildDonationCreate } from '../services/supply-demand-form-policy';
import type { DonationDraft } from '../services/supply-demand-form-policy';
import { rebaseDonationEdit, requireSelectedTime, resolvePreparation, samePreparationTime } from '../services/workflow-screen-policy';
import type { LocalSelection } from '../services/workflow-screen-policy';

export function DonationForm({ view, current, disabled, create, edit }: {
  view: ScopedView; current?: DonationDetail; disabled: boolean;
  create: (input: DonationCreate) => void; edit: (input: DonationPatch) => void;
}) {
  const [base] = useState(current);
  const [location, setLocation] = useState(current?.location_id ?? '');
  const [locationReady, setLocationReady] = useState(false);
  const [name, setName] = useState(current?.food_name ?? '');
  const [category, setCategory] = useState<Category | undefined>(current?.category);
  const [total, setTotal] = useState(current ? String(current.total_servings) : '');
  const [prepared, setPrepared] = useState<LocalSelection | string | null>();
  const [deadline, setDeadline] = useState<LocalSelection>();
  const [moreDetails, setMoreDetails] = useState(false);
  const [chooseCategory, setChooseCategory] = useState(false);
  const [chooseAllergens, setChooseAllergens] = useState(false);
  const [storage, setStorage] = useState<Storage | undefined>(current?.safety?.storage_requirement);
  const [handling, setHandling] = useState(current?.safety?.handling_declaration ?? '');
  const [known, setKnown] = useState<'listed' | 'none' | 'unknown' | undefined>(
    current?.safety ? current.safety.allergens_known ? current.safety.allergen_codes.length ? 'listed' : 'none' : 'unknown' : undefined,
  );
  const [allergens, setAllergens] = useState<Allergen[]>(current?.safety?.allergen_codes ?? []);
  const [attested, setAttested] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [message, setMessage] = useState('');

  const previous = base?.safety;
  const substantive = !base || name.trim() !== base.food_name || category !== base.category ||
    handling.trim() !== previous?.handling_declaration || storage !== previous?.storage_requirement ||
    (known !== 'unknown') !== previous?.allergens_known || allergens.length !== previous?.allergen_codes.length ||
    allergens.some((allergen) => !previous?.allergen_codes.includes(allergen)) ||
    changedTime(prepared, base.preparation_at) || changedTime(deadline, base.collection_deadline);

  function submit() {
    if (disabled || !locationReady) return;
    setSubmitted(true);
    setMessage('');
    if (!location || !name.trim() || !category || !storage || !handling.trim() || !known) {
      setMessage('Add the meal details and complete the food declaration.');
      return;
    }
    if (known === 'listed' && !allergens.length) {
      setChooseAllergens(true);
      setMessage('Select the allergens you know are present.');
      return;
    }
    try {
      const collectionDeadline = requireSelectedTime('a pickup deadline', deadline, base?.collection_deadline);
      const preparation = resolvePreparation(prepared, base?.preparation_at);
      const draft: DonationDraft = {
        location_id: location, food_name: name, category, total_servings: total,
        preparation_at: preparation,
        collection_deadline: collectionDeadline,
        safety: { storage_requirement: storage, handling_declaration: handling,
          allergens_known: known !== 'unknown', allergen_codes: allergens, attested },
      };
      if (!base || !current) {
        if (!attested) { setMessage('Confirm the food declaration to publish.'); return; }
        create(buildDonationCreate(draft));
        return;
      }
      const patch = rebaseDonationEdit(base, current, draft);
      if (patch) edit(patch);
      else setMessage('There are no changes to save.');
    } catch (error) {
      setMessage(error instanceof RangeError ? error.message : 'Check the food declaration and choose a pickup deadline after preparation.');
    }
  }

  return <>
    {base && current && base.updated_at !== current.updated_at &&
      <Message>This donation changed while the form was open. Only your edited fields will be sent.</Message>}
    <Card>
      <Field label="Meal name" value={name} onChangeText={(value) => { setName(value); setAttested(false); }} editable={!disabled} maxLength={160}
        error={submitted && !name.trim() ? 'Enter a meal name.' : undefined} />
      <Button label={category ? `Meal type · ${readable(category)}` : 'Choose meal type'} secondary
        disabled={disabled} onPress={() => setChooseCategory(!chooseCategory)} />
      {chooseCategory && <Choice label="Meal type" options={choices(categories)} value={category}
        onChange={(value) => { setCategory(value); setAttested(false); setChooseCategory(false); }} disabled={disabled} />}
      <Field label="Number of servings" value={total} onChangeText={setTotal} editable={!disabled} inputMode="numeric" />
    </Card>
    <LocationPicker view={view} title="Pickup location" selected={location} onSelect={setLocation} onReady={setLocationReady}
      disabled={disabled} keepOriginal={base?.location_id} />
    <DateTimeField label="Available for pickup until" selection={deadline} original={base?.collection_deadline}
      onChange={(value) => { setDeadline(value); setAttested(false); }} disabled={disabled} ticket={view.ticket} />
    <Card>
      <Heading>Food declaration</Heading>
      <Choice label="How should it be stored?" options={choices(storageCodes)} value={storage}
        onChange={(value) => { setStorage(value); setAttested(false); }} disabled={disabled} />
      <Field label="Handling instructions" multiline value={handling} onChangeText={(value) => { setHandling(value); setAttested(false); }}
        editable={!disabled} maxLength={500} error={submitted && !handling.trim() ? 'Enter handling instructions.' : undefined} />
      <Choice label="Allergens" value={known} disabled={disabled} options={[
        { value: 'none', label: 'None of the listed allergens' },
        { value: 'listed', label: 'Select allergens' }, { value: 'unknown', label: 'Unsure' },
      ] as const} onChange={(value) => {
        setKnown(value);
        setAttested(false);
        setChooseAllergens(value === 'listed');
        if (value !== 'listed') setAllergens([]);
      }} />
      {known === 'listed' && <>
        <Button label={allergens.length ? `Allergens selected · ${allergens.length}` : 'Choose allergens'} secondary
          disabled={disabled} onPress={() => setChooseAllergens(!chooseAllergens)} />
        {chooseAllergens && <Checks label="Select any listed allergens" values={allergens} options={choices(allergenCodes)}
          onChange={(values) => { setAllergens(values); setAttested(false); }} disabled={disabled} />}
        <Copy>{allergens.length ? allergens.map(readable).join(', ') : 'No listed allergens selected.'}</Copy>
      </>}
      {substantive && <Checks label="Attestation" values={attested ? ['attested'] : []} options={[
        { value: 'attested', label: 'I confirm these food details are accurate' },
      ] as const} disabled={disabled} onChange={(values) => setAttested(values.length > 0)} />}
      <Copy>Use fictional details. A donor declaration does not certify food safety or guarantee allergen absence.</Copy>
    </Card>
    <Button label={moreDetails ? 'Hide additional food details' : 'Additional food details'} secondary
      onPress={() => setMoreDetails(!moreDetails)} />
    {moreDetails && <Card>
      <Heading>Preparation time (optional)</Heading>
      {(prepared === null || (prepared === undefined && !base?.preparation_at)) && <Copy>Preparation time unknown</Copy>}
      <Button label="Just prepared" secondary disabled={disabled} onPress={() => {
        const stillHere = view.ticket();
        if (!stillHere()) return;
        Alert.alert('Confirm preparation time', 'Was this meal prepared just now?', [
          { text: 'Go back', style: 'cancel' },
          { text: 'Confirm', onPress: () => {
            if (!stillHere()) return;
            setPrepared(new Date().toISOString());
            setAttested(false);
          } },
        ]);
      }} />
      <DateTimeField label="Prepared at" action="Select time"
        original={prepared === null ? undefined : typeof prepared === 'string' ? prepared : base?.preparation_at ?? undefined}
        selection={typeof prepared === 'string' ? undefined : prepared ?? undefined}
        onChange={(value) => { setPrepared(value); setAttested(false); }} disabled={disabled} ticket={view.ticket} />
      {prepared !== null && (prepared || base?.preparation_at) &&
        <Button label="Mark preparation time unknown" secondary disabled={disabled}
          onPress={() => { setPrepared(null); setAttested(false); }} />}
      {prepared !== undefined && base && <Button label="Keep original preparation time" secondary disabled={disabled}
        onPress={() => { setPrepared(undefined); setAttested(false); }} />}
    </Card>}
    {message ? <Message tone="error">{message}</Message> : null}
    <Button label={current ? 'Save donation changes' : 'Publish donation'} disabled={disabled || !locationReady} onPress={submit} />
  </>;
}

function changedTime(fields: LocalSelection | string | null | undefined, original: string | null) {
  if (fields === undefined) return false;
  try {
    return !samePreparationTime(resolvePreparation(fields, original), original);
  } catch { return true; }
}
