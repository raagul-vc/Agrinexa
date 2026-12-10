import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Brain, CheckCircle2, ClipboardCheck, FlaskConical, Flower2, Inbox, RotateCcw } from "lucide-react";
import { api } from "../../api";
import { useAuth, useEstate, useLoad, useToast } from "../../state";
import { Card, Empty, ErrorBox, PageHead, Spinner, fmtDate } from "../../ui";
import { ConsultStatus, ReplyForm, type Consultation } from "./Consult";

interface M1Item { observation_id: number; block: string; block_id: number; palm: string | null; observed_on: string; flower_count: number | null; reasons: string[] }
interface M2Item { block_id: number; block: string; severity: string; tags: { kind: string; label: string }[];
  fertiliser: { title: string; items?: { name: string; product: string; dose_kg_per_palm_range: string }[] } | null }
interface M4Item { id: number; block: string; block_id: number; team_label: string | null; solution_code: string; outcome: string | null;
  completed_by: string | null; completed_at: string | null; completed_by_me: boolean }
interface Inbox { m1: { items: M1Item[]; unreviewed_total: number }; m2: { items: M2Item[] }; m3: { items: Consultation[] }; m4: { items: M4Item[] };
  counts: Record<"m1" | "m2" | "m3" | "m4", number> }

const TAG_TONE: Record<string, string> = { imbalance: "bad", leaf_missing: "warn", leaf_stale: "warn", low_ph: "yellow", dose: "info" };

function Group({ n, icon, title, sub, count, children, testid }: { n: string; icon: ReactNode; title: string; sub: string; count: number; children: ReactNode; testid: string }) {
  return (
    <Card title={<span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}><span className="badge brand">{n}</span>{title}<span className={`badge ${count ? "warn" : "good"}`} data-testid={`${testid}-count`}>{count}</span></span>}
      sub={sub} icon={icon}>
      <div className="grid" style={{ gap: 10 }} data-testid={testid}>{count ? children : <span className="muted small">Nothing waiting – all clear.</span>}</div>
    </Card>
  );
}

