import type { Account, Membership, Organisation } from './auth-api.ts';
import type { DonationDetail, FoodRequestDetail } from './supply-demand-contracts.ts';
import { compareTimestamps } from './supply-demand-time.ts';

export function isDonorActive(organisation: Organisation | undefined) {
  return organisation?.type === 'DONOR' &&
    (organisation.verification_status === 'PENDING' || organisation.verification_status === 'VERIFIED');
}

export function supplyDemandAccess(account: Account | null, membership: Membership | null, fresh: boolean) {
  const role = account?.role;
  const matching = (role === 'DONOR' || role === 'RECIPIENT') && membership?.organisation.type === role &&
    (membership.membership_role === 'OWNER' || membership.membership_role === 'MEMBER');
  const owner = fresh && matching && membership.membership_role === 'OWNER';
  const status = membership?.organisation.verification_status;
  const donorActive = matching && isDonorActive(membership.organisation);
  return {
    canDiscoverRecipients: fresh && donorActive,
    canOnboard: fresh && (role === 'DONOR' || role === 'RECIPIENT') && membership === null,
    canReadLocations: matching,
    canCreateLocation: owner && (status === 'PENDING' || status === 'VERIFIED'),
    canReadDonations: matching && role === 'DONOR',
    canReadRequests: matching && role === 'RECIPIENT',
    canWriteDonations: owner && donorActive,
    canWriteRequests: owner && status === 'VERIFIED' && role === 'RECIPIENT',
  };
}

export function canChangeResource(
  access: ReturnType<typeof supplyDemandAccess>, organisationId: string,
  resource: DonationDetail | FoodRequestDetail, fresh: boolean, now = new Date(),
) {
  const donation = 'donor_org_id' in resource;
  const allowed = donation ? access.canWriteDonations : access.canWriteRequests;
  const owned = (donation ? resource.donor_org_id : resource.recipient_org_id) === organisationId;
  const elapsed = donation ? resource.deadline_elapsed : resource.availability_elapsed;
  const deadline = donation ? resource.collection_deadline : resource.availability_end;
  const changeable = 'items' in resource ? !resource.legacy_listing && resource.status === 'AVAILABLE' :
    resource.reserved_servings === 0 && resource.completed_servings === 0;
  return fresh && allowed && owned && !elapsed && resource.lifecycle === 'OPEN' &&
    changeable &&
    Number.isFinite(now.getTime()) && compareTimestamps(deadline, now.toISOString()) > 0;
}
