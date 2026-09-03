/**
 * Deterministic timestamp formatting for admin surfaces.
 *
 * Produces e.g. "03 Sep 2026, 2:11:47 am" - a fixed day-month-year form
 * with a lowercase am/pm, independent of the viewer's locale, so the
 * Audit Log and Recent Admin Activity read identically everywhere. The
 * value is meant to be rendered inside a `white-space: nowrap` cell so
 * the am/pm never wraps to its own line.
 */
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatTimestamp(value: string | number | Date | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return "—";

  const day = String(d.getDate()).padStart(2, "0");
  const month = MONTHS[d.getMonth()];
  const year = d.getFullYear();

  let hours = d.getHours();
  const meridiem = hours < 12 ? "am" : "pm";
  hours = hours % 12;
  if (hours === 0) hours = 12;
  const minutes = String(d.getMinutes()).padStart(2, "0");
  const seconds = String(d.getSeconds()).padStart(2, "0");

  return `${day} ${month} ${year}, ${hours}:${minutes}:${seconds} ${meridiem}`;
}

/** Date-only variant: "03 Sep 2026". */
export function formatDateOnly(value: string | number | Date | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return `${String(d.getDate()).padStart(2, "0")} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}
