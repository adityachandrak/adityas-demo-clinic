import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, type Doctor, type Service } from "./api";
import { Booking } from "./booking";
import { message, rupees } from "./format";
import { mount } from "./layout";
import { useLens } from "./lens";

const ABOUT: Record<string, string> = {
  "Check-up and advice": "A full look and a clear plan",
  "Digital X-ray": "See what the eye cannot",
  "Cleaning and polishing": "Removes tartar and stains",
  "Children's dentistry": "Patient, friendly first visits",
  "Tooth filling": "Tooth-coloured repair",
  "Root canal": "Ends deep tooth pain",
  "Tooth removal": "Including wisdom teeth",
  "Gum treatment": "For bleeding or swollen gums",
  "Same-day pain relief": "When it cannot wait",
  "Crown and bridge": "Covers or replaces a tooth",
  "Dental implant": "A fixed new tooth",
  Dentures: "Full or partial sets",
  "Teeth whitening": "Several shades brighter",
  Veneers: "Reshape your smile",
  Braces: "Straightens teeth over time",
  "Clear aligners": "Nearly invisible trays",
};
const ORDER = Object.keys(ABOUT);
const place = (service: Service) => (ORDER.indexOf(service.name) + ORDER.length + 1) % (ORDER.length + 1);

const QUESTIONS = [
  [
    "Is this a real clinic?",
    "No. It is a working demo built by Aditya Kumar, and How it works shows what is behind it. The team, patients, prices and address are fictional.",
  ],
  [
    "What happens when I book?",
    "The site reserves the slot in a real database on AWS, so nobody else can take it. You book as a fictional patient, and the data resets every night.",
  ],
  [
    "Can I see the clinic's side?",
    "Yes. Demo login opens the patient, front desk, doctor, accountant or admin view with one click and no password.",
  ],
  [
    "Can I talk to the AI?",
    "Yes. Open the patient demo and choose AI assistant. You can chat with it or call it, in Hindi or English. It books a visit only after you press Confirm.",
  ],
  [
    "Do you keep my details?",
    "Booking asks for none. Messages and job applications are deleted at the nightly reset.",
  ],
] as const;

function Hero() {
  const card = useRef<HTMLDivElement>(null);
  useLens(card);
  return (
    <section id="home" className="band" data-cam="0">
      <div className="in full">
        <div className="hero glass" ref={card}>
          <h1>Gentle care. Confident smiles.</h1>
          <p>
            Check-ups, root canals, braces and same-day pain relief in Nehru Nagar, Bhilai. You see the
            starting price before you sit down.
          </p>
          <div className="row">
            <a className="btn main" href="#book">
              Book a visit
            </a>
            <a className="btn glass" href="/app.html#assistant">
              Talk to our AI
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}

function Services({ services, onBook }: { services: Service[]; onBook: (id: string) => void }) {
  const [category, setCategory] = useState("All");
  const categories = ["All", ...new Set(services.map((service) => service.category))];
  return (
    <>
      <div className="chips" role="group" aria-label="Filter treatments">
        {categories.map((name) => (
          <button
            className="btn glass"
            key={name}
            aria-pressed={name === category}
            onClick={() => setCategory(name)}
          >
            {name}
          </button>
        ))}
      </div>
      <ul id="list">
        {services
          .filter((service) => category === "All" || service.category === category)
          .map((service) => (
            <li className="glass solid" key={service.id}>
              <h3>{service.name}</h3>
              <p>{ABOUT[service.name] ?? service.category}</p>
              <button onClick={() => onBook(service.id)}>
                <b>{rupees(service.startingPricePaise)}</b>
                <span>
                  Book<span className="off-screen"> {service.name}</span>
                </span>
              </button>
            </li>
          ))}
      </ul>
    </>
  );
}

function Contact() {
  const [state, setState] = useState<"idle" | "busy" | "sent">("idle");
  const [problem, setProblem] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const { website, ...body } = Object.fromEntries(new FormData(form));
    if (website) return setState("sent"); // Only robots fill the hidden field.
    setState("busy");
    setProblem("");
    try {
      await api("POST", "/contact", { body });
      form.reset();
      setState("sent");
    } catch (error) {
      setProblem(message(error));
      setState("idle");
    }
  }
  return (
    <form className="glass solid" onSubmit={submit}>
      <h2>Send a message</h2>
      <p className="hint">
        This form shows how messages reach the clinic. Nobody reads them, and they are deleted each night. To
        reach Aditya, use the email or phone on this page.
      </p>
      <label>
        Name
        <input name="name" autoComplete="name" maxLength={80} required />
      </label>
      <label>
        Email
        <input name="email" type="email" autoComplete="email" maxLength={254} required />
      </label>
      <label>
        Message
        <textarea name="message" maxLength={1000} required />
      </label>
      <label className="trap" aria-hidden="true">
        Website
        <input name="website" tabIndex={-1} autoComplete="off" />
      </label>
      <button className="btn main" disabled={state === "busy"}>
        {state === "busy" ? "Sending…" : "Send demo message"}
      </button>
      <p role="status" className={problem ? "bad" : "good"}>
        {problem || (state === "sent" ? "Demo message received." : "")}
      </p>
    </form>
  );
}

