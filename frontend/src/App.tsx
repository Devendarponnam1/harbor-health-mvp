import {
  Activity,
  ArrowUpRight,
  CalendarDays,
  Check,
  ChevronRight,
  ClipboardList,
  Clock3,
  Heart,
  HeartPulse,
  Leaf,
  LogOut,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  UserRound,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { getCountries, getCountryCallingCode, parsePhoneNumberFromString } from "libphonenumber-js";
import type { CountryCode } from "libphonenumber-js";
import { api, formatDate } from "./api";
import type { Appointment, AuthResult, Dashboard, MedicalRecord, RegistrationChallenge, User } from "./api";

type Page = "overview" | "appointments" | "records" | "wellness";
type ChatMessage = { role: "assistant" | "user"; text: string };

const navigation: { id: Page; label: string; icon: typeof HeartPulse }[] = [
  { id: "overview", label: "Overview", icon: Activity },
  { id: "appointments", label: "Appointments", icon: CalendarDays },
  { id: "records", label: "Medical records", icon: ClipboardList },
  { id: "wellness", label: "Wellness guide", icon: Heart },
];
const countryNames = new Intl.DisplayNames(["en"], { type: "region" });
const countries = getCountries()
  .map((code) => ({ code, name: countryNames.of(code) ?? code, callingCode: getCountryCallingCode(code) }))
  .sort((left, right) => left.name.localeCompare(right.name));

function initials(name: string) {
  return name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
}

function localDateTime(daysFromNow = 1) {
  const date = new Date(Date.now() + daysFromNow * 86400000);
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("harbor-token") ?? "");
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(Boolean(token));

  useEffect(() => {
    if (!token) {
      setChecking(false);
      return;
    }
    api<User>("/api/me", token)
      .then(setUser)
      .catch(() => {
        localStorage.removeItem("harbor-token");
        setToken("");
      })
      .finally(() => setChecking(false));
  }, [token]);

  const onAuthenticated = (result: AuthResult) => {
    localStorage.setItem("harbor-token", result.access_token);
    setUser(result.user);
    setToken(result.access_token);
  };

  const signOut = () => {
    localStorage.removeItem("harbor-token");
    setUser(null);
    setToken("");
  };

  if (checking) return <div className="boot-screen"><div className="brand-mark"><HeartPulse /></div><span>Opening your Harbor…</span></div>;
  if (!user || !token) return <AuthScreen onAuthenticated={onAuthenticated} />;
  return <HealthApp user={user} token={token} onSignOut={signOut} />;
}