/** Agronomist landing page: only the items that need an expert decision, grouped by module. */
export default function ExpertInbox() {
  const { estate, estateId } = useEstate(); const { user } = useAuth(); const toast = useToast();
  const { data, error, reload } = useLoad(() => (estateId ? api<Inbox>(`/api/expert/inbox?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const [more, setMore] = useState(false);
  if (error) return <ErrorBox msg={error} />;
  if (!estateId) return <Card><Empty title="No estate yet" /></Card>;
  if (!data) return <Spinner label="Loading your inbox" />;
  const total = data.counts.m1 + data.counts.m2 + data.counts.m3 + data.counts.m4;
  const confirmDose = async (b: M2Item) => {
    try { await api("/api/feature3/consultations/confirm-dose", { method: "POST", json: { estate_id: estateId, block_id: b.block_id } }); toast(`Fertiliser dose confirmed for ${b.block}`); reload(); }
    catch (e: any) { toast(e.message, true); }
  };
  const verify = async (t: M4Item, decision: "accept" | "reopen") => {
    const note = decision === "reopen" ? window.prompt(`What must be re-checked on block ${t.block}?`) ?? "" : "";
    if (decision === "reopen" && note.trim().length < 3) return;
    try { await api(`/api/feature4/tasks/${t.id}/verify`, { method: "POST", json: { decision, note } }); toast(decision === "accept" ? `Task #${t.id} verified` : `Task #${t.id} sent back`); reload(); }
    catch (e: any) { toast(e.message, true); }
  };
  const m2 = more ? data.m2.items : data.m2.items.slice(0, 12);
  return (
    <div className="grid" style={{ gap: 18 }} data-testid="expert-inbox">
      <PageHead eyebrow={<><Inbox size={14} />Plant &amp; Flower Expert</>} title="Expert Inbox"
        sub={<>{estate?.name} · {total ? `${total} item${total > 1 ? "s" : ""} need your decision` : "Nothing waiting for you"} · {user?.full_name || user?.username}</>} />




      <Group n="M1" icon={<Flower2 size={16} />} title="Captures for expert review" sub={`AI is unsure on these · ${data.m1.unreviewed_total} capture(s) not reviewed yet in total`} count={data.counts.m1} testid="inbox-m1">
        {data.m1.items.map((o) => <Link key={o.observation_id} to={`/pollination/observations/${o.observation_id}`} className="inbox-row line link">
          <div><b>Block {o.block}{o.palm ? ` · Palm ${o.palm}` : ""}</b> <span className="muted small">{fmtDate(o.observed_on)} · {o.flower_count ?? 0} flower{o.flower_count === 1 ? "" : "s"}</span></div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>{o.reasons.map((r) => <span key={r} className="badge warn">{r}</span>)}<span className="badge outline">Review →</span></div>
        </Link>)}
      </Group>

      <Group n="M2" icon={<Brain size={16} />} title="Leaf, soil & fertiliser alerts" sub="Nutrient imbalance, missing or old leaf tests, acidic soil, and fertiliser doses to confirm" count={data.counts.m2} testid="inbox-m2">
        {m2.map((b) => <div key={b.block_id} className="inbox-row line">
          <div><b>Block {b.block}</b> <span style={{ display: "inline-flex", gap: 6, flexWrap: "wrap", marginLeft: 6 }}>{b.tags.map((t) => <span key={t.kind} className={`badge ${TAG_TONE[t.kind] ?? ""}`}>{t.label}</span>)}</span>
            {b.fertiliser?.items?.length ? <div className="muted small" style={{ marginTop: 4 }}>{b.fertiliser.items.map((i) => `${i.name}: ${i.product} ${i.dose_kg_per_palm_range} kg/palm`).join(" · ")}</div> : null}</div>
          <div className="actions"><Link className="btn ghost sm" to={`/learning?block_id=${b.block_id}`}>Field data</Link>
            {b.tags.some((t) => t.kind === "dose") && <button className="btn primary sm" onClick={() => confirmDose(b)} data-testid="confirm-dose"><CheckCircle2 size={14} />Confirm dose</button>}</div>
        </div>)}
        {data.m2.items.length > 12 && <button className="btn ghost sm" onClick={() => setMore(!more)}>{more ? "Show fewer" : `Show all ${data.m2.items.length} blocks`}</button>}
      </Group>

      <Group n="M3" icon={<FlaskConical size={16} />} title="Ask Agronomist questions" sub="Managers want your confirmation before acting on a recommendation" count={data.counts.m3} testid="inbox-m3">
        {data.m3.items.map((c) => <div key={c.id} className="inbox-row"><ConsultStatus c={c} />
          <ReplyForm c={c} onDone={() => reload()} />
          <Link className="small" to={`/simulator?block_id=${c.block_id}`}>Open Block {c.block} solutions →</Link></div>)}
      </Group>

      <Group n="M4" icon={<ClipboardCheck size={16} />} title="Completed inspections awaiting verification" sub="A second person must accept the worker's result" count={data.counts.m4} testid="inbox-m4">
        {data.m4.items.map((t) => <div key={t.id} className="inbox-row line">
          <div><b>Task #{t.id} · Block {t.block}</b> <span className="muted small">{t.team_label ?? ""}{t.outcome ? ` · ${t.outcome.replace(/_/g, " ")}` : ""} · done by {t.completed_by ?? "–"}{t.completed_at ? ` on ${fmtDate(t.completed_at.slice(0, 10))}` : ""}</span></div>
          {t.completed_by_me ? <span className="muted small">You completed this – someone else must verify</span> :
            <div className="actions"><Link className="btn ghost sm" to="/inspection">Details</Link>
              <button className="btn sm" onClick={() => verify(t, "reopen")}><RotateCcw size={14} />Send back</button>
              <button className="btn primary sm" onClick={() => verify(t, "accept")} data-testid="inbox-verify"><CheckCircle2 size={14} />Verify</button></div>}
        </div>)}
      </Group>
    </div>
  );
}
