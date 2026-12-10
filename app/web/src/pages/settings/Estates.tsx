import { useState } from "react";
import { Building2, MapPin, Plus } from "lucide-react";
import { api, type Estate } from "../../api";
import { useAuth, useEstate, useToast } from "../../state";
import { Card, DataBadge, Empty, Modal, PageHead } from "../../ui";

export default function Estates() {
  const { estates, reload } = useEstate(); const { can } = useAuth(); const toast = useToast();
  const [modal, setModal] = useState<null | { kind: "estate" } | { kind: "block"; e: Estate } | { kind: "coords"; e: Estate }>(null);
  const [f, setF] = useState<Record<string, string>>({});
  const admin = can("admin");
  const submit = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast(ok); setModal(null); setF({}); await reload(); } catch (x: any) { toast(x.message, true); } };
  const num = (s?: string) => (s === undefined || s === "" ? null : Number(s));
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><Building2 size={14} />Settings</>} title="Estates & blocks"
        actions={admin && <button className="btn primary" onClick={() => { setF({ dc: "real" }); setModal({ kind: "estate" }); }}><Plus size={16} />Add estate</button>} />
      {!estates.length ? <Card><Empty title="No estates yet" icon={<Building2 size={22} />}>{admin ? "Add your first estate." : "Ask an administrator to add your estate."}</Empty></Card> : (
        <div className="grid g-2">{estates.map((e) => (
          <section key={e.id} className="card">
            <div className="card-head"><h3><Building2 size={16} />{e.name} <DataBadge c={e.data_class} /></h3>
              {admin && <div className="actions"><button className="btn sm" onClick={() => {
                  setF({ lat: e.latitude != null ? String(e.latitude) : "", lon: e.longitude != null ? String(e.longitude) : "", region: e.region ?? "", country: e.country ?? "" });
                  setModal({ kind: "coords", e });
                }}><MapPin size={14} />Edit</button>
                <button className="btn sm" onClick={() => { setF({}); setModal({ kind: "block", e }); }}><Plus size={14} />Block</button></div>}</div>
            <div className="card-body grid" style={{ gap: 12 }}>
              <dl className="kv"><dt>Region</dt><dd>{[e.region, e.country].filter(Boolean).join(", ") || "–"}</dd>
                <dt>Location</dt><dd>{e.latitude != null ? `${e.latitude.toFixed(4)}, ${e.longitude?.toFixed(4)}` : <span className="muted">Not set</span>}</dd>
                <dt>Blocks</dt><dd>{e.blocks.length}</dd></dl>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>{e.blocks.map((b) => <span key={b.id} className="badge outline">{b.code}{b.planting_year ? ` · ${b.planting_year}` : ""}</span>)}</div>
            </div>
          </section>))}</div>
      )}

      {modal?.kind === "estate" && <Modal title="Add estate" onClose={() => setModal(null)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={(ev) => { ev.preventDefault();
          if (((f.lat ?? "") === "") !== ((f.lon ?? "") === "")) return toast("Give both latitude and longitude, or neither", true);
          submit(() => api("/api/estates", { method: "POST", json: { name: f.name, region: f.region ?? "", country: f.country ?? "", data_class: f.dc ?? "real", latitude: num(f.lat), longitude: num(f.lon) } }), "Estate added"); }}>
          <label className="field"><span>Estate name</span><input className="input" required maxLength={128} value={f.name ?? ""} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <div className="form-grid">
            <label className="field"><span>Region / state</span><input className="input" value={f.region ?? ""} onChange={(e) => setF({ ...f, region: e.target.value })} /></label>
            <label className="field"><span>Country</span><input className="input" value={f.country ?? ""} onChange={(e) => setF({ ...f, country: e.target.value })} /></label>
            <label className="field"><span>Latitude</span><input className="input" type="number" step="0.0001" min={-90} max={90} value={f.lat ?? ""} onChange={(e) => setF({ ...f, lat: e.target.value })} /></label>
            <label className="field"><span>Longitude</span><input className="input" type="number" step="0.0001" min={-180} max={180} value={f.lon ?? ""} onChange={(e) => setF({ ...f, lon: e.target.value })} /></label>
          </div>
          <label className="field"><span>Data type</span><select className="select" value={f.dc ?? "real"} onChange={(e) => setF({ ...f, dc: e.target.value })}>
            <option value="real">Real estate</option><option value="demo">Sample / training data</option></select></label>
          <div className="actions"><button className="btn primary">Add estate</button></div>
        </form></Modal>}

      {modal?.kind === "block" && <Modal title={`Add block to ${modal.e.name}`} onClose={() => setModal(null)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={(ev) => { ev.preventDefault();
          submit(() => api(`/api/estates/${modal.e.id}/blocks`, { method: "POST", json: { code: f.code, planting_year: num(f.py), area_ha: num(f.area) } }), "Block added"); }}>
          <div className="form-grid">
            <label className="field"><span>Block code</span><input className="input" required maxLength={64} value={f.code ?? ""} onChange={(e) => setF({ ...f, code: e.target.value })} /></label>
            <label className="field"><span>Planting year</span><input className="input" type="number" min={1900} max={2100} value={f.py ?? ""} onChange={(e) => setF({ ...f, py: e.target.value })} /></label>
            <label className="field"><span>Area (ha)</span><input className="input" type="number" step="0.1" min={0.1} value={f.area ?? ""} onChange={(e) => setF({ ...f, area: e.target.value })} /></label>
          </div>
          <div className="actions"><button className="btn primary">Add block</button></div>
        </form></Modal>}

      {modal?.kind === "coords" && <Modal title={`Edit ${modal.e.name}`} onClose={() => setModal(null)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={(ev) => { ev.preventDefault();
          const hasLat = (f.lat ?? "").trim() !== "";
          const hasLon = (f.lon ?? "").trim() !== "";
          if (hasLat !== hasLon) return toast("Give both latitude and longitude, or neither", true);
          const json: Record<string, unknown> = { region: f.region ?? "", country: f.country ?? "" };
          if (hasLat && hasLon) { json.latitude = Number(f.lat); json.longitude = Number(f.lon); }
          submit(() => api(`/api/estates/${modal.e.id}`, { method: "PATCH", json }), "Estate updated"); }}>
          <div className="form-grid">
            <label className="field"><span>Region / state</span><input className="input" value={f.region ?? ""} onChange={(e) => setF({ ...f, region: e.target.value })} /></label>
            <label className="field"><span>Country</span><input className="input" value={f.country ?? ""} onChange={(e) => setF({ ...f, country: e.target.value })} /></label>
            <label className="field"><span>Latitude</span><input className="input" type="number" step="0.0001" min={-90} max={90} value={f.lat ?? ""} onChange={(e) => setF({ ...f, lat: e.target.value })} /></label>
            <label className="field"><span>Longitude</span><input className="input" type="number" step="0.0001" min={-180} max={180} value={f.lon ?? ""} onChange={(e) => setF({ ...f, lon: e.target.value })} /></label>
          </div>
          <div className="actions"><button className="btn primary">Save</button></div>
        </form></Modal>}
    </div>
  );
}