function AuthScreen({ onAuthenticated }: { onAuthenticated: (result: AuthResult) => void }) {
  const [registering, setRegistering] = useState(false);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const [country, setCountry] = useState<CountryCode>("US");
  const [challenge, setChallenge] = useState<RegistrationChallenge | null>(null);
  const [resendCountdown, setResendCountdown] = useState(0);

  useEffect(() => {
    setResendCountdown(challenge?.resend_after ?? 0);
  }, [challenge?.resend_after]);

  useEffect(() => {
    if (resendCountdown <= 0) return;
    const timer = window.setTimeout(() => setResendCountdown((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [resendCountdown]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setWorking(true);
    const values = new FormData(event.currentTarget);
    try {
      if (registering) {
        const password = String(values.get("password") ?? "");
        if (password !== String(values.get("confirm_password") ?? "")) {
          setError("Your passwords do not match.");
          return;
        }
        const phone = parsePhoneNumberFromString(String(values.get("phone") ?? ""), country);
        if (!phone?.isValid()) {
          setError("Enter a valid mobile number for the selected country.");
          return;
        }
        const started = await api<RegistrationChallenge>("/api/auth/register/start", undefined, {
          method: "POST",
          body: JSON.stringify({
            first_name: values.get("first_name"),
            last_name: values.get("last_name"),
            phone_e164: phone.number,
            email: values.get("email"),
            password,
            confirm_password: values.get("confirm_password"),
          }),
        });
        setChallenge(started);
      } else {
        const result = await api<AuthResult>("/api/auth/login", undefined, {
          method: "POST",
          body: JSON.stringify({ email: values.get("email"), password: values.get("password") }),
        });
        onAuthenticated(result);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Something went wrong.");
    } finally {
      setWorking(false);
    }
  }

  async function verifyCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!challenge) return;
    setError("");
    setWorking(true);
    const values = new FormData(event.currentTarget);
    try {
      const result = await api<AuthResult>("/api/auth/register/verify", undefined, {
        method: "POST",
        body: JSON.stringify({ challenge_id: challenge.challenge_id, code: values.get("code") }),
      });
      onAuthenticated(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "We couldn't verify that code.");
    } finally {
      setWorking(false);
    }
  }

  async function resendCode() {
    if (!challenge || resendCountdown > 0) return;
    setError("");
    setWorking(true);
    try {
      const updated = await api<RegistrationChallenge>("/api/auth/register/resend", undefined, {
        method: "POST",
        body: JSON.stringify({ challenge_id: challenge.challenge_id }),
      });
      setChallenge(updated);
      setResendCountdown(updated.resend_after);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "We couldn't send another code.");
    } finally {
      setWorking(false);
    }
  }

  function changeRegistrationDetails() {
    setChallenge(null);
    setError("");
  }

  return (
    <main className="auth-page">
      <div className="auth-left">
        <div className="brand"><span className="brand-mark"><HeartPulse size={22} /></span><span>harbor<span className="brand-light"> health</span></span></div>
        <div className="auth-copy">
          <div className="eyebrow"><span className="eyebrow-dot" /> YOUR CARE, IN ONE CALM PLACE</div>
          <h1>Feel more at home<br />in your <em>health.</em></h1>
          <p>Keep the little things in order, so you can focus on feeling your best.</p>
          <div className="trust-list">
            <div><span><ShieldCheck size={17} /></span><p><b>Your care stays yours</b><small>Your health information is private to your account.</small></p></div>
            <div><span><CalendarDays size={17} /></span><p><b>Care, made a little simpler</b><small>Appointments and records, together at last.</small></p></div>
          </div>
        </div>
        <div className="auth-bottom">A thoughtful companion for your healthcare journey.</div>
      </div>
      <section className="auth-form-side">
        <div className="auth-form-wrap">
          <div className="mobile-brand"><span className="brand-mark"><HeartPulse size={20} /></span><span>harbor<span className="brand-light"> health</span></span></div>
          <div className="auth-form-heading">
            <div className="eyebrow">{challenge ? "PHONE VERIFICATION" : registering ? "LET'S GET YOU SET UP" : "WELCOME BACK"}</div>
            <h2>{challenge ? "Check your messages" : registering ? "Create your account" : "Good to see you."}</h2>
            <p>{challenge ? `Enter the six-digit code sent to ${challenge.destination}. It expires in five minutes.` : registering ? "A few details and you're on your way." : "Sign in to pick up where you left off."}</p>
          </div>
          {challenge ? (
            <form onSubmit={verifyCode} className="form-stack">
              <label>Verification code<input name="code" placeholder="000000" inputMode="numeric" pattern="[0-9]{6}" minLength={6} maxLength={6} autoComplete="one-time-code" required autoFocus /></label>
              {error && <div className="form-error" role="alert">{error}</div>}
              <button className="button button-primary button-wide" disabled={working}>{working ? "Checking…" : "Verify phone"}<ChevronRight size={17} /></button>
              <div className="otp-actions">
                <button type="button" onClick={() => void resendCode()} disabled={working || resendCountdown > 0}>{resendCountdown > 0 ? `Resend code in ${resendCountdown}s` : "Send a new code"}</button>
                <button type="button" onClick={changeRegistrationDetails} disabled={working}>Change details</button>
              </div>
            </form>
          ) : (
            <form onSubmit={submit} className="form-stack">
              {registering && (
                <>
                  <div className="name-fields">
                    <label>First name<input name="first_name" placeholder="Alex" minLength={1} maxLength={80} required autoComplete="given-name" /></label>
                    <label>Last name<input name="last_name" placeholder="Morgan" minLength={1} maxLength={80} required autoComplete="family-name" /></label>
                  </div>
                  <div className="phone-fields">
                    <label>Country
                      <select value={country} onChange={(event) => setCountry(event.target.value as CountryCode)} autoComplete="country">
                        {countries.map((item) => <option key={item.code} value={item.code}>{item.name} (+{item.callingCode})</option>)}
                      </select>
                    </label>
                    <label>Mobile number<input name="phone" placeholder="555 123 4567" type="tel" required autoComplete="tel-national" /></label>
                  </div>
                </>
              )}
              <label>Email address<input name="email" placeholder="you@example.com" type="email" required autoComplete="email" /></label>
              <label>Password<input name="password" placeholder={registering ? "At least 10 characters" : "Your password"} type="password" minLength={registering ? 10 : 1} maxLength={128} required autoComplete={registering ? "new-password" : "current-password"} /></label>
              {registering && <label>Confirm password<input name="confirm_password" placeholder="Enter your password again" type="password" minLength={10} maxLength={128} required autoComplete="new-password" /></label>}
              {error && <div className="form-error" role="alert">{error}</div>}
              <button className="button button-primary button-wide" disabled={working}>{working ? registering ? "Sending secure code…" : "Signing in…" : registering ? "Continue with phone verification" : "Sign in"}<ChevronRight size={17} /></button>
              {registering && <p className="form-hint"><ShieldCheck size={14} /> We’ll send a one-time code by SMS. Message rates may apply.</p>}
            </form>
          )}
          {!challenge && <div className="auth-switch">{registering ? "Already have an account?" : "New to Harbor?"} <button type="button" onClick={() => { setError(""); setRegistering(!registering); }}>{registering ? "Sign in" : "Create an account"}</button></div>}
          <div className="auth-note"><ShieldCheck size={15} /> Your personal health space is protected</div>
        </div>
        <span className="auth-footer">Harbor Health is a care organization demo and not a substitute for professional medical advice.</span>
      </section>
    </main>
  );
}

function HealthApp({ user, token, onSignOut }: { user: User; token: string; onSignOut: () => void }) {
  const [page, setPage] = useState<Page>("overview");
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [records, setRecords] = useState<MedicalRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  const loadData = useCallback(async () => {
    setError("");
    try {
      const [dashboardResult, appointmentResult, recordResult] = await Promise.all([
        api<Dashboard>("/api/dashboard", token),
        api<Appointment[]>("/api/appointments", token),
        api<MedicalRecord[]>("/api/records", token),
      ]);
      setDashboard(dashboardResult);
      setAppointments(appointmentResult);
      setRecords(recordResult);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load your health information.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => { void loadData(); }, [loadData, refresh]);

  useEffect(() => {
    const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${scheme}//${window.location.host}/ws/updates`, ["harbor", `bearer.${token}`]);
    socket.onmessage = (event) => {
      try {
        const update = JSON.parse(event.data) as { type?: string };
        if (update.type === "appointment.created") setRefresh((value) => value + 1);
      } catch {
        setError("A live update could not be read. Refresh to see the latest information.");
      }
    };
    return () => socket.close();
  }, [token]);

  const upcoming = useMemo(() => dashboard?.upcoming_appointments[0], [dashboard]);
  const displayName = user.name.split(" ")[0];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand sidebar-brand"><span className="brand-mark"><HeartPulse size={21} /></span><span>harbor<span className="brand-light"> health</span></span></div>
        <div className="nav-label">YOUR SPACE</div>
        <nav className="side-nav" aria-label="Main navigation">
          {navigation.map((item) => {
            const Icon = item.icon;
            return <button key={item.id} className={`nav-item ${page === item.id ? "active" : ""}`} onClick={() => setPage(item.id)}><Icon size={18} /><span>{item.label}</span>{page === item.id && <span className="nav-current" />}</button>;
          })}
        </nav>
        <div className="sidebar-spacer" />
        <div className="care-card"><div className="care-icon"><Heart size={16} /></div><b>A little note</b><p>Small steps count. Be kind to yourself today.</p><span>YOU'RE DOING GREAT</span></div>
        <div className="profile-block"><span className="avatar">{initials(user.name)}</span><div className="profile-info"><b>{user.name}</b><small>My health account</small></div><button className="icon-button signout" title="Sign out" onClick={onSignOut}><LogOut size={17} /></button></div>
      </aside>
      <main className="main-area">
        <header className="topbar"><div className="breadcrumb">My health <ChevronRight size={14} /> <b>{navigation.find((item) => item.id === page)?.label}</b></div><div className="topbar-right"><span className="secure-label"><ShieldCheck size={15} /> Private space</span><span className="avatar avatar-small">{initials(user.name)}</span></div></header>
        <div className="content">
          {error && <div className="notice-error" role="alert">{error}<button onClick={() => setRefresh((value) => value + 1)}>Try again</button></div>}
          {loading ? <div className="loading-state"><span className="spinner" /> Getting your health space ready…</div> : (
            <>
              {page === "overview" && <Overview userName={displayName} dashboard={dashboard} onNavigate={setPage} />}
              {page === "appointments" && <Appointments items={appointments} token={token} onCreated={() => setRefresh((value) => value + 1)} />}
              {page === "records" && <Records items={records} token={token} onCreated={() => setRefresh((value) => value + 1)} />}
              {page === "wellness" && <Wellness token={token} />}
            </>
          )}
          {page === "overview" && !loading && <div className="live-note"><span className="live-dot" /> Your care space updates as things change <span className="live-small">LIVE UPDATES ON</span></div>}
          {page === "overview" && !loading && upcoming && <div className="quick-next"><Clock3 size={15} /> Next appointment: <b>{formatDate(upcoming.starts_at, { weekday: "short", hour: "numeric", minute: "2-digit" })}</b> with {upcoming.clinician}</div>}
        </div>
      </main>
    </div>
  );
}

function Overview({ userName, dashboard, onNavigate }: { userName: string; dashboard: Dashboard | null; onNavigate: (page: Page) => void }) {
  const next = dashboard?.upcoming_appointments[0];
  const today = new Intl.DateTimeFormat("en", { weekday: "long", month: "long", day: "numeric" }).format(new Date()).toUpperCase();
  return (
    <>
      <div className="greeting-row"><div><div className="eyebrow"><span className="eyebrow-dot" /> {today}</div><h1>Take a breath, {userName}.</h1><p>Here’s a little overview of your health space.</p></div><div className="greeting-sun"><div className="sun-halo"><HeartPulse size={26} /></div><span>One day at a time</span></div></div>
      <div className="stat-grid">
        <button className="stat-card stat-card-green" onClick={() => onNavigate("appointments")}><span className="stat-icon"><CalendarDays size={18} /></span><span className="stat-label">Appointments</span><strong>{dashboard?.appointment_count ?? 0}</strong><span className="stat-foot">in your care calendar <ArrowUpRight size={14} /></span></button>
        <button className="stat-card stat-card-peach" onClick={() => onNavigate("records")}><span className="stat-icon"><ClipboardList size={18} /></span><span className="stat-label">Medical records</span><strong>{dashboard?.record_count ?? 0}</strong><span className="stat-foot">saved in your space <ArrowUpRight size={14} /></span></button>
        <button className="stat-card stat-card-lavender" onClick={() => onNavigate("wellness")}><span className="stat-icon"><Sparkles size={18} /></span><span className="stat-label">Wellness guide</span><strong className="stat-word">Here for you</strong><span className="stat-foot">gentle, general guidance <ArrowUpRight size={14} /></span></button>
      </div>
      <div className="section-grid">
        <section className="panel next-panel">
          <div className="panel-heading"><div><span className="panel-kicker">COMING UP</span><h2>Your next visit</h2></div><button className="text-button" onClick={() => onNavigate("appointments")}>All appointments <ChevronRight size={15} /></button></div>
          {next ? <div className="next-appointment">
            <div className="date-tile"><b>{new Date(next.starts_at).getDate()}</b><span>{new Intl.DateTimeFormat("en", { month: "short" }).format(new Date(next.starts_at))}</span></div>
            <div className="next-details"><b>{next.clinician}</b><span><Stethoscope size={14} /> {next.specialty}</span><small>{formatDate(next.starts_at, { weekday: "long", hour: "numeric", minute: "2-digit" })}</small></div>
            <span className="status-pill"><span /> {next.status}</span>
          </div> : <EmptyState icon={<CalendarDays size={20} />} title="No upcoming visits" message="When you have an appointment, it’ll appear here." />}
        </section>
        <section className="panel records-panel">
          <div className="panel-heading"><div><span className="panel-kicker">IN YOUR FILE</span><h2>Recent records</h2></div><button className="text-button" onClick={() => onNavigate("records")}>View records <ChevronRight size={15} /></button></div>
          {dashboard?.recent_records.length ? dashboard.recent_records.slice(0, 3).map((record) => <RecordRow key={record.id} record={record} />) : <EmptyState icon={<ClipboardList size={20} />} title="A clear space" message="Your saved health records will show up here." />}
        </section>
      </div>
      <section className="wellness-banner"><div className="wellness-art"><Leaf size={29} /></div><div><span className="panel-kicker">A MOMENT FOR YOU</span><h2>Sometimes a small pause is enough.</h2><p>Explore gentle ideas to support your everyday wellbeing.</p></div><button className="button button-light" onClick={() => onNavigate("wellness")}>Visit wellness guide <ArrowUpRight size={16} /></button></section>
    </>
  );
}

function Appointments({ items, token, onCreated }: { items: Appointment[]; token: string; onCreated: () => void }) {
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setWorking(true);
    setError("");
    const values = new FormData(event.currentTarget);
    try {
      await api<Appointment>("/api/appointments", token, {
        method: "POST",
        body: JSON.stringify({
          clinician: values.get("clinician"),
          specialty: values.get("specialty"),
          starts_at: new Date(String(values.get("starts_at"))).toISOString(),
          reason: values.get("reason"),
        }),
      });
      setShowForm(false);
      onCreated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save appointment.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <div className="page-section">
      <div className="page-heading"><div><div className="eyebrow">KEEP YOUR CARE IN VIEW</div><h1>Appointments</h1><p>Your upcoming visits and care calendar.</p></div><button className="button button-primary" onClick={() => setShowForm(!showForm)}>{showForm ? <X size={16} /> : <Plus size={16} />}{showForm ? "Close" : "Add appointment"}</button></div>
      {showForm && <form className="panel inline-form" onSubmit={submit}><div className="panel-heading"><div><span className="panel-kicker">NEW VISIT</span><h2>Add an appointment</h2></div></div><div className="form-grid"><label>Clinician<input name="clinician" placeholder="Dr. Taylor" required minLength={2} maxLength={120} /></label><label>Specialty<input name="specialty" placeholder="Primary care" required minLength={2} maxLength={120} /></label><label>Date and time<input name="starts_at" type="datetime-local" min={localDateTime(0)} defaultValue={localDateTime(2)} required /></label><label>Reason<input name="reason" placeholder="Annual checkup" required minLength={3} maxLength={500} /></label></div>{error && <div className="form-error">{error}</div>}<div className="form-actions"><span>Only add details you’re comfortable storing in this demo.</span><button className="button button-primary" disabled={working}>{working ? "Saving…" : "Save appointment"}<Check size={16} /></button></div></form>}
      <section className="panel list-panel"><div className="panel-heading"><div><span className="panel-kicker">YOUR CARE CALENDAR</span><h2>{items.length} {items.length === 1 ? "visit" : "visits"}</h2></div></div>{items.length ? items.map((item) => <div className="appointment-row" key={item.id}><div className="date-tile"><b>{new Date(item.starts_at).getDate()}</b><span>{new Intl.DateTimeFormat("en", { month: "short" }).format(new Date(item.starts_at))}</span></div><div className="next-details"><b>{item.clinician}</b><span><Stethoscope size={14} /> {item.specialty}</span><small>{formatDate(item.starts_at, { weekday: "long", hour: "numeric", minute: "2-digit" })} · {item.reason}</small></div><span className={`status-pill ${item.status === "completed" ? "status-muted" : ""}`}><span /> {item.status}</span></div>) : <EmptyState icon={<CalendarDays size={20} />} title="A little room to plan" message="Add an appointment and it’ll be saved to your care calendar." />}</section>
    </div>
  );
}

function Records({ items, token, onCreated }: { items: MedicalRecord[]; token: string; onCreated: () => void }) {
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setWorking(true);
    setError("");
    const values = new FormData(event.currentTarget);
    try {
      await api<MedicalRecord>("/api/records", token, {
        method: "POST",
        body: JSON.stringify({
          title: values.get("title"),
          category: values.get("category"),
          provider: values.get("provider"),
          recorded_at: new Date(String(values.get("recorded_at")) + "T12:00:00").toISOString(),
          summary: values.get("summary"),
        }),
      });
      setShowForm(false);
      onCreated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save record.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <div className="page-section">
      <div className="page-heading"><div><div className="eyebrow">YOUR HEALTH, YOUR NOTES</div><h1>Medical records</h1><p>A personal place for the details you want to keep.</p></div><button className="button button-primary" onClick={() => setShowForm(!showForm)}>{showForm ? <X size={16} /> : <Plus size={16} />}{showForm ? "Close" : "Add a record"}</button></div>
      <div className="records-disclaimer"><ShieldCheck size={17} /><span>These notes are for your personal reference and are not reviewed or verified by a healthcare provider.</span></div>
      {showForm && <form className="panel inline-form" onSubmit={submit}><div className="panel-heading"><div><span className="panel-kicker">PERSONAL NOTE</span><h2>Add a record</h2></div></div><div className="form-grid"><label>Title<input name="title" placeholder="Blood test results" required minLength={2} maxLength={160} /></label><label>Category<input name="category" placeholder="Lab result, visit summary…" required minLength={2} maxLength={80} /></label><label>Provider<input name="provider" placeholder="Clinic or clinician" required minLength={2} maxLength={120} /></label><label>Date<input name="recorded_at" type="date" defaultValue={new Date().toISOString().slice(0, 10)} required /></label><label className="full-span">Your note<textarea name="summary" placeholder="Add a brief summary or reminder…" rows={3} required minLength={2} maxLength={5000} /></label></div>{error && <div className="form-error">{error}</div>}<div className="form-actions"><span>Keep sensitive information to a minimum.</span><button className="button button-primary" disabled={working}>{working ? "Saving…" : "Save record"}<Check size={16} /></button></div></form>}
      <section className="panel list-panel"><div className="panel-heading"><div><span className="panel-kicker">YOUR RECORDS</span><h2>{items.length} {items.length === 1 ? "record" : "records"}</h2></div></div>{items.length ? items.map((record) => <RecordRow key={record.id} record={record} expanded />) : <EmptyState icon={<ClipboardList size={20} />} title="Nothing here just yet" message="Save a personal note or visit summary to keep it close." />}</section>
    </div>
  );
}

function RecordRow({ record, expanded = false }: { record: MedicalRecord; expanded?: boolean }) {
  return <div className={`record-row ${expanded ? "record-row-expanded" : ""}`}><span className="record-icon"><ClipboardList size={17} /></span><div className="record-copy"><b>{record.title}</b><span>{record.category} <span className="record-dot">·</span> {record.provider}</span>{expanded && <p>{record.summary}</p>}</div><time>{formatDate(record.recorded_at)}</time></div>;
}

function Wellness({ token }: { token: string }) {
  const [messages, setMessages] = useState<ChatMessage[]>([{ role: "assistant", text: "Hi, I’m here to share gentle, general wellbeing ideas. What’s on your mind today?" }]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = text.trim();
    if (!message || working) return;
    setMessages((current) => [...current, { role: "user", text: message }]);
    setText("");
    setError("");
    setWorking(true);
    try {
      const result = await api<{ reply: string }>("/api/wellness/chat", token, {
        method: "POST",
        body: JSON.stringify({ message }),
      });
      setMessages((current) => [...current, { role: "assistant", text: result.reply }]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The wellness guide is unavailable right now.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <div className="page-section wellness-page">
      <div className="page-heading"><div><div className="eyebrow">A GENTLE PLACE TO CHECK IN</div><h1>Wellness guide</h1><p>Thoughtful, everyday ideas for your wellbeing.</p></div><span className="wellness-spark"><Sparkles size={20} /></span></div>
      <div className="wellness-safety"><ShieldCheck size={18} /><div><b>A gentle reminder</b><span>This guide offers general wellbeing information—not diagnoses, medical advice, or a replacement for your care team.</span></div></div>
      <section className="panel chat-panel">
        <div className="chat-heading"><span className="chat-avatar"><Sparkles size={17} /></span><div><b>Your wellness companion</b><span><i /> Here to listen</span></div><span className="general-label">GENERAL GUIDANCE</span></div>
        <div className="chat-messages" aria-live="polite">
          {messages.map((message, index) => <div key={`${index}-${message.role}`} className={`chat-message ${message.role === "user" ? "chat-user" : ""}`}><span className="message-avatar">{message.role === "assistant" ? <Sparkles size={14} /> : <UserRound size={14} />}</span><div className="message-bubble">{message.text}</div></div>)}
          {working && <div className="chat-message"><span className="message-avatar"><Sparkles size={14} /></span><div className="message-bubble typing"><i /><i /><i /></div></div>}
        </div>
        {error && <div className="form-error chat-error" role="alert">{error}</div>}
        <form className="chat-compose" onSubmit={submit}><input value={text} onChange={(event) => setText(event.target.value)} placeholder="Share what’s on your mind…" maxLength={2000} aria-label="Message the wellness guide" /><button className="send-button" disabled={!text.trim() || working} aria-label="Send message"><Send size={17} /></button></form>
        <div className="chat-footnote"><ShieldCheck size={14} /> Avoid sharing information that identifies you or someone else.</div>
      </section>
      <p className="wellness-emergency"><b>Need urgent help?</b> If you may be in immediate danger, contact your local emergency services now.</p>
    </div>
  );
}

function EmptyState({ icon, title, message }: { icon: ReactNode; title: string; message: string }) {
  return <div className="empty-state"><span className="empty-icon">{icon}</span><b>{title}</b><p>{message}</p></div>;
}
