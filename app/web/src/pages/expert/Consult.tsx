import { useState } from "react";
import { CheckCircle2, Clock, MessageCircleQuestion, Send } from "lucide-react";
import { api } from "../../api";
import { useToast } from "../../state";
import { fmtDate } from "../../ui";

export interface Consultation {
  id: number; estate_id: number; block_id: number; block: string | null; solution_code: string; solution_title: string;
  question: string; status: "pending" | "answered"; asked_by: string | null; asked_at: string; reply: string;
  decision: "confirmed" | "adjusted" | null; answered_by: string | null; answered_at: string | null;
}

/** Status + reply of one 'Ask Agronomist' question (used on M3 block cards, the Expert Inbox and Manager Priorities). */
export function ConsultStatus({ c, compact }: { c: Consultation; compact?: boolean }) {
  return (
    <div className={`consult ${c.status}`} data-testid="consult-status">
      <div className="consult-head">
        {c.status === "pending"
          ? <span className="badge warn"><Clock size={12} /> Waiting for agronomist</span>
          : <span className={`badge ${c.decision === "adjusted" ? "yellow" : "good"}`}><CheckCircle2 size={12} /> {c.decision === "adjusted" ? "Agronomist adjusted" : "Agronomist confirmed"}</span>}
        {!compact && <span className="muted small">{c.solution_title || "Block plan"}{c.block ? ` · Block ${c.block}` : ""}</span>}
      </div>
      {c.question && <div className="small"><b>{c.asked_by ?? "Manager"}:</b> {c.question}</div>}
      {c.status === "answered" && <div className="small consult-reply"><b>{c.answered_by ?? "Agronomist"}:</b> {c.reply}
        {c.answered_at && <span className="muted"> · {fmtDate(c.answered_at.slice(0, 10))}</span>}</div>}
    </div>
  );
}

/** Manager / admin: ask the agronomist about one recommendation. */
export function AskForm({ estateId, blockId, code, title, onDone }: { estateId: number; blockId: number; code: string; title: string; onDone(c: Consultation): void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false); const [q, setQ] = useState(""); const [busy, setBusy] = useState(false);
  if (!open) return <button type="button" className="btn sm" onClick={() => setOpen(true)} data-testid="ask-agronomist"><MessageCircleQuestion size={14} />Ask Agronomist</button>;
  const send = async () => {
    setBusy(true);
    try {
      const c = await api<Consultation>("/api/feature3/consultations", { method: "POST", json: { estate_id: estateId, block_id: blockId, solution_code: code, solution_title: title, question: q.trim() } });
      toast("Question sent to the agronomist"); setOpen(false); setQ(""); onDone(c);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <div className="consult-form" data-testid="ask-form">
      <textarea className="textarea" maxLength={2000} rows={2} value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="Optional: what is your doubt? (e.g. is this the right time for pollen spray?)" data-testid="ask-question" />
      <div className="actions"><button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>Cancel</button>
        <button type="button" className="btn primary sm" disabled={busy} onClick={send} data-testid="ask-submit"><Send size={14} />Send to agronomist</button></div>
    </div>
  );
}

/** Agronomist / admin: reply and confirm or adjust the recommendation. */
export function ReplyForm({ c, onDone }: { c: Consultation; onDone(c: Consultation): void }) {
  const toast = useToast();
  const [reply, setReply] = useState(""); const [busy, setBusy] = useState(false);
  const send = async (decision: "confirmed" | "adjusted") => {
    if (!reply.trim()) { toast("Write a short reply first", true); return; }
    setBusy(true);
    try {
      onDone(await api<Consultation>(`/api/feature3/consultations/${c.id}/reply`, { method: "POST", json: { reply: reply.trim(), decision } }));
      toast(decision === "confirmed" ? "Recommendation confirmed" : "Adjustment sent to the manager");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <div className="consult-form" data-testid="reply-form">
      <textarea className="textarea" maxLength={2000} rows={2} value={reply} onChange={(e) => setReply(e.target.value)}
        placeholder="Your answer (e.g. spray pollen 3 rounds, 2 days apart, from next week)" data-testid="reply-text" />
      <div className="actions">
        <button type="button" className="btn sm" disabled={busy} onClick={() => send("adjusted")} data-testid="reply-adjust">Adjust plan</button>
        <button type="button" className="btn primary sm" disabled={busy} onClick={() => send("confirmed")} data-testid="reply-confirm"><CheckCircle2 size={14} />Confirm plan</button>
      </div>
    </div>
  );
}
