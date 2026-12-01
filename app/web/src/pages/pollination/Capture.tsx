import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Camera, FileVideo, ImagePlus, Lightbulb, Loader2, Trash2, UploadCloud } from "lucide-react";
import { api } from "../../api";
import { useEstate, useToast } from "../../state";
import { Card, Empty, PageHead } from "../../ui";

const MAX_MB = 200;

export default function Capture() {
  const { estates, estate, estateId, setEstateId } = useEstate();
  const toast = useToast(); const nav = useNavigate();
  const [blockId, setBlockId] = useState<number | "">("");
  const [palm, setPalm] = useState(""); const [notes, setNotes] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [file, setFile] = useState<File | null>(null);
  const [over, setOver] = useState(false); const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  const [params] = useSearchParams();
  useEffect(() => {
    const wanted = Number(params.get("block"));
    setBlockId(estate?.blocks.find((b) => b.id === wanted)?.id ?? estate?.blocks[0]?.id ?? "");
  }, [estate, params]);

  const pick = (f: File | undefined) => {
    if (!f) return;
    if (!/\.(jpe?g|png|mp4|mov)$/i.test(f.name)) return toast("Use a JPG or PNG photo, or an MP4 / MOV video", true);
    if (f.size > MAX_MB * 1048576) return toast(`File is larger than ${MAX_MB} MB`, true);
    setFile(f);
  };
  const isVideo = file && /\.(mp4|mov)$/i.test(file.name);
  const step = !blockId ? 1 : !file ? 2 : 3;

  if (!estates.length) return <Card><Empty title="No estates yet">An administrator needs to add an estate and its blocks first.</Empty></Card>;

  const submit = async () => {
    if (!file || !blockId || !estateId) return;
    const fd = new FormData();
    fd.append("file", file); fd.append("estate_id", String(estateId)); fd.append("block_id", String(blockId));
    fd.append("observed_on", date); fd.append("palm_tag", palm.trim()); fd.append("notes", notes.trim());
    setBusy(true);
    try { const r = await api<{ id: number }>("/api/feature1/observations", { method: "POST", body: fd }); toast("Uploaded – analysis started"); nav(`/pollination/observations/${r.id}`); }
    catch (e: any) { toast(e.message, true); setBusy(false); }
  };

  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead eyebrow={<><Camera size={14} />Pollination Intelligence</>} title="New capture"
        sub="Upload one photo of an inflorescence area, or one short video walking around a single palm." />
      <div className="steps">
        <div className={`step ${step >= 1 ? "on" : ""}`}><i>1</i>Location</div>
        <div className={`step ${step >= 2 ? "on" : ""}`}><i>2</i>Photo or video</div>
        <div className={`step ${step >= 3 ? "on" : ""}`}><i>3</i>Analyse</div>
      </div>
      <div className="grid g-side">
        <div className="grid" style={{ gap: 18 }}>
          <Card title="Where was this captured?">
            <div className="form-grid">
              <label className="field"><span>Estate</span>
                <select className="select" value={estateId ?? ""} onChange={(e) => setEstateId(Number(e.target.value))}>
                  {estates.map((e) => <option key={e.id} value={e.id}>{e.name}{e.data_class !== "real" ? ` (${e.data_class})` : ""}</option>)}
                </select></label>
              <label className="field"><span>Block</span>
                <select className="select" value={blockId} onChange={(e) => setBlockId(Number(e.target.value))} disabled={!estate?.blocks.length}>
                  {estate?.blocks.length ? estate.blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>) : <option value="">No blocks</option>}
                </select></label>
              <label className="field"><span>Palm tag</span><input className="input" value={palm} onChange={(e) => setPalm(e.target.value)} maxLength={64} placeholder="e.g. R12-P07" /><small>Optional – links captures of the same palm.</small></label>
              <label className="field"><span>Date</span><input className="input" type="date" value={date} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setDate(e.target.value)} /></label>
            </div>
          </Card>
          <Card title="Photo or video">
            {!file ? (
              <div className={`dropzone${over ? " over" : ""}`} role="button" tabIndex={0} onClick={() => input.current?.click()}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
                onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}>
                <div className="ic"><UploadCloud size={24} /></div>
                <b>Drop a file here or click to browse</b>
                <span className="muted small">JPG, PNG, MP4 or MOV · up to {MAX_MB} MB · videos up to 3 minutes</span>
              </div>
            ) : (
              <div className="grid" style={{ gap: 12 }}>
                <div className="preview">{isVideo ? <video src={preview!} controls muted playsInline /> : <img src={preview!} alt="Selected capture" />}</div>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  {isVideo ? <FileVideo size={18} className="muted" /> : <ImagePlus size={18} className="muted" />}
                  <div style={{ minWidth: 0, flex: 1 }}><b style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</b>
                    <span className="muted small">{(file.size / 1048576).toFixed(1)} MB</span></div>
                  <button className="btn ghost sm" onClick={() => setFile(null)}><Trash2 size={15} />Remove</button>
                </div>
              </div>
            )}
            <input ref={input} type="file" accept=".jpg,.jpeg,.png,.mp4,.mov" hidden onChange={(e) => pick(e.target.files?.[0])} />
            <label className="field" style={{ marginTop: 16 }}><span>Notes</span>
              <textarea className="textarea" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} placeholder="Weather, palm condition, anything unusual (optional)" /></label>
          </Card>
          <div className="actions"><button className="btn primary lg" disabled={!file || !blockId || busy} onClick={submit}>
            {busy ? <Loader2 size={17} className="spin" /> : <UploadCloud size={17} />}{busy ? "Uploading…" : "Upload and analyse"}</button></div>
        </div>
        <div className="grid" style={{ gap: 18, alignContent: "start" }}>
          <Card title="Tips for good results" icon={<Lightbulb size={16} />}>
            <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 8 }} className="small">
              <li>Hold the phone 1–2 m from the inflorescences, in daylight.</li>
              <li>For videos, walk slowly once around one palm (20–60 s).</li>
              <li>Keep the inflorescence in focus; avoid strong backlight.</li>
              <li>Add the palm tag so repeat visits link together.</li>
            </ul>
          </Card>
          <div className="notice amber"><Lightbulb size={16} /><span>The AI counts <b>visible inflorescences</b>. It does not tell male/female or whether pollination succeeded – those come from the field census and expert review.</span></div>
        </div>
      </div>
    </div>
  );
}
