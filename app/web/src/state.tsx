import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { CheckCircle2, AlertTriangle } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { api, clearBlobs, session, type Estate, type User } from "./api";

// ---------- auth ----------
interface AuthCtx {
  user: User | null; ready: boolean; login(u: string, p: string, portalRole?: User["role"]): Promise<void>; logout(): void; can(...r: User["role"][]): boolean;
  setupFirstAdmin(username: string, fullName: string, password: string): Promise<void>;
}
const Auth = createContext<AuthCtx>(null!);
export const useAuth = () => useContext(Auth);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    session.onExpired(() => { setUser(null); clearBlobs(); });
    const s = session.load();
    if (!s) { setReady(true); return; }
    api<User>("/api/auth/me").then(setUser).catch(() => session.clear()).finally(() => setReady(true));
  }, []);
  const login = useCallback(async (username: string, password: string, portalRole?: User["role"]) => {
    const r = await api<{ token: string; user: User }>("/api/auth/login",
      { method: "POST", json: { username, password, ...(portalRole ? { portal_role: portalRole } : {}) } });
    session.save(r.token, r.user); setUser(r.user);
  }, []);
  const logout = useCallback(() => { api("/api/auth/logout", { method: "POST" }).catch(() => {}); session.clear(); clearBlobs(); setUser(null); }, []);
  const can = useCallback((...roles: User["role"][]) => !!user && roles.includes(user.role), [user]);
  const setupFirstAdmin = useCallback(async (username: string, full_name: string, password: string) => {
    const r = await api<{ token: string; user: User }>("/api/setup", { method: "POST", json: { username, full_name, password } });
    session.save(r.token, r.user); setUser(r.user);
  }, []);
  return <Auth.Provider value={{ user, ready, login, logout, can, setupFirstAdmin }}>{children}</Auth.Provider>;
}

// ---------- estate context (shared by every module) ----------
interface EstateCtx { estates: Estate[]; estate: Estate | null; estateId: number | null; setEstateId(id: number | null): void; reload(): Promise<void> }
const EstateC = createContext<EstateCtx>(null!);
export const useEstate = () => useContext(EstateC);
const EKEY = "agx_estate";

export function EstateProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [estates, setEstates] = useState<Estate[]>([]);
  const [estateId, setId] = useState<number | null>(() => { try { const v = localStorage.getItem(EKEY); return v ? Number(v) : null; } catch { return null; } });
  const reload = useCallback(async () => { if (user) setEstates(await api<Estate[]>("/api/estates")); }, [user]);
  useEffect(() => { reload().catch(() => {}); }, [reload]);
  useEffect(() => { if (estates.length && (estateId === null || !estates.some((e) => e.id === estateId))) setId(estates[0].id); }, [estates, estateId]);
  const setEstateId = (id: number | null) => { setId(id); try { id === null ? localStorage.removeItem(EKEY) : localStorage.setItem(EKEY, String(id)); } catch { /* ignore */ } };
  const estate = useMemo(() => estates.find((e) => e.id === estateId) ?? null, [estates, estateId]);
  return <EstateC.Provider value={{ estates, estate, estateId, setEstateId, reload }}>{children}</EstateC.Provider>;
}

/** Cross-module deep link: `?block_id=<id>`. Switches to the estate that owns the block and returns the id once
 *  that estate is selected (null when absent or unknown, so a stale link never targets the wrong estate). */
export function useDeepLinkBlock(): number | null {
  const [sp] = useSearchParams();
  const { estates, estateId, setEstateId } = useEstate();
  const raw = Number(sp.get("block_id")) || null;
  const owner = raw ? estates.find((e) => e.blocks?.some((b) => b.id === raw)) : undefined;
  useEffect(() => { if (owner && owner.id !== estateId) setEstateId(owner.id); }, [owner?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  return owner && owner.id === estateId ? raw : null;
}

// ---------- toasts ----------
type Toast = { id: number; msg: string; err: boolean };
const ToastC = createContext<(msg: string, err?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastC);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((msg: string, err = false) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, msg, err }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), err ? 6000 : 3200);
  }, []);
  return (
    <ToastC.Provider value={push}>
      {children}
      <div className="toast-wrap" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast${t.err ? " err" : ""}`}>{t.err ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}{t.msg}</div>
        ))}
      </div>
    </ToastC.Provider>
  );
}

// ---------- data hook ----------
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true; setLoading(true); setError(null);
    fn().then((d) => alive && setData(d)).catch((e) => alive && setError(e.message)).finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1), setData };
}
