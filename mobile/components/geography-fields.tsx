import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';

import { pinGuidance, pinPoint, radii, realGeographyId } from '../services/geography-contracts';
import type { FixtureSelection, Geography, LocationReview } from '../services/geography-contracts';
import { Button, Choice, Copy } from './form';
import { RealPlacePicker } from './real-place-picker';

const startingCentre = { latitude: 20.6, longitude: 78.9 };

export function PickupLocationPicker({ value, onChange, disabled }: {
  value: FixtureSelection | null; onChange: (value: FixtureSelection | null) => void; disabled?: boolean;
}) {
  return <RealPlacePicker centre={startingCentre} disabled={disabled} point={value?.point} onMove={(coordinates) => {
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
    <Copy>Set an approved primary map pin to find nearby listings and organisations.</Copy>
    <Button label="Manage organisation" secondary onPress={() => router.push('/manage-organisation')} />
  </>;
  return <Choice label="Nearby radius" value={String(filters.radius_km)} disabled={disabled}
    options={radii.map((km) => ({ value: String(km), label: `${km} km` }))} onChange={(value) => {
      const radius = radii.find((km) => String(km) === value);
      if (radius) setRadius(radius);
    }} />;
}
