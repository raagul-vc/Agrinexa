import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ClipboardList, Plus, Sprout } from "lucide-react";
import { api, type Tag } from "../../api";
import { useAuth, useEstate, useLoad, useToast } from "../../state";
import { Card, Empty, ErrorBox, Modal, PageHead, Spinner, StatusBadge, fmtDate, human } from "../../ui";

const SEX_BADGE: Record<string, string> = { male: "info", female: "brand", unknown: "outline" };

export default function Census() {
  const { estate, estateId } = useEstate(); const { can } = useAuth(); const nav = useNavigate(); const toast = useToast();
  const [block, setBlock] = useState<number | "">(""); const [sex, setSex] = useState(""); const [open, setOpen] = useState(false);
  const [params] = useSearchParams();
  useEffect(() => {
    const wanted = Number(params.get("block"));
    setBlock(estate?.blocks.find((b) => b.id === wanted)?.id ?? estate?.blocks[0]?.id ?? "");
  }, [estate, params]);
  const { data, loading, error, reload } = useLoad(() => (block ? api<Tag[]>(`/api/feature1/census/tags?block_id=${block}`) : Promise.resolve([])), [block]);
  const rows = (data ?? []).filter((t) => !sex || t.sex === sex);
  const [f, setF] = useState({ palm: "", code: "", sex: "female", first: new Date().toISOString().slice(0, 10), notes: "" });
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><ClipboardList size={14} />Pollination Intelligence</>} title="Field census"
        sub="Measured records for pollination: tag an inflorescence, log visits with weevil counts, and record the bunch analysis at harvest."
        actions={can("field", "agronomist", "admin") && block && <button className="btn primary" onClick={() => setOpen(true)}><Plus size={16} />Tag inflorescence</button>} />
      <div className="toolbar">
        <select className="select" style={{ width: 190 }} value={block} onChange={(e) => setBlock(Number(e.target.value))} aria-label="Block">
          {estate?.blocks.length ? estate.blocks.map((b) => <option key={b.id} value={b.id}>Block {b.code}</option>) : <option value="">No blocks</option>}
        </select>
        <div className="seg">{[["", "All"], ["female", "Female"], ["male", "Male"], ["unknown", "Unknown"]].map(([v, l]) =>
          <button key={v} className={sex === v ? "on" : ""} onClick={() => setSex(v)}>{l}</button>)}</div>
      </div>
      {error ? <ErrorBox msg={error} /> : (
        <Card pad={false}>
          {loading && !data ? <Spinner /> : !rows.length ? <Empty title="No tagged inflorescences" icon={<Sprout size={22} />}>Tag an inflorescence on a palm to start recording visits.</Empty> : (
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Tag</th><th>Palm</th><th>Sex</th><th>First seen</th><th>Visits</th><th>Latest stage</th><th>Fruit set</th><th>Status</th></tr></thead>
              <tbody>{rows.map((t) => (
                <tr key={t.id} className="click" onClick={() => nav(`/pollination/census/${t.id}`)}>
                  <td className="strong">{t.tag_code}</td><td>{t.palm}</td><td><span className={`badge ${SEX_BADGE[t.sex]}`} style={{ textTransform: "capitalize" }}>{t.sex}</span></td>
                  <td>{fmtDate(t.first_seen)}</td><td className="num">{t.visits}</td><td style={{ textTransform: "capitalize" }}>{human(t.last_stage)}</td>
                  <td className="num strong">{t.fruit_set_pct == null ? <span className="muted">–</span> : `${t.fruit_set_pct}%`}</td><td><StatusBadge s={t.status} /></td>
                </tr>))}</tbody></table></div>
          )}
        </Card>
      )}
      {open && (
        <Modal title="Tag an inflorescence" onClose={() => setOpen(false)}>
          <form className="grid" style={{ gap: 14 }} onSubmit={async (e) => {
            e.preventDefault();
            try {
              const t = await api<Tag>("/api/feature1/census/tags", { method: "POST", json: { estate_id: estateId, block_id: block, palm_tag: f.palm.trim(), tag_code: f.code.trim(), sex: f.sex, first_seen: f.first, notes: f.notes } });
              toast("Inflorescence tagged"); setOpen(false); reload(); nav(`/pollination/census/${t.id}`);
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Palm tag</span><input className="input" required maxLength={64} value={f.palm} onChange={(e) => setF({ ...f, palm: e.target.value })} placeholder="R12-P07" /></label>
              <label className="field"><span>Inflorescence tag</span><input className="input" required maxLength={64} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} placeholder="F-001" /></label>
              <label className="field"><span>Sex</span><select className="select" value={f.sex} onChange={(e) => setF({ ...f, sex: e.target.value })}>
                <option value="female">Female</option><option value="male">Male</option><option value="unknown">Unknown</option></select></label>
              <label className="field"><span>First seen</span><input className="input" type="date" required max={new Date().toISOString().slice(0, 10)} value={f.first} onChange={(e) => setF({ ...f, first: e.target.value })} /></label>
            </div>
            <label className="field"><span>Notes</span><input className="input" maxLength={2000} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
            <div className="actions"><button className="btn primary">Create tag</button><button type="button" className="btn ghost" onClick={() => setOpen(false)}>Cancel</button></div>
          </form>
        </Modal>
      )}
    </div>
  );
}
