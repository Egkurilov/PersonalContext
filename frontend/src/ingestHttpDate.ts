// HTTP-date parsing is bounded and returns no original header text.
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const shortDays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const longDays = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function instant(year: number, month: number, day: number, hour: number, minute: number, second: number): number | null {
  if (year < 0 || month < 0 || day < 1 || hour > 23 || minute > 59 || second > 60) return null;
  const date = new Date(0);
  date.setUTCFullYear(year, month, day);
  date.setUTCHours(hour, minute, Math.min(second, 59), 0);
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month || date.getUTCDate() !== day
    || date.getUTCHours() !== hour || date.getUTCMinutes() !== minute) return null;
  return date.getTime() + (second === 60 ? 1000 : 0);
}

export function parseHttpDate(value: string): number | null {
  const imf = /^(Sun|Mon|Tue|Wed|Thu|Fri|Sat), ([0-9]{2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) ([0-9]{4}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) GMT$/.exec(value);
  const old = /^(Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday), ([0-9]{2})-(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) GMT$/.exec(value);
  const asc = /^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) ( [0-9]|[0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) ([0-9]{4})$/.exec(value);
  const match = imf || old || asc;
  if (!match) return null;
  const weekday = old ? longDays.indexOf(match[1]) : shortDays.indexOf(match[1]);
  const month = months.indexOf(asc ? match[2] : match[3]);
  const day = Number(asc ? match[3] : match[2]);
  let year = Number(asc ? match[7] : match[4]);
  const hour = Number(asc ? match[4] : match[5]);
  const minute = Number(asc ? match[5] : match[6]);
  const second = Number(asc ? match[6] : match[7]);
  if (old) {
    const now = new Date(Date.now());
    if (!Number.isFinite(now.getTime())) return null;
    year += Math.floor(now.getUTCFullYear() / 100) * 100;
    const threshold = new Date(now);
    threshold.setUTCFullYear(threshold.getUTCFullYear() + 50);
    const candidate = instant(year, month, day, hour, minute, second);
    if (candidate === null) return null;
    if (candidate > threshold.getTime()) year -= 100;
  }
  const result = instant(year, month, day, hour, minute, second);
  if (result === null) return null;
  const weekdayInstant = result - (second === 60 ? 1000 : 0);
  return new Date(weekdayInstant).getUTCDay() === weekday ? result : null;
}
