// Every time on the site is clinic time, wherever the visitor is.
const ZONE = "Asia/Kolkata";

export const rupees = (paise: number) => `₹${Math.round(paise / 100).toLocaleString("en-IN")}`;

export const clinicDate = (moment = new Date()) => moment.toLocaleDateString("en-CA", { timeZone: ZONE });

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", { timeZone: ZONE, hour: "numeric", minute: "2-digit" });

export const longDate = (iso: string) =>
  new Date(iso).toLocaleDateString("en-IN", {
    timeZone: ZONE,
    weekday: "long",
    day: "numeric",
    month: "long",
  });

export const clinicHour = (iso: string) =>
  Number(new Date(iso).toLocaleTimeString("en-GB", { timeZone: ZONE, hour: "2-digit" }).slice(0, 2));

/** The next open days as YYYY-MM-DD. The clinic is closed on Sundays. */
export function openDays(count: number): string[] {
  const days: string[] = [];
  const day = new Date(`${clinicDate()}T12:00:00+05:30`);
  while (days.length < count) {
    if (day.getUTCDay() !== 0) days.push(clinicDate(day));
    day.setUTCDate(day.getUTCDate() + 1);
  }
  return days;
}

export const dayLabel = (day: string) => {
  const noon = new Date(`${day}T12:00:00+05:30`);
  const part = (options: Intl.DateTimeFormatOptions) =>
    noon.toLocaleDateString("en-IN", { timeZone: ZONE, ...options });
  return [part({ weekday: "short" }), part({ day: "numeric", month: "short" })] as const;
};

export const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");
