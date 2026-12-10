import { ApiError } from './api.ts';
import { SessionError } from './session.ts';

const responses = {
  INVALID_CREDENTIALS: [401, 'Sign in again to continue.', 'refresh-access'],
  FORBIDDEN: [403, 'This action is unavailable for your account.', 'refresh-access'],
  NOT_FOUND: [404, 'This item is unavailable.', 'refresh-access'],
  INVALID_INPUT: [422, 'Check the entered values and try again.', 'review'],
  REQUEST_TOO_LARGE: [413, 'Shorten the submitted text and try again.', 'review'],
  ORGANISATION_STATE_CONFLICT: [409, 'Refresh your organisation status before continuing.', 'refresh-access'],
  DONATION_STATE_CONFLICT: [409, 'Refresh the donation to check its current state.', 'refresh-detail'],
  DONATION_QUANTITY_CONFLICT: [409, 'The donation quantities changed. Refresh the donation.', 'refresh-detail'],
  RESERVATION_STATE_CONFLICT: [409, 'This pickup is no longer available for that action.', 'refresh-detail'],
  RESERVATION_QUANTITY_CONFLICT: [409, 'Fewer servings are available. Choose a new quantity.', 'refresh-detail'],
  ACTIVE_RESERVATION_CONFLICT: [409, 'Your organisation already has an active pickup for this donation.', 'refresh-detail'],
  OTP_STALE: [409, 'The pickup code changed. Refresh before trying again.', 'refresh-detail'],
  OTP_EXPIRED: [409, 'The code expired. Ask the donor for a new code.', 'refresh-detail'],
  OTP_INVALID: [422, 'The pickup code is incorrect.', 'review'],
  OTP_ATTEMPT_LIMIT: [429, 'Too many incorrect codes. Wait before trying again.', 'wait'],
  OTP_ISSUE_LIMIT: [429, 'Too many codes were issued. Wait before generating another.', 'wait'],
  REQUEST_STATE_CONFLICT: [409, 'Refresh the request to check its current state.', 'refresh-detail'],
  REQUEST_QUANTITY_CONFLICT: [409, 'The request quantities changed. Refresh the request.', 'refresh-detail'],
  OPEN_REQUEST_CONFLICT: [409, 'This location already has an open request. Refresh or choose another owned location.', 'refresh-locations'],
  IDEMPOTENCY_CONFLICT: [409, 'Check the current records before attempting this change again.', 'reconcile'],
  RATE_LIMITED: [429, 'Wait before trying again.', 'wait'],
  DEPENDENCY_UNAVAILABLE: [503, 'The service is temporarily unavailable.', 'retry-read'],
} as const;

type Code = keyof typeof responses;
export type SupplyDemandError = {
  code: Code | 'configuration' | 'network' | 'timeout' | 'invalid-response' | 'session' | 'unknown';
  message: string;
  action: typeof responses[Code][2];
};

export function supplyDemandError(error: unknown): SupplyDemandError {
  if (error instanceof ApiError) {
    const key = error.code;
    if (key && Object.hasOwn(responses, key)) {
      const code = key as Code;
      const [status, message, action] = responses[code];
      if (error.status === status) return { code, message, action };
    }
    switch (error.kind) {
      case 'configuration': return { code: 'configuration', message: 'Check the app’s API configuration.', action: 'review' } as const;
      case 'network': return { code: 'network', message: 'The API could not be reached.', action: 'retry-read' } as const;
      case 'timeout': return { code: 'timeout', message: 'The API request timed out.', action: 'retry-read' } as const;
      case 'invalid-response': return { code: 'invalid-response', message: 'The API returned an unexpected response.', action: 'retry-read' } as const;
    }
  }
  if (error instanceof SessionError) {
    return { code: 'session', message: 'Check your session before continuing.', action: 'refresh-access' } as const;
  }
  return { code: 'unknown', message: 'The action could not be confirmed.', action: 'review' } as const;
}

export function mayHaveCommitted(error: unknown) {
  if (!(error instanceof ApiError)) return true;
  if (error.kind === 'configuration') return false;
  if (error.kind !== 'http') return true;
  const code = supplyDemandError(error).code;
  return code === 'unknown' || code === 'DEPENDENCY_UNAVAILABLE' || code === 'IDEMPOTENCY_CONFLICT';
}

export function losesReadScope(error: unknown) {
  return error instanceof SessionError ||
    (error instanceof ApiError && (error.status === 401 || error.status === 403 || error.status === 404));
}
