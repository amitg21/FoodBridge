import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { Children } from 'react';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../components/geography-map.maplibre.tsx', import.meta.url), 'utf8');
const { outputText, diagnostics } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  reportDiagnostics: true,
});
assert.deepEqual(diagnostics, []);

function renderMap(props) {
  let cursor = 0;
  let effects;
  const slots = [];
  const jumps = [];
  const modules = {
    '@maplibre/maplibre-react-native': { Camera: 'Camera', Map: 'Map', GeoJSONSource: 'Source', Layer: 'Layer', ViewAnnotation: 'ViewAnnotation' },
    react: {
      useEffect(effect, dependencies) {
        const index = cursor++;
        const previous = slots[index];
        if (previous?.every((value, position) => Object.is(value, dependencies[position]))) return;
        slots[index] = dependencies;
        effects.push(effect);
      },
      useMemo: (compute) => compute(),
      useRef: () => slots[cursor++] ??= { current: { jumpTo: (target) => jumps.push(target) } },
      useState(initial) {
        const index = cursor++;
        if (!(index in slots)) slots[index] = typeof initial === 'function' ? initial() : initial;
        return [slots[index], (value) => { slots[index] = value; }];
      },
    },
    'react-native': { Platform: { OS: 'android' }, Pressable: 'Pressable', StyleSheet: { create: (styles) => styles }, View: 'View' },
    '../constants/theme': { colors: {} },
    './form': { Button: 'Button', Message: 'Message' },
  };
  const exports = {};
  new Function('require', 'exports', 'setTimeout', 'clearTimeout', outputText)(
    (name) => modules[name] ?? require(name), exports, () => 0, () => {},
  );
  const render = (nextProps = props) => {
    cursor = 0;
    effects = [];
    const frame = exports.GeographyMap(nextProps);
    for (const effect of effects) effect();
    return frame.props.children;
  };
  return { render, jumps };
}

const centre = { latitude: 23.26, longitude: 77.42 };
const event = { nativeEvent: { lngLat: [77.43, 23.24] } };

test('MapLibre map and annotation events return FoodBridge coordinates in the right order', () => {
  const moves = [];
  const { render } = renderMap({ centre, pins: [], pin: { point: centre, onMove: (next) => moves.push(next) } });
  const map = render();
  const [camera, , annotation] = Children.toArray(map.props.children);
  assert.deepEqual(camera.props.initialViewState.center, [77.42, 23.26]);
  assert.deepEqual(annotation.props.lngLat, [77.42, 23.26]);
  assert.equal(annotation.props.draggable, true);
  assert.equal(map.props.attribution, true);
  assert.equal(map.props.dragPan, true);
  assert.equal(map.props.touchZoom, true);
  map.props.onPress({ nativeEvent: { ...event.nativeEvent, features: [{ properties: { pinId: 'west' } }] } });
  map.props.onPress(event);
  annotation.props.onDragEnd(event);
  assert.deepEqual(moves, Array(2).fill({ latitude: 23.24, longitude: 77.43 }));
});

test('selecting a discovery marker reports its group ID without enabling coordinate edits', () => {
  const selections = [];
  const props = { centre, pins: [{ id: 'west', label: 'West demo area', point: centre }],
    selected: 'west', onSelect: (id) => selections.push(id) };
  const { render } = renderMap(props);
  const map = render();
  const [, marker] = Children.toArray(map.props.children);
  assert.equal(marker.type, 'Source');
  assert.equal(marker.props.children.props.type, 'circle');
  assert.equal(marker.props.data.features[0].properties.selected, true);
  const select = (id) => marker.props.onPress({
    nativeEvent: { features: [{ properties: { pinId: id } }] },
    stopPropagation() { selections.push('stopped'); },
  });
  select('gone');
  select('west');
  assert.deepEqual(selections, ['stopped', 'stopped', 'west']);
  assert.equal(map.props.onPress, undefined);
});

test('search moves the loaded camera without moving it on marker updates', () => {
  const props = { centre, pins: [] };
  const { render, jumps } = renderMap(props);
  const initial = render();
  initial.props.onDidFinishLoadingMap();
  render();
  assert.equal(jumps.length, 1);
  const search = { ...props, centre: { latitude: 23.51, longitude: 76.88 }, zoomSpan: 0.045, cameraRevision: 1 };
  const updated = render(search);
  const [initialCamera] = Children.toArray(initial.props.children);
  const [updatedCamera] = Children.toArray(updated.props.children);
  assert.equal(updatedCamera.props.initialViewState, initialCamera.props.initialViewState);
  assert.equal(initial.key, updated.key);
  assert.deepEqual(jumps[1], { center: [76.88, 23.51], zoom: Math.log2(240 / 0.045) });
  render({ ...search, selected: 'west' });
  assert.equal(jumps.length, 2);
  render({ ...search, cameraRevision: 2 });
  assert.equal(jumps.length, 3);
});

test('failed style load exposes the existing discovery fallback and retry', () => {
  const { render } = renderMap({ centre, pins: [] });
  render().props.onDidFailLoadingMap();
  const [message, retry] = Children.toArray(render());
  assert.equal(message.props.children, 'Map unavailable. See the results below.');
  retry.props.onPress();
  assert.equal(render().type, 'Map');
});
