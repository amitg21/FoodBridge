import type { DonationSummary } from './supply-demand-contracts.ts';

export function donationStatus(row: Pick<DonationSummary,
  'lifecycle' | 'deadline_elapsed' | 'completed_servings' | 'total_servings' | 'reserved_servings'>) {
  if (row.lifecycle === 'CANCELLED') return 'Cancelled';
  if (row.completed_servings === row.total_servings) return 'Completed';
  if (row.lifecycle === 'CLOSED') return 'Closed';
  if (row.lifecycle === 'EXPIRED' || row.deadline_elapsed) return 'Expired';
  if (row.reserved_servings > 0) return 'Awaiting pickup';
  return 'Open';
}
