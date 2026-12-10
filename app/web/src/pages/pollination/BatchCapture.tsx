import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, FileArchive, Loader2, Trash2, UploadCloud, Wand2 } from "lucide-react";
import { SOURCE_LABEL, api, type CaptureSource } from "../../api";
import { useEstate, useToast } from "../../state";
import { Card, Empty, estateLabel } from "../../ui";

const MAX_FILES = 200;
const MAX_MB = 200;
const MEDIA = /\.(jpe?g|png|mp4|mov)$/i;

interface Route { name: string; block_code: string | null; palm_tag: string | null; device_id: string | null; auto: Record<string, string>; matched: boolean }
interface Row { name: string; size: number | null; block: string; palm: string; device: string; auto: Record<string, string> }

/** File names inside a .zip, read from its central directory (no extraction, no extra library). */
async function zipNames(f: File): Promise<string[]> {
  const tail = new DataView(await f.slice(Math.max(0, f.size - 65557)).arrayBuffer());
  let eocd = -1;
  for (let i = tail.byteLength - 22; i >= 0; i--) if (tail.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  if (eocd < 0) throw new Error(`${f.name} is not a readable .zip`);
  const cdSize = tail.getUint32(eocd + 12, true), cdOff = tail.getUint32(eocd + 16, true);
  if (cdOff === 0xffffffff) throw new Error(`${f.name} is a ZIP64 archive – split it into zips under 4 GB`);
  const cd = new DataView(await f.slice(cdOff, cdOff + cdSize).arrayBuffer());
  const dec = new TextDecoder();
  const out: string[] = [];
  for (let p = 0; p + 46 <= cd.byteLength && cd.getUint32(p, true) === 0x02014b50;) {
    const nl = cd.getUint16(p + 28, true), xl = cd.getUint16(p + 30, true), cl = cd.getUint16(p + 32, true);
    const name = dec.decode(new Uint8Array(cd.buffer, cd.byteOffset + p + 46, nl));
    const base = name.split("/").pop() ?? "";
    if (!name.endsWith("/") && !name.startsWith("__MACOSX/") && !base.startsWith(".") && MEDIA.test(name)) out.push(name);
    p += 46 + nl + xl + cl;
  }
  return out;
}

/** Smart batch: drop many photos / videos or .zip bundles from Meta glasses or a field camera. Each file is routed to
 *  its block + palm from its name (e.g. B001_R12-P07.jpg, B005/P14.jpg, B012-R03-P02_glasses07.jpg). Files that
 *  cannot be routed must be filled in before upload – analysis never runs without a block and palm ID. */
export default function BatchCapture() {
  const { estates, estate, estateId, setEstateId } = useEstate();
  const toast = useToast(); const nav = useNavigate();
  const [source, setSource] = useState<CaptureSource>("meta_glasses");
  const [device, setDevice] = useState("");
  const [useExif, setUseExif] = useState(true);
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [files, setFiles] = useState<File[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false); const [reading, setReading] = useState(false); const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const codes = new Set((estate?.blocks ?? []).map((b) => b.code.toUpperCase()));
  const needDevice = source === "camera" || source === "meta_glasses";
  const today = new Date().toISOString().slice(0, 10);

  // Re-route whenever the file list, estate or source changes (server parses names; nothing is stored).
  useEffect(() => {
    if (!files.length || !estateId) { setRows([]); return; }
    let live = true;
    (async () => {
      setReading(true);
      try {
        const named: { name: string; size: number | null }[] = [];
        for (const f of files) {
          if (/\.zip$/i.test(f.name)) (await zipNames(f)).forEach((n) => named.push({ name: n, size: null }));
          else named.push({ name: f.name, size: f.size });
        }
        if (named.length > MAX_FILES) toast(`Up to ${MAX_FILES} photos / videos per batch – remove some files`, true);
        const res = await api<{ files: Route[] }>("/api/feature1/ingest/batch/preview", { method: "POST",
          json: { estate_id: estateId, names: named.slice(0, MAX_FILES).map((x) => x.name), source, device_id: "" } });
        if (!live) return;
        setRows((prev) => res.files.map((r, i) => {
          const old = prev.find((p) => p.name === r.name);
          return old ?? { name: r.name, size: named[i]?.size ?? null, block: r.block_code ?? "", palm: r.palm_tag ?? "", device: r.auto.device_id ?? "", auto: r.auto };
        }));
      } catch (e: any) { toast(e.message, true); } finally { if (live) setReading(false); }
    })();
    return () => { live = false; };
  }, [files, estateId, source]); // eslint-disable-line react-hooks/exhaustive-deps

  const add = (list: FileList | null | undefined) => {
    if (!list?.length) return;
    const ok = Array.from(list).filter((f) => {
      if (!MEDIA.test(f.name) && !/\.zip$/i.test(f.name)) { toast(`${f.name}: use JPG, PNG, MP4, MOV or a .zip of them`, true); return false; }
      if (!/\.zip$/i.test(f.name) && f.size > MAX_MB * 1048576) { toast(`${f.name} is larger than ${MAX_MB} MB`, true); return false; }
      return true;
    });
    setFiles((cur) => { const seen = new Set(cur.map((f) => `${f.name}:${f.size}`)); return [...cur, ...ok.filter((f) => !seen.has(`${f.name}:${f.size}`))]; });
    if (input.current) input.current.value = "";
  };

  const problems = (r: Row) => {
    const p: string[] = [];
    if (!r.block.trim()) p.push("block"); else if (!codes.has(r.block.trim().toUpperCase())) p.push(`no block ${r.block}`);
    if (!r.palm.trim()) p.push("palm ID");
    if (needDevice && !r.device.trim() && !device.trim()) p.push("device ID");
    return p;
  };
  const bad = rows.filter((r) => problems(r).length);
  const autoOk = rows.filter((r) => r.auto.block_code && r.auto.palm_tag && !problems(r).length).length;
  const dateOk = useExif || (/^\d{4}-\d{2}-\d{2}$/.test(date) && date <= today);
  const valid = !!estateId && rows.length > 0 && rows.length <= MAX_FILES && !bad.length && dateOk && !reading;
  const set = (name: string, k: "block" | "palm" | "device", v: string) => setRows((rs) => rs.map((r) => (r.name === name ? { ...r, [k]: v } : r)));

  const submit = async () => {
    if (!valid || !estateId) { toast("Fill in the block and palm ID for every file first", true); return; }
    setBusy(true);
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("estate_id", String(estateId)); fd.append("source", source); fd.append("device_id", device.trim());
    if (!useExif) fd.append("observed_on", date);
    fd.append("use_exif_date", String(useExif));
    fd.append("routes", JSON.stringify(Object.fromEntries(rows.map((r) => [r.name, { block_code: r.block.trim().toUpperCase(), palm_tag: r.palm.trim(), device_id: r.device.trim() }]))));
    try {
      const res = await api<{ count: number; observations: { block: string }[] }>("/api/feature1/ingest/batch", { method: "POST", body: fd });
      const blocks = new Set(res.observations.map((o) => o.block)).size;
      toast(`Uploaded ${res.count} captures to ${blocks} block${blocks > 1 ? "s" : ""} – analysis started, results save automatically`);
      nav("/pollination/observations");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  if (!estates.length) return <Card><Empty title="No estates yet">An administrator needs to add an estate and its blocks first.</Empty></Card>;
  return (
    <div className="grid" style={{ gap: 18 }} data-testid="batch-capture">
      <Card title="Batch settings">
        <div className="form-grid">
          <label className="field"><span>Estate *</span>
            <select className="select" value={estateId ?? ""} onChange={(e) => setEstateId(Number(e.target.value))}>
              {estates.map((e) => <option key={e.id} value={e.id}>{estateLabel(e)}</option>)}</select></label>
          <label className="field"><span>Captured with *</span>
            <select className="select" value={source} onChange={(e) => setSource(e.target.value as CaptureSource)} data-testid="batch-source">
              {Object.entries(SOURCE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          {needDevice && <label className="field"><span>Device ID (for files without one in the name)</span>
            <input className="input" value={device} onChange={(e) => setDevice(e.target.value)} maxLength={64} placeholder="e.g. glasses-07" data-testid="batch-device" /></label>}
          <label className="field"><span>Date *</span>
            <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <label className="small" style={{ display: "inline-flex", gap: 6, alignItems: "center", whiteSpace: "nowrap" }}>
                <input type="checkbox" checked={useExif} onChange={(e) => setUseExif(e.target.checked)} />Photo date (EXIF), else today</label>
              {!useExif && <input className="input" type="date" value={date} max={today} onChange={(e) => setDate(e.target.value)} />}</span></label>
        </div>
      </Card>

      <Card title="Photos, videos or .zip bundles" sub="Name files like B001_R12-P07.jpg, B005/P14.jpg or B012-R03-P02_glasses07.jpg and they route themselves">
        <div className={`dropzone${over ? " over" : ""}`} role="button" tabIndex={0} onClick={() => input.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }} data-testid="batch-dropzone">
          <div className="ic"><FileArchive size={24} /></div>
          <b>Drop a glasses / camera export here or click to browse</b>
          <span className="muted small">Many files or .zip bundles · up to {MAX_FILES} photos / videos · max {MAX_MB} MB each</span>
        </div>
        <input ref={input} type="file" accept=".jpg,.jpeg,.png,.mp4,.mov,.zip" multiple hidden onChange={(e) => add(e.target.files)} data-testid="batch-input" />
        {files.length > 0 && <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 12 }}>
          {files.map((f) => <span key={`${f.name}:${f.size}`} className="badge outline">{/\.zip$/i.test(f.name) && <FileArchive size={12} />} {f.name}</span>)}
          <button className="btn ghost sm" disabled={busy} onClick={() => { setFiles([]); setRows([]); }}><Trash2 size={14} />Clear</button></div>}
      </Card>

      {(rows.length > 0 || reading) && <Card title={<span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}><Wand2 size={16} />Auto-routing preview</span>}
        sub={reading ? "Reading file names…" : `${rows.length} files · ${autoOk} routed automatically · ${bad.length} need your input`}>
        <div className="table-wrap" style={{ maxHeight: 460, overflow: "auto" }}>
          <table className="table small" data-testid="route-table">
            <thead><tr><th>File</th><th>Block *</th><th>Palm ID *</th><th>Device</th><th>Status</th></tr></thead>
            <tbody>{rows.map((r) => { const p = problems(r); return (
              <tr key={r.name} className={p.length ? "route-bad" : ""} data-testid="route-row">
                <td title={r.name} style={{ maxWidth: 280, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.name}</td>
                <td><select className="select sm" value={r.block.toUpperCase()} onChange={(e) => set(r.name, "block", e.target.value)} aria-invalid={p.some((x) => x.includes("block"))} data-testid="route-block">
                  <option value="">Choose…</option>{(estate?.blocks ?? []).map((b) => <option key={b.id} value={b.code.toUpperCase()}>{b.code}</option>)}</select></td>
                <td><input className="input sm" value={r.palm} maxLength={64} onChange={(e) => set(r.name, "palm", e.target.value)} placeholder="e.g. R12-P07" aria-invalid={!r.palm.trim()} data-testid="route-palm" /></td>
                <td><input className="input sm" value={r.device} maxLength={64} onChange={(e) => set(r.name, "device", e.target.value)} placeholder={device || (needDevice ? "required" : "–")} /></td>
                <td>{p.length ? <span className="badge warn" data-testid="route-missing">Needs {p.join(", ")}</span>
                  : r.auto.block_code && r.auto.palm_tag ? <span className="badge good"><CheckCircle2 size={12} /> Auto</span> : <span className="badge info">Filled in</span>}</td>
              </tr>); })}</tbody>
          </table>
        </div>
      </Card>}

      <div className="actions">
        {!valid && !busy && <span className="muted small" data-testid="batch-hint">{!rows.length ? "Add files to see where each one goes" : bad.length ? `${bad.length} file(s) still need a block / palm ID` : "Check the date"}</span>}
        <button className="btn primary lg" disabled={!valid || busy} onClick={submit} data-testid="batch-submit">
          {busy ? <Loader2 size={17} className="spin" /> : <UploadCloud size={17} />}
          {busy ? "Uploading…" : `Upload & analyse ${rows.length || ""} file${rows.length === 1 ? "" : "s"}`}</button>
      </div>
    </div>
  );
}
