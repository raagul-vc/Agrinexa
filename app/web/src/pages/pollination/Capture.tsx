import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Camera, FileVideo, ImagePlus, Loader2, Plus, Trash2, UploadCloud, X } from "lucide-react";
import { SOURCE_LABEL, api, type CaptureSource } from "../../api";
import { useEstate, useToast } from "../../state";
import { Card, Empty, PageHead, estateLabel } from "../../ui";
import BatchCapture from "./BatchCapture";

const MAX_MB = 200;
const MAX_FILES = 30;
const isVid = (f: File) => /\.(mp4|mov)$/i.test(f.name);
const mb = (f: File) => `${(f.size / 1048576).toFixed(1)} MB`;

/** New capture: one palm at a time, or a smart batch that routes every file to its block + palm automatically. */
export default function Capture() {
  const [sp, setSp] = useSearchParams();
  const batch = sp.get("mode") === "batch";
  const set = (b: boolean) => { const n = new URLSearchParams(sp); if (b) n.set("mode", "batch"); else n.delete("mode"); setSp(n, { replace: true }); };
  return (
    <div className="grid" style={{ gap: 20, maxWidth: batch ? 1100 : 860 }}>
      <PageHead eyebrow={<><Camera size={14} />Pollination</>} title="New capture"
        actions={<div className="seg" role="tablist" data-testid="capture-mode">
          <button type="button" className={batch ? "" : "on"} onClick={() => set(false)} data-testid="mode-single">One palm</button>
          <button type="button" className={batch ? "on" : ""} onClick={() => set(true)} data-testid="mode-batch">Smart batch (glasses / camera)</button></div>} />
      {batch ? <BatchCapture /> : <SingleCapture />}
    </div>
  );
}

