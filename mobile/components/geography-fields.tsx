import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';

import { pinGuidance, pinPoint, radii, realGeographyId } from '../services/geography-contracts';
import type { FixtureSelection, GeoPoint, Geography, LocationReview } from '../services/geography-contracts';
import { Button, Copy, SectionLabel } from './form';
import { RealPlacePicker } from './real-place-picker';
import { FilterChips } from './showcase';

const startingCentre = { latitude: 20.6, longitude: 78.9 };

export function PickupLocationPicker({ value, onChange, disabled, initialPoint }: {
  value: FixtureSelection | null; onChange: (value: FixtureSelection | null) => void; disabled?: boolean; initialPoint?: GeoPoint;
}) {
  return <RealPlacePicker centre={initialPoint ?? startingCentre} disabled={disabled} point={value?.point ?? initialPoint}
    zoomSpan={initialPoint ? 0.045 : undefined} onMove={(coordinates) => {
    const point = pinPoint(coordinates);
    onChange({ fixture: { source: 'real', ...point }, address_private: pinGuidance, point });
  }} />;
}

export function useDiscoveryFilters(primary?: LocationReview['primary']) {
  const [radius, setRadius] = useState<NonNullable<Geography['radius_km']>>(10);
  const enabled = primary?.city_id === realGeographyId && !!primary.marker;
  const filters = useMemo(() => enabled
    ? { city_id: realGeographyId, mode: 'nearby', origin: 'auto', radius_km: radius } as const : null, [enabled, radius]);
  return {
    area: enabled ? primary.area_id : undefined,
    centre: enabled ? primary.marker : undefined,
    filters,
    setRadius,
  };
}

export function DiscoveryFilters({ settings, disabled }: {
  settings: ReturnType<typeof useDiscoveryFilters>; disabled: boolean;
}) {
  const router = useRouter();
  const { filters, setRadius } = settings;
  if (!filters) return <>
    <Copy>Set your primary location to see nearby food and organisations.</Copy>
    <Button label="Set primary location" secondary onPress={() => router.push('/primary-location')} />
  </>;
  return <>
    <SectionLabel>Nearby radius</SectionLabel>
    <FilterChips label="Nearby radius" value={String(filters.radius_km)} disabled={disabled}
    options={radii.map((km) => ({ value: String(km), label: `${km} km` }))} onChange={(value) => {
      const radius = radii.find((km) => String(km) === value);
      if (radius) setRadius(radius);
    }} />
  </>;
}
