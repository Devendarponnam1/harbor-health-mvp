export type User = {
  id: number;
  name: string;
  first_name?: string | null;
  last_name?: string | null;
  phone_e164?: string | null;
  email: string;
};
export type Appointment = {
  id: number;
  clinician: string;
  specialty: string;
  starts_at: string;
  reason: string;
  status: string;
};
export type MedicalRecord = {
  id: number;
  title: string;
  category: string;
  provider: string;
  recorded_at: string;
  summary: string;
};
export type Dashboard = {
  upcoming_appointments: Appointment[];
  recent_records: MedicalRecord[];
  appointment_count: number;
  record_count: number;
};
export type AuthResult = { access_token: string; user: User };
export type RegistrationChallenge = {
  challenge_id: string;
  expires_in: number;
  resend_after: number;
  destination: string;
};

export async function api<T>(
  path: string,
  token?: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export function formatDate(value: string, options: Intl.DateTimeFormatOptions = {}) {
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    year: "numeric",
    ...options,
  }).format(new Date(value));
}
