import { ApiError } from './api.ts';
import type { Account, Membership, Organisation, VerificationStatus } from './auth-api.ts';
import { isOrganisationRole } from './auth-api.ts';
import { SessionError } from './session.ts';

export function authMessage(error: unknown): string {
  if (error instanceof SessionError) return error.message;
  if (error instanceof ApiError) {
    if (error.kind === 'configuration') return error.message;
    if (error.kind === 'network' || error.kind === 'timeout' || error.status === 503) {
      return 'FoodBridge is unavailable. Check the connection and try again.';
    }
    if (error.status === 401) return 'Sign-in could not be verified. Check your email and password.';
    if (error.status === 403 || error.status === 404) return 'Your account cannot access this information.';
    if (error.status === 429) return 'Too many attempts. Wait a moment and try again.';
    if (error.code === 'EMAIL_CONFLICT') return 'This email is already registered. Sign in with your account.';
    if (error.status === 409) return 'The organisation may have changed. Refresh its details and try again.';
    if (error.status === 422) return 'Check the form details and try again.';
    if (error.kind === 'invalid-response') return 'FoodBridge returned an unexpected response. Try again.';
  }
  return 'Something went wrong. Try again.';
}

export function credentialsFields(email: string, password: string, registration: boolean) {
  const cleaned = email.trim();
  const count = Array.from(password).length;
  const minimum = registration ? 8 : 1;
  return {
    email: cleaned.length > 254 || !/^[\x21-\x7e]+@[^@\s]+\.[^@\s]+$/.test(cleaned) || cleaned.split('@').length !== 2
      ? 'Enter a valid email address.' : undefined,
    password: count < minimum || count > 128 || /[\p{Cc}\p{Cs}]/u.test(password)
      ? registration ? `Use ${minimum}-128 characters without control characters.` : 'Enter a valid password.' : undefined,
  };
}

export function organisationMode(account: Account, membership: Membership | null) {
  if (!isOrganisationRole(account.role)) return 'staff';
  if (!membership) return 'onboard';
  if (membership.organisation.type !== account.role) return 'unavailable';
  return membership.membership_role === 'OWNER' ? 'owner' : 'member';
}

export const verificationLabels: Record<VerificationStatus, { title: string; detail: string }> = {
  PENDING: { title: 'Pending verification', detail: 'Your organisation is awaiting administrator review.' },
  VERIFIED: { title: 'Verified', detail: 'Your organisation has been approved.' },
  REJECTED: { title: 'Verification rejected', detail: 'Your organisation was not approved. Contact your administrator about the decision.' },
  SUSPENDED: { title: 'Suspended', detail: 'Your organisation’s access to future activity is paused.' },
};

export function recipientVerification(organisation: Organisation) {
  if (organisation.type !== 'RECIPIENT') return null;
  const state = organisation.verification_status;
  return { state, ...verificationLabels[state] };
}
