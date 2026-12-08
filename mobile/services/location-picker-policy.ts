import type { LocationChoice } from './supply-demand-contracts.ts';

export function locationOptions(items: readonly LocationChoice[], search = '') {
  const term = search.trim().toLowerCase();
  const counts = new Map<string, number>();
  for (const { label } of items) counts.set(label, (counts.get(label) ?? 0) + 1);
  return items.filter(({ id, label }) => label.toLowerCase().includes(term) || id.toLowerCase().includes(term))
    .map((item) => ({ ...item, disambiguator: (counts.get(item.label) ?? 0) > 1 ? item.id : undefined }));
}

export function needsLocationPage(
  items: readonly LocationChoice[], selected: string, search: string, resultCount: number,
) {
  return (!!selected && !items.some(({ id }) => id === selected)) || (!!search.trim() && resultCount === 0);
}
