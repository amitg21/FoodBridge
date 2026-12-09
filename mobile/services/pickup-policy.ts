export function servingQuantity(input: string, available: number): number | null {
  if (!input || input.length > 10 || /\D/.test(input)) return null;
  const quantity = Number(input);
  return quantity > 0 && quantity <= available ? quantity : null;
}

export function canShowPickupDetails(active: boolean, fresh: boolean, pending: boolean, expiresAt: string, now: number) {
  return active && fresh && !pending && Date.parse(expiresAt) > now;
}
