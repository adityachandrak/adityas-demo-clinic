import type { components } from "./schema";

type Schemas = components["schemas"];
export type Service = Schemas["Service"];
export type Doctor = Schemas["Doctor"];
export type Slot = Schemas["Slot"];
export type Appointment = Schemas["Appointment"];
export type Me = Schemas["Me"];
export type Job = Schemas["Job"];
export type FinanceReport = Schemas["FinanceReport"];
export type Patient = Schemas["Patient"];
export type ClinicalRecord = Schemas["ClinicalRecord"];
export type Prescription = Schemas["Prescription"];
export type ToothStatus = Schemas["Tooth"]["status"];
export type Report = Schemas["Report"];
export type UploadLink = Schemas["UploadLink"];
export type Invoice = Schemas["Invoice"];
export type OnlinePayment = Schemas["OnlinePayment"];
export type Expense = Schemas["Expense"];
export type StockItem = Schemas["StockItem"];
export type PurchaseOrder = Schemas["PurchaseOrder"];
export type MedicineOrder = Schemas["MedicineOrder"];
export type TreatmentSupplies = Schemas["TreatmentSupplies"];
export type StaffMember = Schemas["StaffMember"];
export type Shift = Schemas["Shift"];
export type LeaveRequest = Schemas["LeaveRequest"];
export type Application = Schemas["Application"];
export type AuditEntry = Schemas["AuditEntry"];
export type AssistantStatus = Schemas["AssistantStatus"];
export type AssistantReply = Schemas["AssistantReply"];
export type ProposedAction = Schemas["ProposedAction"];
export type Call = Schemas["Call"];
export type Message = Schemas["Message"];
export type AutomationRun = Schemas["AutomationRun"];
export type Authenticator = Schemas["Authenticator"];
export type AuthenticatorSetup = Schemas["AuthenticatorSetup"];
export type RoleRequest = Schemas["RoleRequest"];
export type MyRole = Schemas["MyRole"];
export type Role = Me["roles"][number];

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function api<T>(
  method: string,
  path: string,
  options: { body?: unknown; token?: string; seconds?: number } = {},
) {
  const headers: Record<string, string> = {};
  let body: string | undefined;
  if (options.token) headers["x-clinic-token"] = options.token;
  if (method !== "GET") {
    body = options.body === undefined ? "" : JSON.stringify(options.body);
    headers["content-type"] = "application/json";
    // CloudFront needs the fingerprint of the body to sign the request for Lambda.
    headers["x-amz-content-sha256"] = await sha256(body);
  }
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body,
      signal: AbortSignal.timeout((options.seconds ?? 20) * 1000),
    });
  } catch {
    throw new ApiError(0, "Could not reach the clinic. Check your connection and try again.");
  }
  // A blocked request answers with a page instead of JSON.
  const answer = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, answer?.message ?? "Something went wrong. Try again in a minute.");
  }
  return answer as T;
}

// --- Sign-in -----------------------------------------------------------
// The token lasts 30 minutes and stays in this tab only.

const KEY = "clinic-session";
/** `own` marks an account the visitor made, not one of the shared demo logins. */
export type Session = { role: Role; token: string; expiresAt: string; own?: boolean };

export function session(): Session | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as Session | null;
    return saved && Date.parse(saved.expiresAt) > Date.now() + 30_000 ? saved : null;
  } catch {
    return null;
  }
}

function keep(result: Session): Session {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(result));
  } catch {
    // Private windows may refuse storage; this page still works until it is closed.
  }
  return result;
}

export async function signIn(role: Role): Promise<Session> {
  return keep({ role, ...(await api<Schemas["DemoSession"]>("POST", "/demo-session", { body: { role } })) });
}

/** The page asks the server which role this account has; until then it is a patient. A ticket means: now the
 * authenticator's code. */
export async function signInOwn(email: string, password: string): Promise<Session | { ticket: string }> {
  const fresh = await api<Schemas["DemoSession"] | Schemas["SecondStep"]>("POST", "/sessions", {
    body: { email, password },
  });
  return "ticket" in fresh ? fresh : keep({ role: "patient", ...fresh, own: true });
}

export async function finishSignIn(ticket: string, code: string): Promise<Session> {
  const fresh = await api<Schemas["DemoSession"]>("POST", "/sessions/code", { body: { ticket, code } });
  return keep({ role: "patient", ...fresh, own: true });
}

export function signOut() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // Nothing was saved.
  }
}
