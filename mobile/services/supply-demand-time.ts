const timestampPattern = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/;

function invalidTime(): never {
  throw new RangeError('Enter a valid date, time and UTC offset.');
}

// Use UTC calendar fields as a scalar before applying the supplied offset.
function calendar(value: string) {
  const match = timestampPattern.exec(value);
  if (!match) return invalidTime();
  const [, y, m, d, h, minutes, s, fraction = '', offset] = match;
  const [year, month, day, hour, minute, second] = [y, m, d, h, minutes, s].map(Number);
  if (year < 1000 || month < 1 || month > 12 || day < 1 || day > 31 ||
      hour > 23 || minute > 59 || second > 59) return invalidTime();
  const millis = Date.UTC(year, month - 1, day, hour, minute, second);
  const date = new Date(millis);
  if (date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return invalidTime();
  return { millis, fraction: fraction.padEnd(6, '0'), offset };
}

export function canonicalTimestamp(value: string): string {
  const { millis, fraction, offset } = calendar(value);
  const hours = Number(offset.slice(1, 3));
  const minutes = Number(offset.slice(4, 6));
  if (hours > 23 || minutes > 59) return invalidTime();
  const direction = offset.startsWith('-') ? -1 : 1;
  const utc = new Date(millis - direction * (hours * 60 + minutes) * 60_000);
  if (utc.getUTCFullYear() < 1000 || utc.getUTCFullYear() > 9999) return invalidTime();
  return `${utc.toISOString().slice(0, 19)}.${fraction}Z`;
}

export function compareTimestamps(first: string, second: string): number {
  const a = canonicalTimestamp(first);
  const b = canonicalTimestamp(second);
  return a < b ? -1 : a > b ? 1 : 0;
}

export function timestampFromFields(date: string, time: string, offset: string): string {
  if (!offset || !/^\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?$/.test(time)) return invalidTime();
  return canonicalTimestamp(`${date}T${time.length === 5 ? time + ':00' : time}${offset}`);
}

function offsetText(minutes: number) {
  const abs = Math.abs(minutes);
  const hours = String(Math.floor(abs / 60)).padStart(2, '0');
  const rest = String(abs % 60).padStart(2, '0');
  return `${minutes < 0 ? '-' : '+'}${hours}:${rest}`;
}

// Check each possible minute offset. Sampling one side of a transition can miss a fold.
export function deviceLocalOffsets(
  date: string, time: string,
  minutesWest: (instant: number) => number = (instant) => new Date(instant).getTimezoneOffset(),
): string[] {
  const local = Date.parse(timestampFromFields(date, time, 'Z'));
  const matches: string[] = [];
  for (let minutes = -1439; minutes <= 1439; minutes += 1) {
    const observed = minutesWest(local - minutes * 60_000);
    if (!Number.isInteger(observed) || Math.abs(observed) > 1439) return [];
    if (observed === -minutes) matches.push(offsetText(minutes));
  }
  return matches;
}

export function deviceLocalTimestamp(date: string, time: string, chosenOffset?: string): string {
  const offsets = deviceLocalOffsets(date, time);
  if (chosenOffset ? !offsets.includes(chosenOffset) : offsets.length !== 1) return invalidTime();
  return timestampFromFields(date, time, chosenOffset ?? offsets[0]);
}

export function validUtcTimestamp(value: unknown): value is string {
  if (typeof value !== 'string' || !value.endsWith('Z')) return false;
  try {
    canonicalTimestamp(value);
    return true;
  } catch {
    return false;
  }
}
