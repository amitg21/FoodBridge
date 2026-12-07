type ApiErrorKind = 'configuration' | 'network' | 'timeout' | 'invalid-response' | 'http';

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;
  readonly code?: string;

  constructor(kind: ApiErrorKind, message: string, status?: number, code?: string) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
    this.code = code;
  }
}

type Transport = 'diagnostic' | 'loopback' | 'https';
export type ResponseMetadata = { status: number; headers: Headers };

function normalizeBaseUrl(value: string | undefined, transport: Transport): string {
  const baseUrl = value?.trim().replace(/\/$/, '') ?? '';
  const match = /^https?:\/\/(?:[a-z0-9.-]+|\[[0-9a-f:]+\])(?::(\d{1,5}))?\/api\/v1$/i.exec(baseUrl);
  if (!match || (match[1] && (Number(match[1]) === 0 || Number(match[1]) > 65535))) {
    throw new ApiError(
      'configuration',
      'Set EXPO_PUBLIC_API_BASE_URL to an HTTP(S) URL ending in /api/v1.',
    );
  }
  if (baseUrl.toLowerCase().startsWith('http:') && transport !== 'diagnostic') {
    const loopback = /^http:\/\/(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?\/api\/v1$/i.test(baseUrl);
    if (transport !== 'loopback' || !loopback) {
      throw new ApiError('configuration', 'Use an HTTPS API URL or the development USB loopback connection.');
    }
  }
  return baseUrl;
}

function errorCode(payload: unknown): string | undefined {
  if (typeof payload !== 'object' || payload === null || !('error' in payload)) return;
  const error = payload.error;
  if (typeof error !== 'object' || error === null || !('code' in error)) return;
  return typeof error.code === 'string' ? error.code : undefined;
}

export function createApiClient(
  configuredUrl: string | undefined,
  { timeoutMs = 5000, fetcher = fetch, transport = 'diagnostic' }: {
    timeoutMs?: number; fetcher?: typeof fetch; transport?: Transport;
  } = {},
) {
  const baseUrl = normalizeBaseUrl(configuredUrl, transport);

  async function request<T>(
    path: `/${string}`,
    decode: (payload: unknown, metadata: ResponseMetadata) => T,
    options?: Omit<RequestInit, 'signal'>,
  ): Promise<T> {
    const controller = new AbortController();
    const headers = new Headers(options?.headers);
    if (!headers.has('Accept')) headers.set('Accept', 'application/json');

    let timer: ReturnType<typeof setTimeout> | undefined;
    const deadline = new Promise<never>((_, reject) => {
      timer = setTimeout(() => {
        reject(new ApiError('timeout', 'The API request timed out.'));
        controller.abort();
      }, timeoutMs);
    });

    async function send(): Promise<T> {
      let response: Response;
      try {
        response = await fetcher(`${baseUrl}${path}`, {
          ...options,
          credentials: 'omit',
          redirect: 'error',
          headers,
          signal: controller.signal,
        });
      } catch {
        throw new ApiError('network', 'The API could not be reached.');
      }

      function decodeSuccess(payload: unknown): T {
        try {
          return decode(payload, { status: response.status, headers: response.headers });
        } catch {
          throw new ApiError('invalid-response', 'The API returned an unexpected response.');
        }
      }

      if (response.status === 204 || response.status === 205) return decodeSuccess(undefined);

      let payload: unknown;
      try {
        payload = await response.json();
      } catch {
        if (response.ok) throw new ApiError('invalid-response', 'The API did not return valid JSON.');
      }

      if (!response.ok) {
        throw new ApiError(
          'http',
          `The API returned HTTP ${response.status}.`,
          response.status,
          errorCode(payload),
        );
      }
      return decodeSuccess(payload);
    }

    try {
      return await Promise.race([deadline, send()]);
    } finally {
      clearTimeout(timer);
    }
  }

  return { request };
}

function decodeStatus(payload: unknown): 'ok' {
  if (typeof payload === 'object' && payload !== null && 'status' in payload && payload.status === 'ok') {
    return 'ok';
  }
  throw new ApiError('invalid-response', 'The API returned an unexpected status response.');
}

export type ConnectionStatus =
  | { backend: 'connected'; database: 'ready' | 'unavailable' | 'unknown' }
  | { backend: 'unreachable' | 'unconfigured' | 'unexpected-response'; database: 'unchecked' };

export async function checkConnection(configuredUrl: string | undefined): Promise<ConnectionStatus> {
  let client: ReturnType<typeof createApiClient>;
  try {
    client = createApiClient(configuredUrl);
    await client.request('/health', decodeStatus);
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.kind === 'configuration') return { backend: 'unconfigured', database: 'unchecked' };
      if (error.kind === 'network' || error.kind === 'timeout') {
        return { backend: 'unreachable', database: 'unchecked' };
      }
    }
    return { backend: 'unexpected-response', database: 'unchecked' };
  }

  try {
    await client.request('/ready', decodeStatus);
    return { backend: 'connected', database: 'ready' };
  } catch (error) {
    const unavailable =
      error instanceof ApiError && error.status === 503 && error.code === 'DEPENDENCY_UNAVAILABLE';
    return { backend: 'connected', database: unavailable ? 'unavailable' : 'unknown' };
  }
}
