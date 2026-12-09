// Typed API client. Token lives in sessionStorage (per-tab); every call sends it as a Bearer header.
export type Role = "admin" | "manager" | "agronomist" | "worker";
export type Team = "pollination" | "nutrition" | "field_health" | "general";
export interface User { id: number; username: string; full_name: string; role: Role; role_label?: string; active?: boolean; team?: Team | null; team_label?: string | null }
/** Specialist worker teams (worker role only). Module 3 bundles one solution per team; Module 4 lists that team's workers. */
export const TEAMS: Team[] = ["pollination", "nutrition", "field_health", "general"];
export const TEAM_LABEL: Record<Team, string> = { pollination: "Pollination team", nutrition: "Nutrition & soil team",
  field_health: "Water & crop health team", general: "General / all teams" };
export const TEAM_SHORT: Record<Team, string> = { pollination: "Pollination", nutrition: "Nutrition", field_health: "Crop Health", general: "General" };
export const TEAM_SCOPE: Record<Team, string> = {
  pollination: "Camera / Meta-glasses captures, male / female checks, pollen spray",
  nutrition: "N, P, K, Mg, B fertiliser plans, soil pH / lime / amendments",
  field_health: "Moisture & drainage, humidity / rot checks, pest, disease & yield-gap inspection",
  general: "Multi-skill: listed when no specific team is needed",
};
export const SOLUTION_TEAM: Record<string, Team> = { assisted_pollination: "pollination", capture_inspection: "pollination",
  fertiliser: "nutrition", moisture_conservation: "field_health", pest_control: "field_health", general_inspection: "field_health",
  crop_health: "field_health" };
/** Four roles. The server normalises the legacy stored value "field" to "worker". */
export const ROLES: Role[] = ["admin", "manager", "agronomist", "worker"];
export const ROLE_LABEL: Record<string, string> = { admin: "Admin", manager: "Manager", agronomist: "Agronomist", worker: "Worker", field: "Worker" };
export const ROLE_SCOPE: Record<Role, string> = {
  admin: "Users, estates & blocks, uploads and every module",
  manager: "Reviews M1–M3 solutions, assigns inspections to workers, verifies results",
  agronomist: "Plant & flower expert: AI flower review, leaf / DRIS nutrition, thresholds, verification",
  worker: "My assigned inspections, camera / Meta-glasses capture, field census, field record",
};
export const roleLabel = (r?: string | null) => (r ? ROLE_LABEL[r] ?? r : "");
export type CaptureSource = "upload" | "camera" | "meta_glasses";
export const SOURCE_LABEL: Record<string, string> = { upload: "Upload", camera: "Field camera", meta_glasses: "Meta glasses" };
export type SexClass = "female" | "male" | "male_dead" | "other";
export interface Block { id: number; code: string; planting_year: number | null; area_ha: number | null }
export interface Estate { id: number; name: string; region: string; country: string; latitude: number | null; longitude: number | null; data_class: string; blocks: Block[] }
export interface Detection {
  id: number; frame_index: number; box: [number, number, number, number]; score: number; track_hits: number | null;
  review_count: number; reviews: { reviewer: string; label: string; stage: string | null; image_clear: boolean; notes: string }[];
  my_review: { label: string; stage: string | null; image_clear: boolean; notes: string } | null;
  predicted_sex?: SexClass | null; predicted_sex_prob?: number | null; whole_frame?: boolean;
}
export interface Observation {
  id: number; status: "queued" | "processing" | "done" | "failed"; error: string | null; observed_on: string;
  estate: string; estate_id: number; block: string; block_id: number; palm: string | null; media_kind: "image" | "video";
  media_name: string; flower_count: number | null; data_class: string; uploaded_by: string; created_at: string;
  model: string | null; model_status: string | null; processing_seconds: number | null; notes: string;
  detections_total: number; detections_reviewed: number;
  source?: CaptureSource; device_id?: string; female_count?: number | null; male_count?: number | null; male_dead_count?: number | null;
  sex_ratio_female_pct?: number | null; sex_model?: string | null;
  media?: { width: number; height: number; duration_s: number | null; frames: number | null; sha256: string };
  detections?: Detection[];
  observation_reviews?: { reviewer_id: number; missed_inflorescences: number; verified_count: number | null; comment: string }[];
}
export interface Dashboard {
  kpis: { observations: number; flowering_structures: number; palms_observed: number; blocks_covered: number; pending_reviews: number; reviewed_detections: number; in_progress: number; failed: number };
  by_block: { block_id: number; block: string; estate: string; observations: number; flowering_structures: number; mean_per_observation: number }[];
  weekly: { week_start: string; observations: number; flowering_structures: number }[];
  census: { male_tags: number; female_tags: number; sex_ratio_female_pct?: number | null; visits: number; weevil_counts: number; mean_weevils_per_spikelet: number | null; bunch_analyses: number; mean_fruit_set_pct: number | null };
  data_classes: string[];
  recent: Observation[];
}
export interface Weather {
  available: boolean; reason: string | null; start?: string; end?: string; days_with_data?: number; rain_total_mm?: number | null;
  rainy_days_ge_1mm?: number; temp_mean_c?: number | null; rh_mean_pct?: number | null; note?: string;
  daily?: { day: string; rain_mm: number | null; temp_mean_c: number | null; temp_max_c: number | null; rh_mean_pct: number | null; source: string }[];
}
export interface Tag {
  id: number; tag_code: string; sex: "male" | "female" | "unknown"; status: string; first_seen: string; palm: string; palm_id: number;
  block_id: number; visits: number; last_stage: string | null; fruit_set_pct: number | null; notes: string; estate_id?: number;
  visit_list?: { id: number; visit_date: string; stage: string; spikelets_sampled: number | null; weevils_counted: number | null; weevils_per_spikelet: number | null; observation_id: number | null; recorded_by: string; notes: string }[];
  bunch?: { harvest_date: string; bunch_weight_kg: number | null; fertile_fruits: number; parthenocarpic_fruits: number; aborted_fruits: number; fruit_set_pct: number | null; analysed_by: string; method_notes: string } | null;
}
export interface ModelInfo { name: string; status: string; checkpoint_sha256: string; settings: Record<string, unknown>; metrics: Record<string, any>; limitations: string[]; wording: string }

