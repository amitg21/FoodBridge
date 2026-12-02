import { ApiError } from './api.ts';
import { isRefreshToken } from './auth-api.ts';
import type { Account, AuthApi, Credentials, TokenPair } from './auth-api.ts';

export type SessionStorage = {
  read(): Promise<string | null>;
  write(refreshToken: string): Promise<void>;
  clear(): Promise<void>;
};

export type SessionState =
  | { status: 'restoring' }
  | { status: 'signed-out'; notice?: string }
  | { status: 'signed-in'; account: Account };

export function navigationAccess(state: SessionState) {
  return { auth: state.status === 'signed-out', app: state.status === 'signed-in' };
}

export class SessionError extends Error {}

const storageUnavailable = 'Secure storage is unavailable. Check your device and sign in again.';
const sessionEnded = 'Your session ended. Sign in again.';
const interruptedRefresh = 'Session renewal could not be confirmed. Reconnect and sign in again.';

function isUnauthorized(error: unknown) {
  return error instanceof ApiError && error.status === 401;
}

type SessionApi = Pick<AuthApi, 'login' | 'refresh' | 'logout' | 'currentUser'>;

// A refresh transport failure (including a lost response) may mean the token was consumed.
// A 503 is also treated conservatively because the client cannot verify the outcome.
export function createSession(api: SessionApi, storage: SessionStorage) {
  let state: SessionState = { status: 'restoring' };
  let generation = 0;
  let pair: TokenPair | undefined;
  let restoration: Promise<void> | undefined;
  let refreshFlight: { generation: number; operation: Promise<TokenPair> } | undefined;
  let storageTail: Promise<unknown> = Promise.resolve();
  const listeners = new Set<() => void>();

  function publish(next: SessionState) {
    state = next;
    for (const notify of listeners) notify();
  }

  function assertCurrent(expected: number) {
    if (expected !== generation) throw new SessionError(sessionEnded);
  }

  function storageOperation<T>(expected: number, operation: () => Promise<T>) {
    const task = storageTail.then(async () => {
      assertCurrent(expected);
      try {
        return await operation();
      } catch {
        throw new SessionError(storageUnavailable);
      }
    });
    storageTail = task.catch(() => undefined);
    return task;
  }

  async function revoke(tokens: TokenPair) {
    await api.logout(tokens.access_token, tokens.refresh_token);
  }

  async function end(expected: number, message?: string, revokePair?: TokenPair) {
    if (expected !== generation) return;
    const ending = ++generation;
    pair = undefined;
    publish({ status: 'signed-out', notice: message });
    const [local, remote] = await Promise.allSettled([
      storageOperation(ending, () => storage.clear()),
      revokePair ? revoke(revokePair) : Promise.resolve(),
    ]);
    if (ending !== generation) return;
    if (local.status === 'rejected') {
      publish({ status: 'signed-out', notice: 'Signed out in this app. Secure storage could not be cleared. Clear the app data if the problem persists.' });
    } else if (remote.status === 'rejected' && !message) {
      publish({ status: 'signed-out', notice: 'Signed out on this device. The server could not confirm session revocation.' });
    }
  }

  async function persist(expected: number, tokens: TokenPair) {
    await storageOperation(expected, () => storage.write(tokens.refresh_token));
    assertCurrent(expected);
  }

  async function establish(expected: number, obtain: () => Promise<TokenPair>, failureNotice?: string) {
    let issued: TokenPair | undefined;
    try {
      issued = await obtain();
      assertCurrent(expected);
      const account = await api.currentUser(issued.access_token);
      assertCurrent(expected);
      await persist(expected, issued);
      pair = issued;
      publish({ status: 'signed-in', account });
    } catch (error) {
      if (generation === expected) {
        const notice = error instanceof SessionError ? error.message : failureNotice;
        await end(expected, notice, issued);
      } else if (issued) {
        void revoke(issued).catch(() => undefined);
      }
      throw error;
    }
  }

  function restore() {
    if (restoration) return restoration;
    if (state.status !== 'restoring') return Promise.resolve();
    const expected = generation;
    restoration = (async () => {
      try {
        const token = await storageOperation(expected, storage.read);
        assertCurrent(expected);
        if (token === null) {
          publish({ status: 'signed-out' });
          return;
        }
        if (!isRefreshToken(token)) {
          await end(expected, sessionEnded);
          return;
        }
        await establish(expected, async () => {
          // Remove the old token before transmission. A failed or interrupted rotation
          // cannot leave a token on disk that the server may already have revoked.
          await storageOperation(expected, storage.clear);
          assertCurrent(expected);
          try {
            return await api.refresh(token);
          } catch (error) {
            throw new SessionError(isUnauthorized(error) ? sessionEnded : interruptedRefresh);
          }
        }, interruptedRefresh);
      } catch {
        if (expected === generation) await end(expected, storageUnavailable);
      }
    })();
    return restoration;
  }

  function login(credentials: Credentials) {
    const expected = ++generation;
    const previous = pair;
    pair = undefined;
    if (state.status !== 'signed-out') publish({ status: 'signed-out' });
    if (previous) void revoke(previous).catch(() => undefined);
    return establish(expected, async () => {
      await storageOperation(expected, storage.clear);
      assertCurrent(expected);
      return api.login(credentials);
    });
  }

  function refresh(expected: number, current: TokenPair, accountId: string) {
    if (refreshFlight?.generation === expected) return refreshFlight.operation;
    let issued: TokenPair | undefined;
    const operation = (async () => {
      try {
        await storageOperation(expected, storage.clear);
        assertCurrent(expected);
        issued = await api.refresh(current.refresh_token);
        assertCurrent(expected);
        const account = await api.currentUser(issued.access_token);
        assertCurrent(expected);
        if (account.id !== accountId) throw new SessionError(sessionEnded);
        await persist(expected, issued);
        pair = issued;
        publish({ status: 'signed-in', account });
        return issued;
      } catch (error) {
        const notice = error instanceof SessionError
          ? error.message : isUnauthorized(error) ? sessionEnded : interruptedRefresh;
        if (generation === expected) await end(expected, notice, issued ?? current);
        else if (issued) void revoke(issued).catch(() => undefined);
        throw new SessionError(notice);
      }
    })().finally(() => {
      if (refreshFlight?.operation === operation) refreshFlight = undefined;
    });
    refreshFlight = { generation: expected, operation };
    return operation;
  }

  async function authorized<T>(request: (accessToken: string) => Promise<T>): Promise<T> {
    const expected = generation;
    if (state.status !== 'signed-in' || !pair) throw new SessionError(sessionEnded);
    const accountId = state.account.id;
    const pending = refreshFlight?.generation === expected ? refreshFlight.operation : undefined;
    const first = pending ? await pending : pair;
    assertCurrent(expected);
    try {
      const result = await request(first.access_token);
      assertCurrent(expected);
      return result;
    } catch (error) {
      assertCurrent(expected);
      if (!isUnauthorized(error)) throw error;
      if (pending) {
        // This request already used the replacement token from the shared rotation.
        if (pair === first && refreshFlight?.generation !== expected) {
          await end(expected, sessionEnded, first);
        }
        throw error;
      }
    }

    const next = refreshFlight?.generation === expected
      ? await refreshFlight.operation
      : pair && pair !== first ? pair : await refresh(expected, first, accountId);
    assertCurrent(expected);
    try {
      const result = await request(next.access_token);
      assertCurrent(expected);
      return result;
    } catch (error) {
      assertCurrent(expected);
      if (isUnauthorized(error) && pair === next && refreshFlight?.generation !== expected) {
        await end(expected, sessionEnded, next);
      }
      throw error;
    }
  }

  return {
    getSnapshot: () => state,
    subscribe(notify: () => void) {
      listeners.add(notify);
      return () => { listeners.delete(notify); };
    },
    restore,
    login,
    authorized,
    logout: () => end(generation, undefined, pair),
  };
}

export type Session = ReturnType<typeof createSession>;