function SingleCapture() {
  const { estates, estate, estateId, setEstateId } = useEstate();
  const toast = useToast(); const nav = useNavigate();
  const [blockId, setBlockId] = useState<number | "">("");
  const [palm, setPalm] = useState(""); const [notes, setNotes] = useState("");
  const [source, setSource] = useState<CaptureSource>("upload"); const [device, setDevice] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [files, setFiles] = useState<File[]>([]);
  const [over, setOver] = useState(false); const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [touched, setTouched] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);
  const [params] = useSearchParams();
  useEffect(() => {
    const wanted = Number(params.get("block"));
    setBlockId(estate?.blocks.find((b) => b.id === wanted)?.id ?? estate?.blocks[0]?.id ?? "");
  }, [estate, params]);

  const pick = (list: FileList | null | undefined) => {
    if (!list?.length) return;
    const ok: File[] = [];
    for (const f of Array.from(list)) {
      if (!/\.(jpe?g|png|mp4|mov)$/i.test(f.name)) { toast(`${f.name}: use a JPG or PNG photo, or an MP4 / MOV video`, true); continue; }
      if (f.size > MAX_MB * 1048576) { toast(`${f.name} is larger than ${MAX_MB} MB`, true); continue; }
      ok.push(f);
    }
    setFiles((cur) => {
      const seen = new Set(cur.map((f) => `${f.name}:${f.size}`));
      const next = [...cur, ...ok.filter((f) => !seen.has(`${f.name}:${f.size}`))];
      if (next.length > MAX_FILES) toast(`Up to ${MAX_FILES} files per batch – the first ${MAX_FILES} were kept`, true);
      return next.slice(0, MAX_FILES);
    });
    if (input.current) input.current.value = "";
    setTouched(true);
  };
  const one = files.length === 1 ? files[0] : null;
  const today = new Date().toISOString().slice(0, 10);
  const needDevice = source === "camera" || source === "meta_glasses";
  const errs: Record<string, string> = {};
  if (!estateId) errs.estate = "Choose an estate";
  if (!blockId) errs.block = "Choose a block";
  if (!palm.trim()) errs.palm = "Palm ID is required";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date > today) errs.date = "Enter a valid date (not in the future)";
  if (!source) errs.source = "Choose how it was captured";
  if (needDevice && !device.trim()) errs.device = "Device ID is required for camera / Meta glasses";
  if (!files.length) errs.files = "Add at least one photo or video";
  const valid = Object.keys(errs).length === 0;
  const show = (k: string) => (touched || k === "palm" && palm !== "" || k === "device" && device !== "") && errs[k]
    ? <em className="field-err" data-testid={`err-${k}`}>{errs[k]}</em> : null;
  const idsOk = !errs.estate && !errs.block && !errs.palm && !errs.date && !errs.source && !errs.device;
  const step = !idsOk ? 1 : !files.length ? 2 : 3;

  if (!estates.length) return <Card><Empty title="No estates yet">An administrator needs to add an estate and its blocks first.</Empty></Card>;

  const submit = async () => {
    setTouched(true);
    if (!valid || !blockId || !estateId) { toast("Fill in all required fields (*) first", true); return; }
    setBusy(true);
    const ids: number[] = [];
    let failed = 0;
    for (let i = 0; i < files.length; i++) {
      setProgress({ done: i + 1, total: files.length });
      const fd = new FormData();
      fd.append("file", files[i]); fd.append("estate_id", String(estateId)); fd.append("block_id", String(blockId));
      fd.append("observed_on", date); fd.append("palm_tag", palm.trim()); fd.append("notes", notes.trim());
      fd.append("source", source); fd.append("device_id", device.trim());
      try { ids.push((await api<{ id: number }>("/api/feature1/observations", { method: "POST", body: fd })).id); }
      catch (e: any) { failed++; toast(`${files[i].name}: ${e.message}`, true); }
    }
    setProgress(null);
    if (!ids.length) { setBusy(false); return; }
    const code = estate?.blocks.find((b) => b.id === blockId)?.code ?? "";
    if (files.length === 1) { toast("Uploaded – analysis started"); nav(`/pollination/observations/${ids[0]}`); return; }
    toast(`Uploaded ${ids.length} captures for block ${code} – analysis started${failed ? ` (${failed} failed)` : ""}`, failed > 0);
    nav(`/pollination/observations?block=${blockId}`);
  };

  return (
    <div className="grid" style={{ gap: 20 }}>
      <div className="steps">
        <div className={`step ${step >= 1 ? "on" : ""}`}><i>1</i>Location</div>
        <div className={`step ${step >= 2 ? "on" : ""}`}><i>2</i>Photos or videos</div>
        <div className={`step ${step >= 3 ? "on" : ""}`}><i>3</i>Analyse</div>
      </div>
      <div className="grid" style={{ gap: 18 }}>
        <Card title="Location">
          <div className="form-grid">
            <label className="field"><span>Estate *</span>
              <select className="select" value={estateId ?? ""} onChange={(e) => setEstateId(Number(e.target.value))}>
                {estates.map((e) => <option key={e.id} value={e.id}>{estateLabel(e)}</option>)}
              </select>{show("estate")}</label>
            <label className="field"><span>Block *</span>
              <select className="select" value={blockId} onChange={(e) => setBlockId(Number(e.target.value))} disabled={!estate?.blocks.length}>
                {estate?.blocks.length ? estate.blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>) : <option value="">No blocks</option>}
              </select>{show("block")}</label>
            <label className="field"><span>Palm ID / tag *</span><input className="input" value={palm} onChange={(e) => setPalm(e.target.value)} onBlur={() => setTouched(true)} maxLength={64} placeholder="e.g. R12-P07" required aria-invalid={!!errs.palm} data-testid="palm-tag" />{show("palm")}</label>
            <label className="field"><span>Date *</span><input className="input" type="date" value={date} max={today} onChange={(e) => setDate(e.target.value)} required aria-invalid={!!errs.date} data-testid="observed-on" />{show("date")}</label>
            <label className="field"><span>Captured with *</span>
              <select className="select" value={source} onChange={(e) => setSource(e.target.value as CaptureSource)} data-testid="capture-source">
                {Object.entries(SOURCE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>{show("source")}</label>
            {needDevice && <label className="field"><span>Device ID *</span><input className="input" value={device} onChange={(e) => setDevice(e.target.value)} onBlur={() => setTouched(true)} maxLength={64} placeholder={source === "meta_glasses" ? "e.g. glasses-07" : "e.g. cam-B12"} required aria-invalid={!!errs.device} data-testid="device-id" />{show("device")}</label>}
          </div>
        </Card>
        <Card title="Media">
          {!files.length ? (
            <div className={`dropzone${over ? " over" : ""}`} role="button" tabIndex={0} onClick={() => input.current?.click()}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files); }} data-testid="dropzone">
              <div className="ic"><UploadCloud size={24} /></div>
              <b>Drop photos here or click to browse</b>
              <span className="muted small">Select up to {MAX_FILES} sample palms for this block · JPG, PNG, MP4, MOV · max {MAX_MB} MB each</span>
            </div>
          ) : (
            <div className="grid" style={{ gap: 12 }}>
              {one && <div className="preview">{isVid(one) ? <video src={previews[0]} controls muted playsInline /> : <img src={previews[0]} alt="Selected capture" />}</div>}
              {!one && <div className="cap-chips" data-testid="file-chips">
                {files.map((f, i) => (
                  <div key={`${f.name}:${f.size}`} className="cap-chip">
                    {isVid(f) ? <div className="thumb vid"><FileVideo size={20} /></div> : <img className="thumb" src={previews[i]} alt="" />}
                    <div className="meta"><b title={f.name}>{f.name}</b><span>{mb(f)}</span></div>
                    <button type="button" className="btn ghost sm" aria-label={`Remove ${f.name}`} disabled={busy}
                      onClick={() => setFiles((cur) => cur.filter((_, j) => j !== i))}><X size={14} /></button>
                  </div>))}
              </div>}
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                {one ? (<>{isVid(one) ? <FileVideo size={18} className="muted" /> : <ImagePlus size={18} className="muted" />}
                  <div style={{ minWidth: 0, flex: 1 }}><b style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{one.name}</b>
                    <span className="muted small">{mb(one)}</span></div></>)
                  : <b style={{ flex: 1 }} data-testid="file-count">{files.length} files selected</b>}
                {files.length < MAX_FILES && <button className="btn sm" disabled={busy} onClick={() => input.current?.click()}><Plus size={15} />Add more</button>}
                <button className="btn ghost sm" disabled={busy} onClick={() => setFiles([])}><Trash2 size={15} />{one ? "Remove" : "Clear all"}</button>
              </div>
            </div>
          )}
          {show("files")}
          <input ref={input} type="file" accept=".jpg,.jpeg,.png,.mp4,.mov" multiple hidden onChange={(e) => pick(e.target.files)} data-testid="file-input" />
          <label className="field" style={{ marginTop: 16 }}><span>Notes</span>
            <textarea className="textarea" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} placeholder="Optional" /></label>
        </Card>
        <div className="actions">{!valid && <span className="muted small" data-testid="required-hint">Fill in all fields marked * and add media to enable upload</span>}
          <button className="btn primary lg" disabled={!valid || busy} onClick={submit} data-testid="upload-submit">
          {busy ? <Loader2 size={17} className="spin" /> : <UploadCloud size={17} />}
          {busy ? (progress && progress.total > 1 ? `Uploading ${progress.done} / ${progress.total}…` : "Uploading…") : files.length > 1 ? `Upload & analyse ${files.length} files` : "Upload & analyse"}</button></div>
      </div>
    </div>
  );
}
