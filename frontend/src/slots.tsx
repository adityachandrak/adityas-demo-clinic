import { useEffect, useRef, useState } from "react";
import { api, type Slot } from "./api";
import { clinicHour, dayLabel, message, openDays, time } from "./format";

type Props = {
  serviceId: string;
  doctorId?: string;
  chosen: Slot | null;
  onChoose: (slot: Slot | null) => void;
  /** Change this number to load the times again, for example after someone else took one. */
  refresh?: number;
};

/** Day and time buttons, filled with the clinic's real free slots. */
export function SlotPicker({ serviceId, doctorId, chosen, onChoose, refresh = 0 }: Props) {
  const [days] = useState(() => openDays(12));
  const [day, setDay] = useState(days[0]!);
  const untouched = useRef(true);
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let current = true;
    setSlots(null);
    setProblem("");
    const query = new URLSearchParams({ date: day, serviceId, ...(doctorId && { doctorId }) });
    api<Slot[]>("GET", `/slots?${query}`)
      .then((found) => {
        if (!current) return;
        // Late in the evening today has nothing left, so start with the next open day.
        if (!found.length && untouched.current && day === days[0]) return setDay(days[1]!);
        // With "any dentist", one button per time is enough: the first free dentist takes it.
        const byStart = new Map([...found].reverse().map((slot) => [Date.parse(slot.start), slot]));
        setSlots([...byStart.values()].sort((a, b) => Date.parse(a.start) - Date.parse(b.start)));
      })
      .catch((error) => current && setProblem(message(error)));
    return () => {
      current = false;
    };
  }, [day, days, serviceId, doctorId, refresh]);

  const sessions = [
    ["Morning", slots?.filter((slot) => clinicHour(slot.start) < 16) ?? []],
    ["Evening", slots?.filter((slot) => clinicHour(slot.start) >= 16) ?? []],
  ] as const;

  return (
    <>
      <fieldset>
        <legend>Day</legend>
        <div className="pick">
          {days.map((value) => (
            <button
              type="button"
              key={value}
              aria-pressed={value === day}
              onClick={() => {
                untouched.current = false;
                setDay(value);
                onChoose(null);
              }}
            >
              {dayLabel(value)[0]}
              <br />
              {dayLabel(value)[1]}
            </button>
          ))}
        </div>
      </fieldset>
      <fieldset aria-busy={!slots && !problem}>
        <legend>Time</legend>
        <div aria-live="polite">
          {problem && <p className="bad">{problem}</p>}
          {!slots && !problem && <p className="hint">Looking for free times…</p>}
          {slots?.length === 0 && <p className="hint">No free time on this day. Try another day.</p>}
        </div>
        {sessions.map(
          ([name, free]) =>
            free.length > 0 && (
              <div key={name} role="group" aria-label={name}>
                <p className="group">{name}</p>
                <div className="pick">
                  {free.map((slot) => (
                    <button
                      type="button"
                      key={slot.start}
                      aria-pressed={slot.start === chosen?.start}
                      onClick={() => onChoose(slot)}
                    >
                      {time(slot.start)}
                    </button>
                  ))}
                </div>
              </div>
            ),
        )}
      </fieldset>
    </>
  );
}
