/** Show a moment as 1 Mar 2026, 14:05. */
export function showMoment(date: string): string {
  const time = new Date(date).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
  return `${showDay(date)}, ${time}`;
}

/** Show a date as 1 Mar 2026. */
export function showDay(date: string): string {
  return new Date(date).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
