import { Camera, GeoJSONSource, Layer, Map, ViewAnnotation } from '@maplibre/maplibre-react-native';
import type { CameraRef } from '@maplibre/maplibre-react-native';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Platform, StyleSheet, View } from 'react-native';

import { colors } from '../constants/theme';
import type { GeoPoint } from '../services/geography-contracts';
import { Button, Message } from './form';
import type { GeographyMapProps } from './geography-map';

const mapStyle = 'https://tiles.openfreemap.org/styles/liberty';

function lngLat(point: GeoPoint): [number, number] {
  return [point.longitude, point.latitude];
}

function geoPoint([longitude, latitude]: readonly number[]): GeoPoint {
  return { latitude, longitude };
}

export function GeographyMap({ centre, pins, selected, onSelect, pin, zoomSpan, cameraRevision }: GeographyMapProps) {
  const supported = Platform.OS === 'android';
  const camera = useRef<CameraRef>(null);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const onMove = pin?.onMove;
  const { latitude, longitude } = centre;
  const zoom = Math.log2(240 / (zoomSpan ?? (pin ? 0.045 : 0.42)));
  const [initialViewState] = useState(() => ({ center: lngLat(centre), zoom }));
  const data = useMemo<GeoJSON.FeatureCollection<GeoJSON.Point>>(() => ({
    type: 'FeatureCollection',
    features: pins.map(({ id, label, point }) => ({
      type: 'Feature',
      id,
      properties: { pinId: id, label, selected: id === selected },
      geometry: { type: 'Point', coordinates: lngLat(point) },
    })),
  }), [pins, selected]);

  useEffect(() => {
    if (!supported || loaded || failed) return;
    const timer = setTimeout(() => setFailed(true), 15000);
    return () => clearTimeout(timer);
  }, [supported, loaded, failed]);

  useEffect(() => {
    if (loaded && !failed) camera.current?.jumpTo({ center: [longitude, latitude], zoom });
  }, [loaded, failed, longitude, latitude, zoom, cameraRevision]);

  if (!supported || failed) return <>
    <Message>{pin?.onMove ? 'Map unavailable. Retry to choose a new location.' :
      pin ? 'Map preview unavailable.' : 'Map unavailable. See the results below.'}</Message>
    {supported && <Button label="Retry map" secondary onPress={() => {
      setLoaded(false);
      setFailed(false);
    }} />}
  </>;

  return (
    <View style={styles.frame}>
      <Map style={StyleSheet.absoluteFill} mapStyle={mapStyle} androidView="texture" attribution dragPan touchZoom
        onDidFinishLoadingMap={() => setLoaded(true)} onDidFailLoadingMap={() => setFailed(true)}
        onPress={onMove && ((event) => {
          if ('features' in event.nativeEvent && event.nativeEvent.features.length) return;
          onMove(geoPoint(event.nativeEvent.lngLat));
        })}>
        <Camera ref={camera} initialViewState={initialViewState} />
        <GeoJSONSource id="foodbridge-markers" data={data} onPress={onSelect && ((event) => {
          event.stopPropagation();
          const id = event.nativeEvent.features[0]?.properties?.pinId;
          if (typeof id === 'string' && pins.some((marker) => marker.id === id)) onSelect(id);
        })}>
          <Layer type="circle" id="foodbridge-marker-circles" style={{
            circleRadius: 10,
            circleStrokeWidth: 2,
            circleStrokeColor: colors.surface,
            circleColor: ['case', ['==', ['get', 'selected'], true], colors.primaryDark, '#A34625'],
            circleSortKey: ['case', ['==', ['get', 'selected'], true], 1, 0],
          }} />
        </GeoJSONSource>
        {pin?.point && <ViewAnnotation id="selected-pin" title={pin.label ?? 'Selected location'}
          lngLat={lngLat(pin.point)} anchor="center" draggable={!!onMove}
          onPress={(event) => event.stopPropagation()}
          onDragEnd={onMove && ((event) => onMove(geoPoint(event.nativeEvent.lngLat)))}>
          <View collapsable={false} style={styles.selectedPin} />
        </ViewAnnotation>}
      </Map>
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { height: 300, overflow: 'hidden', backgroundColor: colors.soft, borderWidth: 1, borderColor: colors.border },
  selectedPin: { width: 30, height: 30, borderRadius: 15, borderWidth: 2, borderColor: colors.surface, backgroundColor: colors.primaryDark },
});
