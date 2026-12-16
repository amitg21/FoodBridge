const historicalPickupPlaceholders = new Set([
  'Simulated pickup at the selected pin.',
  'Simulated pickup at the selected real pin.',
  'Fictional location fixture',
]);

export function canShowPickupDetails(active: boolean, fresh: boolean, pending: boolean, expiresAt: string, now: number) {
  return active && fresh && !pending && Date.parse(expiresAt) > now;
}

export function pickupDisplayAddress(address: string) {
  return historicalPickupPlaceholders.has(address) ? undefined : address;
}