const KEY = "agx_session";
let token: string | null = null;
let onExpired: () => void = () => {};

export const session = {
  load(): { token: string; user: User } | null {
    try { const s = JSON.parse(sessionStorage.getItem(KEY) || "null"); if (s?.token) token = s.token; return s; } catch { return null; }
  },
  save(t: string, u: User) { token = t; try { sessionStorage.setItem(KEY, JSON.stringify({ token: t, user: u })); } catch { /* private mode */ } },
  clear() { token = null; try { sessionStorage.removeItem(KEY); } catch { /* ignore */ } },
  onExpired(fn: () => void) { onExpired = fn; },
};

export class ApiError extends Error { constructor(msg: string, public status: number) { super(msg); } }

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown; raw?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string> | undefined) };
  if (token) headers.Authorization = `Bearer ${token}`;
  let body = opts.body;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
  const { raw, json: _json, ...init } = opts;
  let res: Response;
  try { res = await fetch(path, { ...init, headers, body }); } catch { throw new ApiError("Cannot reach the server", 0); }
  if (res.status === 401 && token && !path.endsWith("/auth/login")) { session.clear(); onExpired(); throw new ApiError("Your session expired - please sign in again", 401); }
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: any) => d.msg).join("; ") : msg; } catch { /* not json */ }
    throw new ApiError(msg, res.status);
  }
  if (raw) return res as unknown as T;  // binary / download callers read the body themselves
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : (res as unknown)) as Promise<T>;
}

const blobCache = new Map<string, string>();
export async function blobUrl(path: string): Promise<string> {
  const hit = blobCache.get(path);
  if (hit) return hit;
  const res = await api<Response>(path, { raw: true });
  const url = URL.createObjectURL(await res.blob());
  blobCache.set(path, url);
  return url;
}
export function clearBlobs() { blobCache.forEach((u) => URL.revokeObjectURL(u)); blobCache.clear(); }

export async function download(path: string, filename: string) {
  const res = await api<Response>(path, { raw: true });
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}
