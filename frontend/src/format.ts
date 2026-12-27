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

export const shortDate = (iso: string) =>
  new Date(iso.length === 10 ? `${iso}T12:00:00+05:30` : iso).toLocaleDateString("en-IN", {
    timeZone: ZONE,
    day: "numeric",
    month: "short",
    year: "numeric",
  });

/** YYYY-MM-DD, a number of days from today. */
export const dayFrom = (days: number) => clinicDate(new Date(Date.now() + days * 86_400_000));

/** This month and the ones before it as YYYY-MM, oldest first. */
export function lastMonths(count: number): string[] {
  const [year, month] = clinicDate().split("-").map(Number) as [number, number];
  return Array.from({ length: count }, (_, i) => {
    const index = year * 12 + month - count + i;
    return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
  });
}

export const monthName = (month: string) =>
  new Date(`${month}-15T12:00:00+05:30`).toLocaleDateString("en-IN", {
    timeZone: ZONE,
    month: "short",
    year: "numeric",
  });

/** "tooth.36.root_canal" becomes "Tooth 36 root canal". */
export const words = (code: string) => {
  const text = code.replace(/[._]/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** What the clinic calls the people who work there. */
export const JOBS = {
  staff: "Front desk",
  accountant: "Accountant",
  doctor: "Doctor",
  admin: "Admin",
} as const;
