import { useEffect, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import MapView, { Marker, PROVIDER_GOOGLE } from 'react-native-maps';

import { colors } from '../constants/theme';
import type { GeoPoint } from '../services/geography-contracts';
import { Button, Copy, Message } from './form';

export type MapPin = { id: string; label: string; point: GeoPoint };

function closest(pins: readonly MapPin[], point: GeoPoint) {
  let found: MapPin | undefined;
  let best = Infinity;
  for (const pin of pins) {
    const distance = (point.latitude - pin.point.latitude) ** 2 + (point.longitude - pin.point.longitude) ** 2;
    if (distance < best) { found = pin; best = distance; }
  }
  return found;
}

export function GeographyMap({ centre, pins, selected, onSelect, pick = false }: {
  centre: GeoPoint; pins: readonly MapPin[]; selected?: string; onSelect: (id: string) => void; pick?: boolean;
}) {
  const [schematic, setSchematic] = useState(Platform.OS !== 'android');
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [pinRevision, setPinRevision] = useState(0);
  useEffect(() => {
    if (loaded || schematic) return;
    const timer = setTimeout(() => { setFailed(true); setSchematic(true); }, 15000);
    return () => clearTimeout(timer);
  }, [loaded, schematic]);

  function move(point: GeoPoint) {
    const nearest = closest(pins, point);
    if (nearest) onSelect(nearest.id);
  }

  if (schematic) return <>
    {failed && <Message>Map tiles are unavailable. The schematic and manual controls are available.</Message>}
    <Schematic centre={centre} pins={pins} selected={selected} onSelect={onSelect} />
    {Platform.OS === 'android' && <Button label="Try native map" secondary onPress={() => {
      setLoaded(false); setFailed(false); setSchematic(false);
    }} />}
  </>;

  return <>
    <View style={styles.frame}>
      <MapView style={StyleSheet.absoluteFill} provider={PROVIDER_GOOGLE}
        initialRegion={{ ...centre, latitudeDelta: pick ? 0.045 : 0.42, longitudeDelta: pick ? 0.045 : 0.42 }}
        onMapLoaded={() => setLoaded(true)}
        onPress={pick ? (event) => move(event.nativeEvent.coordinate) : undefined}
        moveOnMarkerPress={false} toolbarEnabled={false} showsMyLocationButton={false}>
        {pins.map((pin) => <Marker key={pick ? `${pin.id}/${pinRevision}` : pin.id} title={pin.label} coordinate={pin.point}
          draggable={pick && selected === pin.id} onDragEnd={pick ? (event) => {
            move(event.nativeEvent.coordinate);
            setPinRevision((current) => current + 1);
          } : undefined}
          pinColor={selected === pin.id ? colors.primaryDark : '#A34625'} onPress={() => onSelect(pin.id)} />)}
      </MapView>
    </View>
    <Button label="Use schematic map" secondary onPress={() => setSchematic(true)} />
  </>;
}

function Schematic({ centre, pins, selected, onSelect }: {
  centre: GeoPoint; pins: readonly MapPin[]; selected?: string; onSelect: (id: string) => void;
}) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  const latitude = pins.map((pin) => pin.point.latitude);
  const longitude = pins.map((pin) => pin.point.longitude);
  const north = Math.max(centre.latitude + 0.004, ...latitude);
  const south = Math.min(centre.latitude - 0.004, ...latitude);
  const east = Math.max(centre.longitude + 0.004, ...longitude);
  const west = Math.min(centre.longitude - 0.004, ...longitude);
  return <>
    <Copy>Schematic map</Copy>
    <View style={styles.schematic} onLayout={({ nativeEvent: { layout } }) => setSize({ width: layout.width, height: layout.height })}>
      <View accessible={false} style={styles.schematicHorizontal} />
      <View accessible={false} style={styles.schematicVertical} />
      {size.width > 60 && pins.map((pin, index) => <Pressable key={pin.id} accessibilityRole="button"
        accessibilityLabel={pin.label} accessibilityState={{ selected: selected === pin.id }}
        onPress={() => onSelect(pin.id)} style={[styles.schematicPin,
          selected === pin.id && styles.selectedPin, {
            left: 8 + (size.width - 60) * (pin.point.longitude - west) / (east - west),
            top: 8 + (size.height - 60) * (north - pin.point.latitude) / (north - south),
          }]}>
        <Text style={selected === pin.id ? styles.selectedText : styles.pinText}>{index + 1}</Text>
      </Pressable>)}
    </View>
    {pins.map((pin, index) => <Button key={pin.id} label={`${index + 1}. ${pin.label}`} secondary
      onPress={() => onSelect(pin.id)} />)}
  </>;
}

const styles = StyleSheet.create({
  frame: { height: 300, backgroundColor: colors.soft, borderWidth: 1, borderColor: colors.border },
  schematic: { height: 220, backgroundColor: colors.soft, borderWidth: 1, borderColor: colors.border },
  schematicHorizontal: { position: 'absolute', top: '50%', width: '100%', borderTopWidth: 1, borderColor: colors.border },
  schematicVertical: { position: 'absolute', left: '50%', height: '100%', borderLeftWidth: 1, borderColor: colors.border },
  schematicPin: { position: 'absolute', height: 44, width: 44, borderRadius: 22, borderWidth: 1,
    backgroundColor: colors.surface, borderColor: colors.primaryDark, alignItems: 'center', justifyContent: 'center' },
  selectedPin: { backgroundColor: colors.primaryDark },
  selectedText: { color: '#fff', fontWeight: '700' },
  pinText: { color: colors.primaryDark, fontWeight: '700' },
});
