import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { Children } from 'react';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../components/real-place-picker.tsx', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
});

test('place search centres the map and waits for a user to choose the pin', async () => {
  const first = { label: 'Bhopal', point: { latitude: 23.2561, longitude: 77.4123 } };
  const alternative = { label: 'New Market', point: { latitude: 23.241, longitude: 77.402 } };
  const requests = [];
  const slots = [];
  let cursor = 0;
  let point;
  const modules = {
    'expo-router': { useFocusEffect() {} },
    'react-native': {
      Keyboard: { dismiss() {} },
      StyleSheet: { create: (styles) => styles },
      Text: 'Text',
    },
    react: {
      useCallback: (callback) => callback,
      useRef: (value) => slots[cursor++] ??= { current: value },
      useState(initial) {
        const index = cursor++;
        if (!(index in slots)) slots[index] = initial;
        return [slots[index], (value) => { slots[index] = value; }];
      },
    },
    '../constants/theme': { colors: {} },
    '../services/form-policy': { authMessage: (error) => error.message },
    '../services/session-provider': {
      useSession: () => ({
        api: { placeSearch: async (_token, term) => { requests.push(term); return [first, alternative]; } },
        session: { authorized: (request) => request('test-token') },
      }),
    },
    './form': { Button: 'Button', Copy: 'Copy', Field: 'Field', Message: 'Message' },
    './geography-map': { GeographyMap: 'Map' },
  };
  const exports = {};
  new Function('require', 'exports', outputText)((id) => modules[id] ?? require(id), exports);

  function render() {
    cursor = 0;
    return Children.toArray(exports.RealPlacePicker({
      centre: { latitude: 20, longitude: 79 }, point, onMove: (chosen) => { point = chosen; },
    }).props.children);
  }

  const field = render().find(({ type }) => type === 'Field');
  assert.equal(field.props.hideLabel, true);
  field.props.onChangeText('  Bhopal  ');
  render().find(({ type }) => type === 'Button').props.onPress();
  await new Promise(setImmediate);

  const ui = render();
  assert.deepEqual(requests, ['Bhopal']);
  assert.deepEqual(ui.filter(({ type }) => type === 'Button').map(({ props }) => props.label), ['Search']);
  const map = ui.find(({ type }) => type === 'Map').props;
  assert.deepEqual(map.centre, first.point);
  assert.equal(map.pin.point, undefined);
  assert.deepEqual(map.pins, [{ id: '0', ...first }, { id: '1', ...alternative }]);
  map.onSelect('1');
  const changed = render().find(({ type }) => type === 'Map').props;
  assert.deepEqual(changed.pin.point, alternative.point);
  assert.equal(changed.pin.label, alternative.label);
});
