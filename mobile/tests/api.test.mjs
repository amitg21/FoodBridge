import assert from 'node:assert/strict';
import { test } from 'node:test';

import { checkConnection, createApiClient } from '../services/api.ts';

const baseUrl = 'http://127.0.0.1:8000/api/v1';
const healthy = { status: 'ok' };

test('requests a typed endpoint with the configured base and JSON accept header', async () => {
  const client = createApiClient(`${baseUrl}/`, {
    fetcher: async (url, options) => {
      assert.equal(url, `${baseUrl}/health`);
      assert.equal(options.headers.get('Accept'), 'application/json');
      return Response.json(healthy);
    },
  });
  assert.equal(await client.request('/health', (payload) => payload.status), 'ok');
});

test('rejects missing URLs and URLs with embedded credentials or a different prefix', () => {
  for (const value of [undefined, 'https://server.invalid', 'http://demo@localhost/api/v1']) {
    assert.throws(() => createApiClient(value), { name: 'ApiError', kind: 'configuration' });
  }
});

test('time limit includes response decoding and aborts the fetch', async () => {
  let signal;
  const client = createApiClient(baseUrl, {
    timeoutMs: 20,
    fetcher: async (_, options) => {
      signal = options.signal;
      return new Response(new ReadableStream());
    },
  });
  await assert.rejects(client.request('/health', (payload) => payload), { kind: 'timeout' });
  assert.equal(signal.aborted, true);
});

test('rejects non-JSON success responses', async () => {
  const client = createApiClient(baseUrl, { fetcher: async () => new Response('<html>') });
  await assert.rejects(client.request('/health', (payload) => payload), {
    name: 'ApiError',
    kind: 'invalid-response',
  });
});

test('reports connected and ready after validating both responses', async (context) => {
  const fetch = context.mock.method(globalThis, 'fetch', async () => Response.json(healthy));

  assert.deepEqual(await checkConnection(baseUrl), { backend: 'connected', database: 'ready' });
  assert.deepEqual(fetch.mock.calls.map(({ arguments: [url] }) => url), [`${baseUrl}/health`, `${baseUrl}/ready`]);
});

test('distinguishes a database 503 from an unreachable backend', async (context) => {
  context.mock.method(globalThis, 'fetch', async (url) => {
    if (url.endsWith('/health')) return Response.json(healthy);
    return Response.json({ error: { code: 'DEPENDENCY_UNAVAILABLE' } }, { status: 503 });
  });

  assert.deepEqual(await checkConnection(baseUrl), { backend: 'connected', database: 'unavailable' });
});

test('reports network failure without requesting readiness', async (context) => {
  const fetch = context.mock.method(globalThis, 'fetch', async () => {
    throw new TypeError('offline');
  });

  assert.deepEqual(await checkConnection(baseUrl), { backend: 'unreachable', database: 'unchecked' });
  assert.equal(fetch.mock.callCount(), 1);
});

test('does not treat a malformed readiness payload as ready', async (context) => {
  context.mock.method(globalThis, 'fetch', async (url) =>
    Response.json(url.endsWith('/health') ? healthy : { status: true }));

  assert.deepEqual(await checkConnection(baseUrl), { backend: 'connected', database: 'unknown' });
});
