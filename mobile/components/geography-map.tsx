import { useEffect, useState } from 'react';
import { Platform, StyleSheet, View } from 'react-native';
import MapView, { Marker, PROVIDER_GOOGLE } from 'react-native-maps';

import { colors } from '../constants/theme';
import type { GeoPoint } from '../services/geography-contracts';
import { Button, Message } from './form';

export type MapPin = { id: string; label: string; point: GeoPoint };

export type GeographyMapProps = {
  centre: GeoPoint; pins: readonly MapPin[]; selected?: string; onSelect?: (id: string) => void;
  pin?: { point?: GeoPoint; label?: string; onMove?: (point: GeoPoint) => void };
  zoomSpan?: number;
  cameraRevision?: number;
};

export function GeographyMap(props: GeographyMapProps) {
  const { centre, cameraRevision } = props;
  const key = cameraRevision === undefined ? undefined : `${centre.latitude}/${centre.longitude}/${cameraRevision}`;
  return <GoogleGeographyMap key={key} {...props} />;
}

function GoogleGeographyMap({ centre, pins, selected, onSelect, pin, zoomSpan }: GeographyMapProps) {
  const supported = Platform.OS === 'android';
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [pinRevision, setPinRevision] = useState(0);
  useEffect(() => {
    if (!supported || loaded || failed) return;
    const timer = setTimeout(() => setFailed(true), 15000);
    return () => clearTimeout(timer);
  }, [supported, loaded, failed]);

  if (!supported || failed) return <>
    <Message>{pin?.onMove ? 'Map unavailable. Retry to choose a new location.' :
      pin ? 'Map preview unavailable.' : 'Map unavailable. See the results below.'}</Message>
    {supported && <Button label="Retry map" secondary onPress={() => setFailed(false)} />}
  </>;

  return (
    <View style={styles.frame}>
      <MapView style={StyleSheet.absoluteFill} provider={PROVIDER_GOOGLE}
        initialRegion={{ ...centre, latitudeDelta: zoomSpan ?? (pin ? 0.045 : 0.42), longitudeDelta: zoomSpan ?? (pin ? 0.045 : 0.42) }}
        onMapLoaded={() => setLoaded(true)}
        onPress={pin?.onMove ? (event) => pin.onMove?.(event.nativeEvent.coordinate) : undefined}
        moveOnMarkerPress={false} toolbarEnabled={false} showsMyLocationButton={false}>
        {pins.map((marker) => <Marker key={marker.id} title={marker.label} coordinate={marker.point} stopPropagation
          pinColor={selected === marker.id ? colors.primaryDark : '#A34625'} onPress={() => onSelect?.(marker.id)} />)}
        {pin?.point && <Marker key={`selected-pin/${pinRevision}`} title={pin.label ?? 'Selected location'} coordinate={pin.point} stopPropagation
          pinColor={colors.primaryDark} draggable={!!pin.onMove} onDragEnd={(event) => {
            pin.onMove?.(event.nativeEvent.coordinate);
            setPinRevision((current) => current + 1);
          }} />}
      </MapView>
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { height: 300, backgroundColor: colors.soft, borderWidth: 1, borderColor: colors.border },
});
