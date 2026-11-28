/** Civil-day projection shared by personal timelines; dates use the account's zone. */
export interface LocalDay<T> {
  key: string;
  title: string;
  day: string;
  month: string;
  items: T[];
}
export function projectLocalDays<T>(
  items: readonly T[],
  locale: string,
  timeZone: string,
  dateOf: (item: T) => string,
  idOf: (item: T) => string
): LocalDay<T>[] {
  const keyFormat = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  });
  const titleFormat = new Intl.DateTimeFormat(locale, { timeZone, dateStyle: 'full' });
  const groups = new Map<string, LocalDay<T>>();
  const sorted = [...items].sort(
    (a, b) => Date.parse(dateOf(b)) - Date.parse(dateOf(a)) || idOf(b).localeCompare(idOf(a))
  );
  for (const item of sorted) {
    const instant = new Date(dateOf(item));
    const parts = keyFormat.formatToParts(instant);
    const get = (type: Intl.DateTimeFormatPartTypes) =>
      parts.find(part => part.type === type)?.value ?? '';
    const key = `${get('year')}-${get('month')}-${get('day')}`;
    let group = groups.get(key);
    if (!group) {
      group = {
        key,
        title: titleFormat.format(instant),
        day: get('day'),
        month: new Intl.DateTimeFormat(locale, { timeZone, month: 'short' }).format(instant),
        items: [],
      };
      groups.set(key, group);
    }
    group.items.push(item);
  }
  return [...groups.values()];
}
