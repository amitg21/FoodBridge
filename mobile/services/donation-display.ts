import type { DeclaredDonationSummary, FoodItem, ShowcaseDonation } from './supply-demand-contracts.ts';

export function foodItemNames(items: readonly FoodItem[]) {
  const short = items.slice(0, 2).map(({ name }) => name).join(', ');
  return items.length > 2 ? `${short} +${items.length - 2}` : short;
}

export function donationStatus(row: ShowcaseDonation | Pick<DeclaredDonationSummary,
  'lifecycle' | 'deadline_elapsed' | 'completed_servings' | 'total_servings' | 'reserved_servings'>) {
  if ('status' in row) {
    if (row.deadline_elapsed && (row.status === 'AVAILABLE' || row.status === 'RESERVED')) return 'Expired';
    return { AVAILABLE: 'Available', RESERVED: 'Awaiting pickup', COMPLETED: 'Completed', CANCELLED: 'Cancelled',
      EXPIRED: 'Expired', ARCHIVED: 'Previous listing' }[row.status];
  }
  if (row.lifecycle === 'CANCELLED') return 'Cancelled';
  if (row.completed_servings === row.total_servings) return 'Completed';
  if (row.lifecycle === 'CLOSED') return 'Closed';
  if (row.lifecycle === 'EXPIRED' || row.deadline_elapsed) return 'Expired';
  if (row.reserved_servings > 0) return 'Awaiting pickup';
  return 'Open';
}
