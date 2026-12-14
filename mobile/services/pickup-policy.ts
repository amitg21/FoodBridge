import { pinGuidance } from './geography-contracts.ts';

export function canShowPickupDetails(active: boolean, fresh: boolean, pending: boolean, expiresAt: string, now: number) {
  return active && fresh && !pending && Date.parse(expiresAt) > now;
}

export function pickupDisplayAddress(address: string) {
  return [pinGuidance, 'Simulated pickup at the selected real pin.', 'Fictional location fixture'].includes(address)
    ? undefined : address;
}
