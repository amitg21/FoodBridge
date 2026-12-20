import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { Keyboard, Linking, StyleSheet, Text } from 'react-native';

import { colors } from '../constants/theme';
import { authMessage } from '../services/form-policy';
import { pinPoint } from '../services/geography-contracts';
import type { GeoPoint, placeResults } from '../services/geography-contracts';
import { useSession } from '../services/session-provider';
import { Button, Copy, Field, Message } from './form';
import { GeographyMap } from './geography-map';

type Place = ReturnType<typeof placeResults>[number];

export function RealPlacePicker({ centre, disabled, point, onMove, zoomSpan = 20 }: {
  centre: GeoPoint; disabled?: boolean; point?: GeoPoint; onMove: (point: GeoPoint) => void; zoomSpan?: number;
}) {
  const { api, session } = useSession();
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<Place[]>([]);
  const [focus, setFocus] = useState<{ place: Place; revision: number }>();
  const [pinLabel, setPinLabel] = useState<string>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const pending = useRef(false);
  const term = query.trim();
  const mapCentre = focus?.place.point ?? centre;

  useFocusEffect(useCallback(() => () => {
    generation.current += 1;
    pending.current = false;
    setBusy(false);
  }, []));

  function focusPlace(place: Place) {
    setFocus((previous) => ({ place, revision: (previous?.revision ?? 0) + 1 }));
  }

  function selectPlace(place: Place) {
    focusPlace(place);
    setPinLabel(place.label);
    onMove(place.point);
  }

  async function search() {
    if (disabled || pending.current || term.length < 2) return;
    Keyboard.dismiss();
    const ticket = ++generation.current;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const found = await session.authorized((access) => api.placeSearch(access, term));
      if (ticket !== generation.current) return;
      const places = found.map((place) => ({ ...place, point: pinPoint(place.point) }));
      setResults(places);
      if (places[0]) focusPlace(places[0]);
      else setError('No matching places. Try another search or tap the map.');
    } catch (failure) {
      if (ticket === generation.current) setError(authMessage(failure));
    } finally {
      if (ticket === generation.current) {
        pending.current = false;
        setBusy(false);
      }
    }
  }

  const pins = results.flatMap((place, index) =>
    place.point.latitude === point?.latitude && place.point.longitude === point?.longitude
      ? [] : [{ ...place, id: String(index) }]);

  return <>
    <Field label="Search for a city or area" hideLabel placeholder="Search for a city or area" value={query}
      onChangeText={setQuery} editable={!disabled && !busy} returnKeyType="search" maxLength={100}
      onSubmitEditing={() => void search()} />
    <Button label="Search" secondary busy={busy} disabled={disabled || term.length < 2} onPress={() => void search()} />
    {error && <Message tone="error">{error}</Message>}
    {results.length > 0 && !error && <Copy>Choose a result, then place the pin at the pickup entrance.</Copy>}
    <GeographyMap centre={mapCentre} pins={pins} cameraRevision={focus?.revision ?? 0}
      zoomSpan={focus ? 0.045 : zoomSpan} onSelect={!disabled && !busy ? (id) => selectPlace(results[Number(id)]) : undefined}
      pin={{ point, label: pinLabel, onMove: disabled || busy ? undefined : (coordinates) => {
        setPinLabel(undefined);
        onMove(coordinates);
      } }} />
    {focus && <Text style={styles.attribution} accessibilityRole="link" onPress={() => {
      void Linking.openURL('https://www.openstreetmap.org/copyright').catch(() => undefined);
    }}>{'\u00a9 OpenStreetMap contributors'}</Text>}
  </>;
}

const styles = StyleSheet.create({
  attribution: { color: colors.muted, fontSize: 12, textDecorationLine: 'underline' },
});
