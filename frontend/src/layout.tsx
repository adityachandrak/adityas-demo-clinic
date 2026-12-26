import "@fontsource-variable/figtree";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { useLens } from "./lens";
import "./style.css";

const LINKS = [
  ["/#services", "Services"],
  ["/#team", "Team"],
  ["/#questions", "Questions"],
  ["/#visit", "Visit"],
  ["/careers.html", "Careers"],
  ["/about.html", "How it works"],
  ["/app.html", "Demo login"],
] as const;

function Nav() {
  const [open, setOpen] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  useLens(bar);
  return (
    <nav className="band" aria-label="Main" onKeyDown={(event) => event.key === "Escape" && setOpen(false)}>
      <div className="in">
        <div className="glass" ref={bar}>
          <a className="logo" href="/">
            <svg viewBox="0 0 32 36" aria-hidden="true">
              <path
                fill="#c93a26"
                d="M9 1c3 0 4 2 7 2s4-2 7-2c5 0 8 4 8 9 0 7-4 9-5 16-.6 4-1 9-4 9-4 0-2-11-6-11s-2 11-6 11c-3 0-3.4-5-4-9C5 19 1 17 1 10 1 5 4 1 9 1z"
              />
            </svg>
            Aditya's Dental Clinic
          </a>
          {LINKS.map(([href, label]) => (
            <a className="l" href={href} key={href}>
              {label}
            </a>
          ))}
          <a className="btn main" href="/#book">
            Book a visit
          </a>
          <button
            className="btn menu"
            aria-expanded={open}
            aria-controls="menu"
            onClick={() => setOpen(!open)}
          >
            {open ? "Close" : "Menu"}
          </button>
        </div>
        <div className={`drop glass solid ${open ? "open" : ""}`} id="menu">
          {[["/#book", "Book a visit"] as const, ...LINKS].map(([href, label]) => (
            <a href={href} key={href} onClick={() => setOpen(false)}>
              {label}
            </a>
          ))}
        </div>
      </div>
    </nav>
  );
}

/** The 3D clinic. It loads after the text, and the page works without it. */
function Room({ camera }: { camera?: number }) {
  useEffect(() => {
    import("./room")
      .then(({ startRoom }) => startRoom(camera))
      .catch((error) => console.warn("3D background unavailable", error));
  }, [camera]);
  return <canvas id="room" aria-hidden="true" />;
}

function Page({ camera, children }: { camera?: number; children: ReactNode }) {
  // The content appears after the browser looked for the #section in the address.
  useEffect(() => {
    if (location.hash.length > 1) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, []);
  return (
    <>
      <Room camera={camera} />
      <Nav />
      <main>{children}</main>
      <footer className="band">
        <div className="in glass solid">
          Portfolio demo by Aditya Kumar, released by GitHub Actions. Not a real clinic. The address, team, patients and prices are
          fictional.
        </div>
      </footer>
    </>
  );
}

export function mount(children: ReactNode, camera?: number) {
  createRoot(document.getElementById("root")!).render(<Page camera={camera}>{children}</Page>);
}