function Home() {
  const [services, setServices] = useState<Service[]>([]);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [serviceId, setServiceId] = useState("");
  const [problem, setProblem] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    setProblem("");
    Promise.all([api<Service[]>("GET", "/services"), api<Doctor[]>("GET", "/doctors")])
      .then(([foundServices, foundDoctors]) => {
        const sorted = foundServices.sort((a, b) => place(a) - place(b));
        setServices(sorted);
        setDoctors(foundDoctors.sort((a, b) => a.name.localeCompare(b.name)));
        setServiceId(sorted[0]?.id ?? "");
        // The page just grew. Keep the section from the address in view.
        requestAnimationFrame(() => {
          if (location.hash.length > 1) document.getElementById(location.hash.slice(1))?.scrollIntoView();
        });
      })
      .catch((error) => setProblem(message(error)));
  }, [attempt]);

  const loading = useMemo(
    () => (
      <div className="panel glass solid" role="status">
        {problem ? (
          <>
            <p className="bad">{problem}</p>
            <div className="row">
              <button className="btn main" onClick={() => setAttempt((value) => value + 1)}>
                Try again
              </button>
            </div>
          </>
        ) : (
          <p>Loading treatments…</p>
        )}
      </div>
    ),
    [problem],
  );

  return (
    <>
      <Hero />
      <section id="services" className="band" data-cam="1">
        <div className="in">
          <div className="head glass">
            <h2>Treatments and starting prices</h2>
            <p>Sample prices for this demo.</p>
          </div>
          {services.length ? (
            <Services
              services={services}
              onBook={(id) => {
                setServiceId(id);
                document.getElementById("book")?.scrollIntoView();
              }}
            />
          ) : (
            loading
          )}
        </div>
      </section>
      <section id="book" className="band" data-cam="2">
        <div className="in">
          {services.length ? (
            <Booking services={services} doctors={doctors} serviceId={serviceId} onService={setServiceId} />
          ) : (
            loading
          )}
        </div>
      </section>
      <section id="team" className="band" data-cam="3">
        <div className="in">
          <div className="team">
            <div className="pic glass">
              <img alt="Aditya Kumar, founder" src="/founder.jpg" loading="lazy" />
            </div>
            <div className="stack2">
              <div className="glass solid">
                <h2>Built by its founder</h2>
                <p>
                  I am building this clinic platform end to end: the website, the booking system, the cloud it
                  runs on and the AI that answers patients.
                </p>
                <p className="who">Aditya Kumar, founder and engineer</p>
              </div>
              {doctors.map((doctor) => (
                <div className="glass solid" key={doctor.id}>
                  <h3>
                    {doctor.name}, {doctor.qualification}
                  </h3>
                  <p>{doctor.speciality}. A fictional character for this demo.</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
      <section id="questions" className="band">
        <div className="in split">
          <div className="glass solid">
            <h2>Good to know</h2>
            {QUESTIONS.map(([question, answer]) => (
              <details key={question}>
                <summary>{question}</summary>
                <p>{answer}</p>
              </details>
            ))}
          </div>
          <Contact />
        </div>
      </section>
      <section id="visit" className="band" data-cam="4">
        <div className="in">
          <div className="visit glass solid">
            <div>
              <h2>Come and say hello</h2>
              <p className="gap">
                Unit 5, First Floor, Shree Arcade, Nehru Nagar East, Bhilai, Chhattisgarh 490020 (fictional
                address)
              </p>
            </div>
            <div>
              <h3>Hours</h3>
              <p>
                Monday to Saturday
                <br />
                10 am to 2 pm
                <br />5 pm to 9 pm
              </p>
            </div>
            <div>
              <h3>Contact</h3>
              <a href="tel:+917470891464">+91 74708 91464</a>
              <br />
              <a href="mailto:adityachandrakar268@gmail.com">adityachandrakar268@gmail.com</a>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}

mount(<Home />);
