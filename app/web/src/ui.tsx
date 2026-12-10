import { useEffect, useState, type ReactNode } from "react";
import { Loader2, Inbox, X, ImageOff } from "lucide-react";
import { blobUrl } from "./api";

export const fmt = (v: number | null | undefined, d = 0) => (v == null ? "–" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d }));
export const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
export const human = (s: string | null | undefined) => (s ? s.replaceAll("_", " ") : "–");
export const fmtDate = (s: string | null | undefined) => (s ? new Date(s.length === 10 ? s + "T00:00:00" : s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "–");
export const initials = (s: string) => s.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("") || "U";

export function PageHead({ eyebrow, title, sub, actions }: { eyebrow?: ReactNode; title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h1>{title}</h1>{sub && <p>{sub}</p>}</div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

export function Card({ title, sub, icon, right, children, pad = true, className = "" }: { title?: ReactNode; sub?: ReactNode; icon?: ReactNode; right?: ReactNode; children: ReactNode; pad?: boolean; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {title && <div className="card-head"><h3>{icon}{title}{sub && <span className="sub">· {sub}</span>}</h3>{right}</div>}
      <div className={pad ? "card-body" : ""}>{children}</div>
    </section>
  );
}

export function Kpi({ icon, label, value, hint, tone = "" }: { icon: ReactNode; label: string; value: ReactNode; hint?: ReactNode; tone?: "" | "amber" | "blue" | "red" }) {
  return (
    <div className="card kpi">
      <div className={`ic ${tone}`}>{icon}</div>
      <div><div className="k">{label}</div><div className="v num">{value}</div>{hint && <div className="d">{hint}</div>}</div>
    </div>
  );
}

const STATUS: Record<string, [string, string]> = {
  done: ["good", "Analysed"], processing: ["info", "Analysing"], queued: ["info", "Queued"], failed: ["bad", "Failed"],
  active: ["good", "Active"], harvested: ["brand", "Harvested"], aborted: ["warn", "Aborted"], lost: ["bad", "Lost"],
};
export function StatusBadge({ s }: { s: string }) {
  const [tone, text] = STATUS[s] ?? ["", s];
  return <span className={`badge ${tone}`}><span className="dot" />{text}</span>;
}
/** Only automated-test data is flagged in the UI; real and sample data show no badge (data_class stays in the API). */
export function DataBadge({ c }: { c: string }) {
  if (c !== "test") return null;
  return <span className="badge warn" title="Test data - not from a real estate">Test data</span>;
}
/** Estate name for selectors: only test estates get a suffix. */
export const estateLabel = (e: { name: string; data_class: string }) => e.name + (e.data_class === "test" ? " (test)" : "");

export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div className="empty"><Loader2 className="spin" size={22} /><span>{label}…</span></div>;
}
export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return <div className="empty"><div className="ic">{icon ?? <Inbox size={22} />}</div><b>{title}</b>{children && <div>{children}</div>}</div>;
}
export function ErrorBox({ msg }: { msg: string }) {
  return <div className="card"><Empty title="Something went wrong" icon={<X size={22} />}>{msg}</Empty></div>;
}

export function AuthImg({ src, alt, className, fallback }: { src: string; alt: string; className?: string; fallback?: ReactNode }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true; setFailed(false);
    blobUrl(src).then((u) => alive && setUrl(u)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [src]);
  if (failed) return <>{fallback ?? <div className={className} style={{ display: "grid", placeItems: "center" }}><ImageOff size={16} className="muted" /></div>}</>;
  if (!url) return <div className={`${className ?? ""} skeleton`} />;
  return <img src={url} alt={alt} className={className} loading="lazy" />;
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose(): void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`card modal${wide ? " wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="card-head"><h3>{title}</h3><button className="btn ghost sm" onClick={onClose} aria-label="Close"><X size={16} /></button></div>
        <div className="card-body">{children}</div>
      </div>
    </div>
  );
}

export function Ring({ value, label }: { value: number; label: string }) {
  const r = 52, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, value));
  return (
    <div className="ring">
      <svg width="120" height="120" viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r={r} fill="none" stroke="var(--surface-3)" strokeWidth="10" />
        <circle cx="60" cy="60" r={r} fill="none" stroke="var(--series-1)" strokeWidth="10" strokeLinecap="round" strokeDasharray={`${(v / 100) * c} ${c}`} />
      </svg>
      <div className="lbl"><div><b className="num">{fmt(value, 1)}%</b><span>{label}</span></div></div>
    </div>
  );
}
