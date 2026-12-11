import { useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';

import { authMessage } from '../services/form-policy';
import { radii } from '../services/geography-contracts';
import type { FixtureChoices, FixtureSelection, Geography, GeographyCatalog } from '../services/geography-contracts';
import { useSession } from '../services/session-provider';
import { Busy, Button, Choice, Copy, Message } from './form';
import { GeographyMap } from './geography-map';
import { Dropdown } from './showcase';

export function useGeographyCatalog() {
  const { api, session } = useSession();
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ data?: GeographyCatalog; error?: string; attempt?: number }>({});
  useFocusEffect(useCallback(() => {
    let live = true;
    void session.authorized(api.geographyCatalog).then((data) => {
      if (live) setState({ data, attempt });
    }, (error: unknown) => {
      if (live) setState((previous) => ({ ...previous, attempt, error: authMessage(error) }));
    });
    return () => { live = false; };
  }, [api, session, attempt]));
  return { ...state, error: state.attempt === attempt ? state.error : undefined, retry: () => setAttempt((value) => value + 1) };
}

export function FixturePicker({ value, onChange, disabled }: {
  value: FixtureSelection | null; onChange: (value: FixtureSelection | null) => void; disabled?: boolean;
}) {
  const { api, session } = useSession();
  const catalog = useGeographyCatalog();
  const [city, setCity] = useState(value?.fixture.city_id ?? '');
  const [area, setArea] = useState(value?.fixture.area_id ?? '');
  const [manual, setManual] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ city: string; area: string; attempt: number; items?: FixtureChoices; error?: string }>();
  const active = result?.city === city && result.area === area && result.attempt === attempt ? result : undefined;
  useFocusEffect(useCallback(() => {
    if (!city || !area) return;
    let live = true;
    void session.authorized((access) => api.geographyFixtures(access, city, area)).then((items) => {
      if (live) setResult({ city, area, attempt, items });
    }, (error: unknown) => {
      if (live) setResult({ city, area, attempt, error: authMessage(error) });
    });
    return () => { live = false; };
  }, [api, session, city, area, attempt]));
  const cityData = catalog.data?.find((item) => item.id === city);
  const areaData = cityData?.areas.find((item) => item.id === area);
  const points = active?.items ?? [];
  function select(id: string) {
    const item = points.find((entry) => entry.id === id);
    if (item && !disabled) onChange({ fixture: { city_id: city, area_id: area, site_id: item.id },
      address_private: item.address_private, point: item.point });
  }
  return <>
    {catalog.error && <><Message tone="error">{catalog.error}</Message><Button label="Retry city lookup" secondary onPress={catalog.retry} /></>}
    {!catalog.data && !catalog.error && <Busy label="Loading synthetic cities" />}
    {!!catalog.data?.length && <Dropdown label="City" value={city} options={catalog.data.map((item) => ({ value: item.id, label: item.label }))}
      disabled={disabled || !!catalog.error} onChange={(id) => { setCity(id); setArea(''); onChange(null); }} />}
    {cityData && <Dropdown label="Area" value={area} options={cityData.areas.map((item) => ({ value: item.id, label: item.label }))}
      disabled={disabled} onChange={(id) => { setArea(id); onChange(null); }} />}
    {areaData && !active && <Busy label="Loading synthetic locations" />}
    {active?.error && <><Message tone="error">{active.error}</Message><Button label="Retry location lookup" secondary onPress={() => setAttempt((n) => n + 1)} /></>}
    {areaData && points.length > 0 && <>
      <Choice label="Location selection" value={manual ? 'manual' : 'map'} options={[
        { value: 'map', label: 'Map' }, { value: 'manual', label: 'Manual' },
      ]} onChange={(mode) => setManual(mode === 'manual')} />
      {!manual && <GeographyMap key={area} centre={areaData.anchor} selected={value?.fixture.site_id}
        pins={points.map(({ id, label, point }) => ({ id, label, point }))} onSelect={select} pick />}
      <Choice label="Synthetic location" value={value?.fixture.site_id} disabled={disabled}
        options={points.map(({ id, label }) => ({ value: id, label }))} onChange={select} />
    </>}
    {value && <Copy>{value.address_private}</Copy>}
  </>;
}

export function useDiscoveryFilters(primary?: { city_id: string; area_id: string } | null) {
  const catalog = useGeographyCatalog();
  const [choice, setChoice] = useState<Geography>();
  const primaryCity = primary?.city_id;
  const filters = useMemo<Geography | null>(() => choice ?? (primaryCity ?
    { city_id: primaryCity, mode: 'nearby', origin: 'auto', radius_km: 10 } : null), [choice, primaryCity]);
  const city = catalog.data?.find((item) => item.id === filters?.city_id);
  const centre = city?.areas.find((area) => area.id === (filters?.origin === 'area' ? filters.origin_area_id :
    filters?.origin === 'auto' && primary?.city_id === city.id ? primary?.area_id : undefined))?.anchor ?? city?.centre;
  return { catalog, filters, city, centre, setChoice };
}

export function DiscoveryFilters({ settings, disabled }: {
  settings: ReturnType<typeof useDiscoveryFilters>; disabled: boolean;
}) {
  const { catalog, city, filters, setChoice } = settings;
  const [radius, setRadius] = useState<NonNullable<Geography['radius_km']>>(10);
  return <>
    {catalog.error && <><Message tone="error">{catalog.error}</Message><Button label="Retry city lookup" secondary onPress={catalog.retry} /></>}
    {catalog.data ? <Dropdown label="Discovery city" value={filters?.city_id ?? ''} disabled={disabled}
      options={catalog.data.map(({ id, label }) => ({ value: id, label }))} onChange={(city_id) =>
        setChoice({ city_id, mode: filters?.mode ?? 'nearby', origin: 'auto',
          ...(filters?.mode === 'same_city' ? {} : { radius_km: radius }) })} /> : !catalog.error && <Busy label="Loading discovery cities" />}
    {filters && <>
      <Choice label="Discovery range" value={filters.mode} disabled={disabled} options={[
        { value: 'nearby', label: 'Nearby' }, { value: 'same_city', label: 'Same city' },
      ]} onChange={(mode) => setChoice({ ...filters, mode, radius_km: mode === 'nearby' ? radius : undefined })} />
      <Dropdown label="Search origin" value={filters.origin_area_id ?? filters.origin} disabled={disabled}
        options={[{ value: 'auto', label: 'Default origin' }, { value: 'city_center', label: 'City centre' },
          ...(city?.areas.map(({ id, label }) => ({ value: id, label })) ?? [])]}
        onChange={(value) => setChoice({ ...filters, origin: value === 'auto' || value === 'city_center' ? value : 'area',
          origin_area_id: value === 'auto' || value === 'city_center' ? undefined : value })} />
      {filters.mode === 'nearby' && <Choice label="Nearby radius" value={String(filters.radius_km ?? 10)} disabled={disabled}
        options={radii.map((km) => ({ value: String(km), label: `${km} km` }))}
        onChange={(value) => {
          const next = radii.find((km) => String(km) === value);
          if (next) { setRadius(next); setChoice({ ...filters, radius_km: next }); }
        }} />}
    </>}
    {catalog.data && !filters && <Copy>Choose a city to start discovery.</Copy>}
  </>;
}
