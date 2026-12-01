/** Today where the user is. `toISOString` would give the date in UTC. */
export function localToday(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/**
 * A day such as "2026-06-01", as "6/1".
 *
 * Not with `new Date`, which reads it as midnight UTC. Shown in local time,
 * that is the day before anywhere behind UTC, such as the Americas.
 */
export function monthAndDay(day: string): string {
  const [, month, date] = day.slice(0, 10).split('-');
  return `${Number(month)}/${Number(date)}`;
}
