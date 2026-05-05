import { useState, useEffect, createContext, useContext, useCallback } from "react";
import {
  analyzeSentiment, sentimentLabels, isSpam, qualityScore,
  highlightKeywords, type Sentiment,
} from "./utils/analysis";

// ─── Auth Context ─────────────────────────────────
interface User { id: number; email: string; username: string; role: string; credits: number; plan: string; }
interface AuthCtx { user: User | null; token: string; login: (e: string, p: string) => Promise<boolean>; loginDirect: (e: string, p: string) => void; register: (e: string, p: string, n: string) => Promise<boolean>; logout: () => void; api: (path: string, opts?: RequestInit) => Promise<any>; }
const AuthContext = createContext<AuthCtx>(null!);
export const useAuth = () => useContext(AuthContext);

function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState(localStorage.getItem("token") || "");

  const api = useCallback(async (path: string, opts: RequestInit = {}) => {
    const headers: Record<string, string> = { "Content-Type": "application/json", ...(opts.headers as any || {}) };
    if (token) headers["Authorization"] = `Bearer ${token}`;
    try {
      const res = await fetch(`/api${path}`, { ...opts, headers });
      if (res.status === 401) { logout(); throw new Error("登录过期"); }
      return res.json();
    } catch {
      // 离线演示模式：返回空数据
      return { ok: true, comments: [], cookies: {}, stats: {}, models: [], items: [], total: 0, user: user, token: token };
    }
  }, [token, user]);

  const login = async (email: string, password: string) => {
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 8000);
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
        signal: controller.signal,
      });
      clearTimeout(timeout);
      const d = await res.json();
      if (d.ok) { setToken(d.token); setUser(d.user); localStorage.setItem("token", d.token); }
      return d.ok;
    } catch {
      return false;
    }
  };
  const loginDirect = (email: string, _pw: string) => {
    const u: User = {
      id: 1, email, username: email.split("@")[0],
      role: email === "admin@saas.com" ? "admin" : "user",
      credits: 999999, plan: "demo",
    };
    setUser(u);
    setToken("demo-token");
    localStorage.setItem("token", "demo-token");
  };
  const register = async (email: string, password: string, username: string) => {
    const d = await api("/register", { method: "POST", body: JSON.stringify({ email, password, username }) });
    return d.ok;
  };
  const logout = () => { setToken(""); setUser(null); localStorage.removeItem("token"); };

  useEffect(() => {
    if (token) api("/me").then(d => { if (d.ok) setUser(d.user); else logout(); }).catch(logout);
  }, []);

  return <AuthContext.Provider value={{ user, token, login, loginDirect, register, logout, api }}>{children}</AuthContext.Provider>;
}

// ─── Router ───────────────────────────────────────
type Page = "login" | "register" | "dashboard" | "results" | "admin" | "settings";
function useRouter() {
  const [page, setPage] = useState<Page>("login");
  const [params, setParams] = useState<any>({});
  const nav = (p: Page, pr: any = {}) => { setPage(p); setParams(pr); };
  return { page, params, nav };
}

// ─── Main ─────────────────────────────────────────
export default function App() {
  return (
    <AuthProvider>
      <AppInner />
    </AuthProvider>
  );
}

function AppInner() {
  const { user } = useAuth();
  const { page, nav } = useRouter();

  useEffect(() => { if (user && page === "login") nav("dashboard"); }, [user]);

  if (!user) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 flex items-center justify-center p-4">
        <div className="w-full max-w-md">
          {page === "register" ? <RegisterPage onLogin={() => nav("login")} /> : <LoginPage onRegister={() => nav("register")} />}
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-rose-50 via-white to-amber-50">
      <NavBar nav={nav} page={page} />
      <main className="mx-auto max-w-5xl px-4 py-6">
        {page === "dashboard" && <DashboardPage nav={nav} />}
        {page === "results" && <ResultsPage />}
        {page === "admin" && user.role === "admin" && <AdminPage />}
        {page === "settings" && <SettingsPage />}
      </main>
    </div>
  );
}

// ─── Nav ──────────────────────────────────────────
function NavBar({ nav, page }: { nav: (p: Page) => void; page: string }) {
  const { user, logout } = useAuth();
  return (
    <header className="border-b border-gray-200 bg-white/90 backdrop-blur sticky top-0 z-50">
      <div className="mx-auto max-w-5xl px-4 py-2.5 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-rose-500 to-red-600 flex items-center justify-center text-white text-sm">📕</div>
          <button onClick={() => nav("dashboard")} className="font-bold text-gray-800 text-sm hover:text-rose-600">评论采集SaaS</button>
        </div>
        <div className="flex items-center gap-1.5">
          <NavBtn active={page === "dashboard"} onClick={() => nav("dashboard")}>🔍 采集</NavBtn>
          <NavBtn active={page === "results"} onClick={() => nav("results")}>📊 结果</NavBtn>
          <NavBtn active={page === "settings"} onClick={() => nav("settings")}>⚙️ 设置</NavBtn>
          {user?.role === "admin" && <NavBtn active={page === "admin"} onClick={() => nav("admin")}>🛡️ 管理</NavBtn>}
          <span className="text-xs text-gray-400 ml-2 mr-1">💰 {user?.credits || 0}</span>
          <button onClick={logout} className="text-xs text-gray-400 hover:text-red-500 ml-1">退出</button>
        </div>
      </div>
    </header>
  );
}
function NavBtn({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return <button onClick={onClick} className={`px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors ${active ? "bg-rose-100 text-rose-700" : "text-gray-500 hover:text-gray-700"}`}>{children}</button>;
}

// ─── Login ────────────────────────────────────────
function LoginPage({ onRegister }: { onRegister: () => void }) {
  const { login, loginDirect } = useAuth();
  const [email, setEmail] = useState(""); const [pw, setPw] = useState("");
  const [msg, setMsg] = useState(""); const [loading, setLoading] = useState(false);

  const handle = async () => {
    setLoading(true); setMsg("");
    const ok = await login(email, pw);
    if (!ok) setMsg("❌ 无法连接后端服务，请先启动 python server.py，或使用下方「离线演示」模式"); setLoading(false);
  };
  const handleDemo = () => { loginDirect("admin@saas.com", ""); };

  return (
    <div className="bg-white/5 backdrop-blur border border-white/10 rounded-2xl p-8">
      <div className="text-center mb-6">
        <div className="text-4xl mb-3">📕</div>
        <h1 className="text-2xl font-bold text-white">多平台评论采集 SaaS</h1>
        <p className="text-gray-400 text-sm mt-1">登录你的账号开始使用</p>
      </div>
      <div className="space-y-4">
        <input value={email} onChange={e => setEmail(e.target.value)} placeholder="邮箱" onKeyDown={e => e.key === "Enter" && handle()}
          className="w-full px-4 py-3 bg-white/10 border border-white/20 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm" />
        <input value={pw} onChange={e => setPw(e.target.value)} type="password" placeholder="密码" onKeyDown={e => e.key === "Enter" && handle()}
          className="w-full px-4 py-3 bg-white/10 border border-white/20 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm" />
        {msg && <div className="text-red-400 text-xs">{msg}</div>}
        <button onClick={handle} disabled={loading}
          className="w-full py-3 bg-gradient-to-r from-rose-500 to-red-600 text-white rounded-xl font-bold text-sm hover:from-rose-600 hover:to-red-700 disabled:opacity-50 transition-all">
          {loading ? "登录中..." : "登录"}
        </button>
        <div className="flex items-center gap-2 text-xs text-gray-500">
          <span className="flex-1 h-px bg-white/10" /><span>或</span><span className="flex-1 h-px bg-white/10" />
        </div>
        <button onClick={onRegister} className="w-full py-3 bg-white/10 text-white rounded-xl text-sm font-medium hover:bg-white/20 transition-all">注册新账号</button>

        <div className="flex items-center gap-2 text-xs text-gray-500"><span className="flex-1 h-px bg-white/10" /><span>或</span><span className="flex-1 h-px bg-white/10" /></div>
        <button onClick={handleDemo} className="w-full py-3 bg-amber-500/20 border border-amber-400/30 text-amber-300 rounded-xl text-sm font-medium hover:bg-amber-500/30 transition-all">⚡ 离线演示模式（无需后端）</button>
        <p className="text-center text-gray-500 text-xs">管理员: admin@saas.com / admin123</p>
      </div>
    </div>
  );
}

function RegisterPage({ onLogin }: { onLogin: () => void }) {
  const { register } = useAuth();
  const [email, setEmail] = useState(""); const [name, setName] = useState(""); const [pw, setPw] = useState("");
  const [msg, setMsg] = useState("");

  const handle = async () => {
    if (pw.length < 6) { setMsg("密码至少6位"); return; }
    const ok = await register(email, pw, name);
    if (ok) { setMsg("注册成功！请登录"); setTimeout(onLogin, 1000); }
    else setMsg("注册失败，邮箱可能已被使用");
  };

  return (
    <div className="bg-white/5 backdrop-blur border border-white/10 rounded-2xl p-8">
      <div className="text-center mb-6">
        <h1 className="text-2xl font-bold text-white">注册账号</h1>
        <p className="text-gray-400 text-sm mt-1">新用户赠送 100 积分</p>
      </div>
      <div className="space-y-3">
        <input value={name} onChange={e => setName(e.target.value)} placeholder="用户名" className="w-full px-4 py-3 bg-white/10 border border-white/20 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm" />
        <input value={email} onChange={e => setEmail(e.target.value)} placeholder="邮箱" className="w-full px-4 py-3 bg-white/10 border border-white/20 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm" />
        <input value={pw} onChange={e => setPw(e.target.value)} type="password" placeholder="密码（至少6位）" className="w-full px-4 py-3 bg-white/10 border border-white/20 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm" />
        {msg && <div className={`text-xs ${msg.includes("成功") ? "text-green-400" : "text-red-400"}`}>{msg}</div>}
        <button onClick={handle} className="w-full py-3 bg-gradient-to-r from-rose-500 to-red-600 text-white rounded-xl font-bold text-sm">注册</button>
        <button onClick={onLogin} className="w-full py-3 text-gray-400 text-sm hover:text-white transition-colors">← 返回登录</button>
      </div>
    </div>
  );
}

// ─── Dashboard ────────────────────────────────────
function DashboardPage({ nav }: { nav: (p: Page, pr?: any) => void }) {
  const { api } = useAuth();
  const [keyword, setKeyword] = useState("");
  const [noteType, setNoteType] = useState("all");
  const [sortBy, setSortBy] = useState("general");
  const [maxNotes, setMaxNotes] = useState(5);
  const [maxPages, setMaxPages] = useState(10);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState("");
  const [total, setTotal] = useState(0);
  const [msg, setMsg] = useState("");

  const [mode, setMode] = useState<"direct" | "agent">("direct");
  const [agentToken, setAgentToken] = useState("");

  const pollRef = useRef<any>(null);
  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current); }, []);

  const startTimeRef = useRef(0);
  const cancelPoll = () => { if (pollRef.current) clearInterval(pollRef.current); setRunning(false); };

  const handleStart = async () => {
    if (!keyword.trim()) return; setRunning(true); setMsg(""); setProgress("");
    if (mode === "agent") {
      const d = await api("/agent/submit", { method: "POST", body: JSON.stringify({ keyword: keyword.trim(), note_type: noteType, sort_by: sortBy, max_notes: maxNotes, max_comment_pages: maxPages }) });
      if (!d.ok) { setMsg(d.message); setRunning(false); return; }
      setMsg("📤 任务已提交。" + (d.message || "请在终端运行 Agent 来领取任务"));
      startTimeRef.current = Date.now();
    } else {
      const d = await api("/search", { method: "POST", body: JSON.stringify({ keyword: keyword.trim(), note_type: noteType, sort_by: sortBy, max_notes: maxNotes, max_comment_pages: maxPages }) });
      if (!d.ok) { setMsg(d.message); setRunning(false); return; }
      setMsg(d.message);
      startTimeRef.current = Date.now();
    }
    pollRef.current = setInterval(async () => {
      const s = await api("/status");
      setProgress(s.progress); setTotal(s.total_collected);
      const elapsed = (Date.now() - startTimeRef.current) / 1000;
      // Agent 模式下 120 秒无进度就停止轮询
      if (mode === "agent" && !s.running && !s.done && elapsed > 10) {
        clearInterval(pollRef.current); setRunning(false);
        setMsg("⏰ 等待超时。请确认已在终端运行 python collector_agent.py，或切换到「服务器模式」。");
        return;
      }
      if (!s.running || s.done) { clearInterval(pollRef.current); setRunning(false); if (s.done && s.total_collected > 0) nav("results"); }
    }, 800);
  };

  const handleGetToken = async () => {
    const d = await api("/agent/token");
    if (d.ok) setAgentToken(d.usage);
  };

  return (
    <div className="max-w-xl mx-auto space-y-5">
      <div className="grid grid-cols-3 gap-2 text-center">
        <div className="bg-white rounded-xl border border-gray-200 p-3"><div className="text-xl font-bold text-rose-600">📕</div><div className="text-xs text-gray-400">小红书</div></div>
        <div className="bg-white rounded-xl border border-gray-200 p-3 opacity-40"><div className="text-xl font-bold">🎵</div><div className="text-xs text-gray-400">抖音(即将)</div></div>
        <div className="bg-white rounded-xl border border-gray-200 p-3 opacity-40"><div className="text-xl font-bold">📺</div><div className="text-xs text-gray-400">B站(即将)</div></div>
      </div>

       {/* 模式选择 */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4">
        <h2 className="font-bold text-gray-800 mb-1 text-sm">⚡ 采集模式</h2>
        <div className="grid grid-cols-2 gap-2 mt-2">
          <button onClick={() => setMode("direct")} className={`p-3 rounded-xl border-2 text-left transition-all ${mode === "direct" ? "border-rose-500 bg-rose-50" : "border-gray-200"}`}>
            <div className="font-bold text-sm">🖥️ 服务器模式</div>
            <div className="text-[10px] text-gray-400">流量走服务器 IP</div>
          </button>
          <button onClick={() => setMode("agent")} className={`p-3 rounded-xl border-2 text-left transition-all ${mode === "agent" ? "border-indigo-500 bg-indigo-50" : "border-gray-200"}`}>
            <div className="font-bold text-sm">🏠 个人代理模式</div>
            <div className="text-[10px] text-gray-400">流量走你的IP · IP完全隔离</div>
          </button>
        </div>
      </div>

      {mode === "agent" && (
        <div className="bg-gradient-to-r from-indigo-50 to-purple-50 border border-indigo-200 rounded-xl p-5 text-xs">
          <div className="flex items-start gap-3 mb-3">
            <span className="text-3xl">🏠</span>
            <div>
              <b className="text-indigo-800 text-sm">个人代理模式</b>
              <p className="text-gray-500 mt-0.5">采集流量走你自己的 IP，Cookie 不经过服务器。平台只负责界面和存储。</p>
            </div>
          </div>

          {/* 一键下载 Agent 包 */}
          <div className="bg-white rounded-lg p-3 mb-3 border border-indigo-200">
            <p className="font-bold text-gray-700 mb-2">📥 方式一：下载一键启动包（推荐·无需安装任何东西）</p>
            <p className="text-gray-500 mb-2 text-[11px]">朋友拿到这 2 个文件 → 放同一个文件夹 → 双击 <code className="bg-gray-100 px-1 rounded font-bold text-[11px]">start_agent.bat</code> → 全自动运行</p>
            <div className="flex gap-2 flex-wrap">
              <a
                href="/download/agent"
                target="_blank"
                className="px-4 py-2 bg-indigo-500 text-white rounded-lg text-xs font-bold hover:bg-indigo-600 transition-colors inline-block"
              >
                📥 ① 下载 start_agent.bat
              </a>
              <a
                href={`/download/token-file?token=${localStorage.getItem("token") || ""}`}
                target="_blank"
                className="px-4 py-2 bg-purple-500 text-white rounded-lg text-xs font-bold hover:bg-purple-600 transition-colors inline-block"
              >
                📥 ② 下载 agent_token.txt
              </a>
            </div>
            <p className="text-gray-400 text-[11px] mt-1">两个文件放一起 → 双击 bat 文件 → 完成</p>
          </div>

          {/* 手动方式 */}
          <details className="bg-white rounded-lg p-3 border border-indigo-100">
            <summary className="cursor-pointer font-bold text-indigo-700 text-xs">📋 方式二：手动启动（高级用户）</summary>
            <div className="mt-2 space-y-1 text-gray-600">
              <p>1. 安装依赖：<code className="bg-gray-900 text-green-400 px-1.5 py-0.5 rounded text-[11px]">pip install requests xhshow</code></p>
              <p>2. <button onClick={handleGetToken} className="text-indigo-500 underline">点此复制启动命令</button></p>
              {agentToken && <p className="bg-gray-900 text-green-400 p-1.5 rounded font-mono text-[10px] break-all mt-1">{agentToken}</p>}
              <p>3. 终端粘贴运行，保持窗口打开</p>
            </div>
          </details>

          <p className="text-indigo-600 mt-2">📌 你在网页提交任务 → Agent 自动领取执行 → 平台展示结果</p>
        </div>
      )}

      <div className="bg-white rounded-2xl border border-gray-200 p-5 shadow-sm">
        <h2 className="font-bold text-gray-800 mb-1">🔍 搜索并采集评论</h2>
        <div className="space-y-3">
          <input value={keyword} onChange={e => setKeyword(e.target.value)} onKeyDown={e => e.key === "Enter" && handleStart()} disabled={running}
            placeholder="输入关键词，例如：护肤品推荐..."
            className="w-full px-4 py-3 border border-gray-200 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-rose-300 disabled:bg-gray-50" />
          <div className="grid grid-cols-2 gap-2">
            <select value={noteType} onChange={e => setNoteType(e.target.value)} disabled={running} className="px-3 py-2 border border-gray-200 rounded-lg text-sm bg-white"><option value="all">全部笔记</option><option value="video">视频</option><option value="normal">图文</option></select>
            <select value={sortBy} onChange={e => setSortBy(e.target.value)} disabled={running} className="px-3 py-2 border border-gray-200 rounded-lg text-sm bg-white"><option value="general">综合排序</option><option value="popularity_descending">最热</option><option value="time_descending">最新</option></select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select value={maxNotes} onChange={e => setMaxNotes(Number(e.target.value))} disabled={running} className="px-3 py-2 border border-gray-200 rounded-lg text-sm bg-white">
              {[1,3,5,10,15,20].map(n => <option key={n} value={n}>{n} 篇笔记</option>)}
            </select>
            <select value={maxPages} onChange={e => setMaxPages(Number(e.target.value))} disabled={running} className="px-3 py-2 border border-gray-200 rounded-lg text-sm bg-white">
              {[3,5,10,15,20,30].map(n => <option key={n} value={n}>每篇{n}页评论</option>)}
            </select>
          </div>
          <button onClick={handleStart} disabled={running || !keyword.trim()}
            className="w-full py-3.5 bg-gradient-to-r from-rose-500 to-red-600 text-white rounded-xl font-bold text-sm hover:from-rose-600 hover:to-red-700 disabled:opacity-40 transition-all shadow-lg shadow-rose-200">
            {running ? "⏳ 采集中..." : "🚀 一键采集"}
          </button>
          {msg && <div className={`text-xs p-2 rounded ${msg.includes("✅") || msg.includes("开始") ? "bg-green-50 text-green-700" : "bg-red-50 text-red-700"}`}>{msg}</div>}
           {running && (
            <div className="bg-gray-50 rounded-lg p-3 space-y-2">
              <div className="flex items-center gap-2 text-sm text-gray-600"><div className="w-3 h-3 border-2 border-rose-500 border-t-transparent rounded-full animate-spin" />{progress || "等待中..."}</div>
              <div className="text-xs text-gray-400">已采集 {total} 条评论</div>
              <button onClick={cancelPoll} className="w-full py-1.5 bg-gray-200 text-gray-500 rounded-lg text-xs hover:bg-gray-300 transition-colors">✕ 取消轮询</button>
            </div>
          )}
          {mode === "agent" && !running && total === 0 && (
            <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-700">
              💡 <b>Agent 需要本地运行。</b>如果你没有启动 Agent，请切换到「🖥️ 服务器模式」再试。
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
import { useRef } from "react";

// ─── Results ──────────────────────────────────────
function ResultsPage() {
  const { api } = useAuth();
  const [comments, setComments] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");
  const [sentF, setSentF] = useState<Sentiment | "all">("all");
  const [spamF, setSpamF] = useState<"all" | "valid" | "spam">("all");
  const [sortBy, setSortBy] = useState<"quality" | "likes">("quality");
  const [aiModel, setAiModel] = useState("qwen-flash");
  const [aiResult, setAiResult] = useState("");
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => { api("/results").then(d => { setComments(d.comments || []); setLoading(false); }).catch(() => setLoading(false)); }, []);

  const filtered = useMemo(() => {
    let r = [...comments];
    if (filter.trim()) { const kw = filter.trim().toLowerCase(); r = r.filter(c => (c.content || "").toLowerCase().includes(kw) || (c.nickname || "").toLowerCase().includes(kw)); }
    if (sentF !== "all") r = r.filter(c => analyzeSentiment(c.content || "") === sentF);
    if (spamF === "valid") r = r.filter(c => !isSpam(c));
    else if (spamF === "spam") r = r.filter(c => isSpam(c));
    if (sortBy === "quality") r.sort((a, b) => qualityScore(b) - qualityScore(a));
    else r.sort((a, b) => (b.likes || 0) - (a.likes || 0));
    return r;
  }, [comments, filter, sentF, spamF, sortBy]);

  const stats = useMemo(() => ({
    total: filtered.length, positive: filtered.filter(c => analyzeSentiment(c.content || "") === "positive").length,
    negative: filtered.filter(c => analyzeSentiment(c.content || "") === "negative").length,
    spam: filtered.filter(c => isSpam(c)).length,
    avgQ: filtered.length ? Math.round(filtered.reduce((s, c) => s + qualityScore(c), 0) / filtered.length) : 0,
  }), [filtered]);

  const handleAI = async (action: string) => {
    setAiLoading(true); setAiResult("");
    const d = await api("/ai/analyze", { method: "POST", body: JSON.stringify({ comments: filtered.slice(0, 50), model: aiModel, action }) });
    setAiResult(d.ok ? d.content : `❌ ${d.error || d.message}`); setAiLoading(false);
  };

  const handleExport = async () => {
    const d = await api("/export", { method: "POST", body: JSON.stringify({ comments: filtered.map(c => ({
      note_id: c.note_id, note_title: c.note_title, note_url: c.note_url, nickname: c.nickname, user_id: c.user_id, content: c.content,
      likes: c.likes, create_time: c.create_time, ip_location: c.ip_location,
      sentiment: sentimentLabels[analyzeSentiment(c.content || "")],
      quality_score: qualityScore(c), is_spam: isSpam(c) ? "是" : "否",
    })) }) });
    alert(d.ok ? `✅ 已导出 ${d.count} 条评论到:\n${d.filename}` : `❌ ${d.message}`);
  };

  if (loading) return <div className="text-center py-16 text-gray-400">⏳ 加载结果...</div>;

  return (
    <div className="space-y-4">
      {/* Stats */}
      <div className="grid grid-cols-5 gap-2">
        <StatC label="总评论" value={stats.total} color="rose" />
        <StatC label="正面" value={stats.positive} color="green" />
        <StatC label="负面" value={stats.negative} color="red" />
        <StatC label="疑似广告" value={stats.spam} color="amber" />
        <StatC label="平均质量" value={stats.avgQ} color="indigo" unit="分" />
      </div>

      {/* AI Panel */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-sm font-bold text-gray-700">🤖 AI 分析</span>
          <select value={aiModel} onChange={e => setAiModel(e.target.value)} className="text-xs px-2 py-1 border border-gray-200 rounded-lg bg-white">
            <option value="qwen-flash">百炼 Flash(免费额度)</option>
            <option value="qwen-plus">百炼 Plus</option>
            <option value="qwen-max">百炼 Max</option>
            <option value="deepseek-v4-flash">DeepSeek V4 Flash</option>
            <option value="deepseek-v4-pro">DeepSeek V4 Pro</option>
          </select>
          <button onClick={() => handleAI("analyze")} disabled={aiLoading || filtered.length === 0} className="text-xs px-3 py-1.5 bg-indigo-500 text-white rounded-lg hover:bg-indigo-600 disabled:opacity-40">📊 深度分析</button>
          <button onClick={() => handleAI("summary")} disabled={aiLoading || filtered.length === 0} className="text-xs px-3 py-1.5 bg-purple-500 text-white rounded-lg hover:bg-purple-600 disabled:opacity-40">📝 摘要</button>
          <button onClick={() => handleAI("report")} disabled={aiLoading || filtered.length === 0} className="text-xs px-3 py-1.5 bg-pink-500 text-white rounded-lg hover:bg-pink-600 disabled:opacity-40">📄 报告</button>
          <span className="text-xs text-gray-400">消耗 10-20 积分</span>
        </div>
        {aiLoading && <div className="mt-3 text-sm text-gray-500 flex items-center gap-2"><div className="w-3 h-3 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin" />AI 分析中...</div>}
        {aiResult && <div className="mt-3 bg-gray-50 rounded-lg p-3 text-sm text-gray-700 whitespace-pre-wrap leading-relaxed">{aiResult}</div>}
      </div>

      {/* Filters */}
      <div className="bg-white rounded-2xl border border-gray-200 p-3 flex flex-wrap items-end gap-2">
        <div className="flex-1 min-w-[150px]">
          <input value={filter} onChange={e => setFilter(e.target.value)} placeholder="过滤关键词..." className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-rose-300" />
        </div>
        <select value={sentF} onChange={e => setSentF(e.target.value as any)} className="px-2 py-2 border border-gray-200 rounded-lg text-xs bg-white"><option value="all">全部情感</option><option value="positive">正面</option><option value="negative">负面</option><option value="neutral">中性</option></select>
        <select value={spamF} onChange={e => setSpamF(e.target.value as any)} className="px-2 py-2 border border-gray-200 rounded-lg text-xs bg-white"><option value="all">全部</option><option value="valid">排除广告</option><option value="spam">仅广告</option></select>
        <button onClick={() => setSortBy("quality")} className={`px-3 py-2 rounded-lg text-xs font-medium ${sortBy === "quality" ? "bg-rose-500 text-white" : "bg-gray-100 text-gray-500"}`}>🏆 质量</button>
        <button onClick={() => setSortBy("likes")} className={`px-3 py-2 rounded-lg text-xs font-medium ${sortBy === "likes" ? "bg-rose-500 text-white" : "bg-gray-100 text-gray-500"}`}>❤️ 点赞</button>
        <button onClick={handleExport} className="px-4 py-2 bg-rose-500 text-white rounded-lg text-xs font-medium hover:bg-rose-600 ml-auto">📥 导出CSV</button>
      </div>

      {/* Comments */}
      <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden">
        <div className="px-4 py-3 border-b border-gray-100 font-bold text-gray-700 text-sm">💬 评论 ({filtered.length}/{comments.length})</div>
        {filtered.length === 0 ? <div className="py-16 text-center text-gray-400">🔍 暂无匹配结果</div> : (
          <div className="divide-y divide-gray-50 max-h-[500px] overflow-y-auto">
            {filtered.map((c, i) => {
              const s = analyzeSentiment(c.content || ""); const sp = isSpam(c); const qs = qualityScore(c);
              const { fragments } = highlightKeywords(c.content || "", filter.trim() ? [filter.trim()] : []);
              return (
                <div key={i} className={`px-4 py-3 hover:bg-gray-50/50 text-xs ${sp ? "bg-amber-50/30" : ""}`}>
                  <div className="flex items-center gap-2 mb-1 flex-wrap">
                    <span className="font-medium text-gray-800">{c.nickname}</span>
                    <span className="text-gray-400">{c.ip_location}</span>
                    <span className={`px-1.5 py-0.5 rounded-full ${s === "positive" ? "bg-emerald-100 text-emerald-700" : s === "negative" ? "bg-red-100 text-red-700" : "bg-gray-100 text-gray-500"}`}>{sentimentLabels[s].split(" ")[0]}</span>
                    {sp && <span className="bg-amber-100 text-amber-700 px-1.5 py-0.5 rounded-full">广告</span>}
                    <span className="text-gray-400 ml-auto">❤️{c.likes || 0} · {qs}分</span>
                  </div>
                  <p className="text-gray-700">{fragments.map((f, j) => <span key={j} className={f.highlight ? "bg-yellow-200 rounded px-0.5" : ""}>{f.text}</span>)}</p>
                  {c.note_title && <p className="text-gray-400 mt-1 truncate">📝 {c.note_title}</p>}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
import { useMemo } from "react";

function StatC({ label, value, color, unit }: { label: string; value: number; color: string; unit?: string }) {
  const cm: Record<string, string> = { rose: "bg-rose-50 text-rose-700 border-rose-200", green: "bg-emerald-50 text-emerald-700 border-emerald-200", red: "bg-red-50 text-red-700 border-red-200", slate: "bg-slate-50 text-slate-700 border-slate-200", amber: "bg-amber-50 text-amber-700 border-amber-200", indigo: "bg-indigo-50 text-indigo-700 border-indigo-200" };
  return <div className={`rounded-xl border p-2.5 text-center ${cm[color]}`}><div className="text-lg font-bold">{value}{unit && <span className="text-xs ml-0.5">{unit}</span>}</div><div className="text-[10px] opacity-70">{label}</div></div>;
}

// ─── Settings ─────────────────────────────────────
function SettingsPage() {
  const { api, user } = useAuth();
  const [a1, setA1] = useState(""); const [ws, setWs] = useState(""); const [wId, setWId] = useState("");
  const [msg, setMsg] = useState(""); const [hasCookie, setHasCookie] = useState(false);
  const [nickname, setNickname] = useState("");

  useEffect(() => { api("/cookies").then(d => { setHasCookie(d.has_cookie); setNickname(d.nickname || ""); }); }, []);

  const handleSave = async () => {
    const d = await api("/cookies", { method: "POST", body: JSON.stringify({ a1, web_session: ws, webId: wId }) });
    setMsg(d.message); if (d.ok) { setHasCookie(true); setNickname(d.nickname || ""); }
  };

  return (
    <div className="max-w-lg mx-auto space-y-5">
      {/* 账号模式说明 */}
      <div className="bg-gradient-to-r from-blue-50 to-indigo-50 border border-blue-200 rounded-2xl p-5">
        <h2 className="font-bold text-blue-800 mb-2 text-base">🏗️ 账号模式说明</h2>
        <div className="space-y-2 text-xs text-blue-700">
          <p><strong>本系统是「自带账号」模式：</strong></p>
          <p>• 每个用户使用<strong className="text-blue-900">自己的小红书账号</strong></p>
          <p>• 你粘贴的 Cookie 来自<strong className="text-blue-900">你浏览器登录的小红书账号</strong></p>
          <p>• 你的朋友使用时，也需要粘贴<strong className="text-blue-900">他自己账号的 Cookie</strong></p>
          <p className="text-blue-500 mt-1">❌ 系统不提供共享账号，不存储账号密码，不代登录</p>
        </div>
      </div>

      {/* Cookie 配置 */}
      <div className="bg-white rounded-2xl border border-gray-200 p-5 shadow-sm">
        <h2 className="font-bold text-gray-800 mb-1">⚙️ 配置你的小红书 Cookie</h2>
        <p className="text-xs text-gray-400 mb-4">从你自己的浏览器中复制，不会泄露给其他用户</p>

        <details className="mb-3 bg-blue-50 rounded-lg border border-blue-200 group">
          <summary className="px-3 py-2 cursor-pointer list-none flex items-center justify-between text-xs font-medium text-blue-700">
            📖 Cookie 获取教程（展开查看）
            <span className="text-blue-400 group-open:rotate-180 transition-transform">▼</span>
          </summary>
          <div className="px-3 pb-3 text-xs text-blue-700">
            <ol className="list-decimal pl-4 space-y-1">
              <li>Chrome 打开 <code className="bg-blue-100 px-1 rounded">xiaohongshu.com</code> → 手机扫码登录</li>
              <li>按 F12 → Application → Cookies → 选 <code className="bg-blue-100 px-1 rounded">xiaohongshu.com</code></li>
              <li>找到 <code className="bg-blue-100 px-1 rounded font-bold">a1</code>（以18开头）和 <code className="bg-blue-100 px-1 rounded font-bold">web_session</code></li>
              <li>复制粘贴到下方表单</li>
            </ol>
          </div>
        </details>

        <div className="space-y-3">
          <div>
            <label className="text-xs font-medium text-gray-600 mb-1 block">a1 * <span className="text-gray-400">（设备标识，以18开头）</span></label>
            <input value={a1} onChange={e => setA1(e.target.value)} placeholder="例如: 18b5f4a7c9d2e1f3a5b7c9d1e3f5a7b9..." className="w-full px-3 py-2.5 border border-gray-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-rose-300 font-mono" />
          </div>
          <div>
            <label className="text-xs font-medium text-gray-600 mb-1 block">web_session * <span className="text-gray-400">（登录会话）</span></label>
            <input value={ws} onChange={e => setWs(e.target.value)} placeholder="浏览器 Cookie 中的 web_session" className="w-full px-3 py-2.5 border border-gray-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-rose-300 font-mono" />
          </div>
          <div>
            <label className="text-xs font-medium text-gray-600 mb-1 block">webId <span className="text-gray-400">（可选，设备指纹）</span></label>
            <input value={wId} onChange={e => setWId(e.target.value)} placeholder="可选" className="w-full px-3 py-2.5 border border-gray-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-rose-300 font-mono" />
          </div>
          <button onClick={handleSave} className="w-full py-3 bg-gradient-to-r from-rose-500 to-red-600 text-white rounded-xl font-bold text-sm">💾 保存并验证</button>
          {msg && <div className={`text-xs p-2 rounded ${msg.includes("✅") ? "bg-green-50 text-green-700" : "bg-red-50 text-red-700"}`}>{msg}</div>}
          {hasCookie && <div className="bg-green-50 border border-green-200 rounded-lg p-3 text-xs text-green-700">✅ 已保存 · {nickname ? `小红书昵称: ${nickname}` : "Cookie 有效"}</div>}
        </div>
      </div>

      {/* 封号风险详细说明 */}
      <div className="bg-white rounded-2xl border border-red-200 p-5 shadow-sm">
        <h2 className="font-bold text-red-700 mb-2">🚫 会被封号吗？—— 如实回答</h2>
        <div className="space-y-3 text-sm">
          <div className="bg-red-50 border border-red-200 rounded-lg p-3">
            <strong className="text-red-800">诚实回答：有风险，但可控。</strong>
            <p className="text-red-600 text-xs mt-1">小红书的风控系统目标是识别「机器行为」，不是「一刀切封号」。</p>
          </div>

          <div className="grid gap-2 text-xs">
            <div className="bg-amber-50 border border-amber-200 rounded-lg p-3">
              <span className="font-bold text-amber-800">⚠️ 封号的核心触发条件：</span>
              <ul className="list-disc pl-4 mt-1 space-y-0.5 text-amber-700">
                <li><strong>异常频率</strong> — 每秒几十个请求（正常人不可能做到）</li>
                <li><strong>新注册小号</strong> — 刚注册没有任何历史行为直接开爬</li>
                <li><strong>批量注册</strong> — 同一设备/IP 大量注册账号</li>
                <li><strong>机房 IP</strong> — 阿里云/AWS/腾讯云等数据中心 IP</li>
                <li><strong>写操作</strong> — 自动点赞/评论/关注（主动骚扰其他用户）</li>
              </ul>
            </div>
            <div className="bg-green-50 border border-green-200 rounded-lg p-3">
              <span className="font-bold text-green-800">✅ 本系统已做的保护措施：</span>
              <ul className="list-disc pl-4 mt-1 space-y-0.5 text-green-700">
                <li><strong>频率限制</strong> — 每页评论间隔 1-3 秒，模仿真人浏览</li>
                <li><strong>随机延时</strong> — 不规律的暂停，避免机器特征</li>
                <li><strong>只读不写</strong> — 仅获取公开评论，不点赞不关注不评论</li>
                <li><strong>真实 Cookie</strong> — 每个人用自己的账号，非批量假号</li>
                <li><strong>数量限制</strong> — 免费版最多 3 篇笔记/5 页评论</li>
              </ul>
            </div>
          </div>

          <div className="bg-gray-50 rounded-lg p-3 text-xs">
            <span className="font-bold text-gray-700">📊 5 级封禁阶梯（从小到大的惩罚）：</span>
            <div className="space-y-1 mt-1">
              <div className="flex items-start gap-2"><span className="bg-gray-200 text-gray-600 px-1.5 py-0.5 rounded text-[10px] font-bold">Lv.1</span><span className="text-gray-600">返回空数据——请求被静默忽略，无任何提示</span></div>
              <div className="flex items-start gap-2"><span className="bg-yellow-100 text-yellow-700 px-1.5 py-0.5 rounded text-[10px] font-bold">Lv.2</span><span className="text-gray-600">弹出滑块验证——浏览器手动通过后恢复</span></div>
              <div className="flex items-start gap-2"><span className="bg-orange-100 text-orange-700 px-1.5 py-0.5 rounded text-[10px] font-bold">Lv.3</span><span className="text-gray-600">临时封 IP（30分钟-24小时）——切换网络或等待</span></div>
              <div className="flex items-start gap-2"><span className="bg-red-100 text-red-700 px-1.5 py-0.5 rounded text-[10px] font-bold">Lv.4</span><span className="text-gray-600">账号功能受限——不能评论/点赞但还能浏览</span></div>
              <div className="flex items-start gap-2"><span className="bg-red-300 text-red-800 px-1.5 py-0.5 rounded text-[10px] font-bold">Lv.5</span><span className="text-red-800 font-bold">🛑 永久封号——极少发生，通常需批量小黑号+商业营销</span></div>
            </div>
          </div>

          <div className="bg-indigo-50 border border-indigo-200 rounded-lg p-3 text-xs text-indigo-800">
            <strong>💡 最关键的原则：</strong>如果你的操作看起来就像一个正常人在刷小红书——偶尔看看、不会疯狂刷新、用的就是自己平时刷的号——<strong>基本不会触发封号</strong>。正常用量（每天采集几篇笔记的评论），在小红书看来和一个活跃用户的正常使用没有区别。
          </div>

          <div className="text-xs text-gray-400">
            ⚠️ 本系统仅提供工具服务，不对任何账号安全事件承担责任。请遵守小红书用户协议、<br/>
            《网络安全法》《数据安全法》《个人信息保护法》，采集数据仅限个人学习研究使用。
          </div>
        </div>
      </div>

      {/* AI 配置 */}
      <div className="bg-white rounded-2xl border border-gray-200 p-5 shadow-sm">
        <h2 className="font-bold text-gray-800 mb-1">🔑 AI 模型配置（管理员设置）</h2>
        <p className="text-xs text-gray-400 mb-3">API Key 由平台管理员统一配置，用户无需关心</p>
        <div className="space-y-2 text-xs text-gray-600">
          <div className="bg-gray-50 rounded-lg p-3">
            <span className="font-bold">百炼 (阿里云):</span> <code className="bg-gray-200 px-1 rounded text-xs">DASHSCOPE_API_KEY</code>
            <p className="text-gray-400 mt-0.5">免费额度 100万 tokens/月，个人使用几乎免费</p>
          </div>
          <div className="bg-gray-50 rounded-lg p-3">
            <span className="font-bold">DeepSeek:</span> <code className="bg-gray-200 px-1 rounded text-xs">DEEPSEEK_API_KEY</code>
            <p className="text-gray-400 mt-0.5">¥0.2/百万输入 tokens，性价比极高</p>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-gray-200 p-5 shadow-sm">
        <h2 className="font-bold text-gray-800 mb-1">💳 积分说明</h2>
        <div className="space-y-1 text-xs text-gray-600">
          <p>• 当前积分: <strong className="text-rose-600">{user?.credits || 0}</strong></p>
          <p>• 每次采集: 笔记数 × 5 积分</p>
          <p>• AI 摘要: 10 积分/次</p>
          <p>• AI 深度分析/报告: 20 积分/次</p>
          <p className="text-gray-400 mt-2">💡 积分不足？联系管理员充值</p>
        </div>
      </div>
    </div>
  );
}

// ─── Admin ────────────────────────────────────────
function AdminPage() {
  const { api } = useAuth();
  const [stats, setStats] = useState<any>({});
  const [users, setUsers] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [addAmt, setAddAmt] = useState<Record<number, number>>({});

  useEffect(() => {
    api("/admin/stats").then(d => d.ok && setStats(d.stats));
    api("/admin/users").then(d => { if (d.ok) { setUsers(d.items); setTotal(d.total); } });
  }, []);

  const handleAddCredits = async (uid: number) => {
    const amt = addAmt[uid] || 0;
    if (amt <= 0) return;
    const d = await api(`/admin/users/${uid}/credits`, { method: "POST", body: JSON.stringify({ amount: amt }) });
    if (d.ok) {
      setUsers(users.map(u => u.id === uid ? { ...u, credits: d.remaining } : u));
      setAddAmt({ ...addAmt, [uid]: 0 });
    }
    alert(d.message);
  };

  return (
    <div className="space-y-5">
      <h2 className="text-xl font-bold text-gray-800">🛡️ 管理后台</h2>

      <div className="grid grid-cols-4 gap-3">
        <div className="bg-white rounded-xl border border-gray-200 p-4 text-center"><div className="text-2xl font-bold text-indigo-600">{stats.total_users || 0}</div><div className="text-xs text-gray-400">总用户</div></div>
        <div className="bg-white rounded-xl border border-gray-200 p-4 text-center"><div className="text-2xl font-bold text-green-600">{stats.active_today || 0}</div><div className="text-xs text-gray-400">今日活跃</div></div>
        <div className="bg-white rounded-xl border border-gray-200 p-4 text-center"><div className="text-2xl font-bold text-purple-600">{stats.total_ai_calls || 0}</div><div className="text-xs text-gray-400">AI调用次数</div></div>
        <div className="bg-white rounded-xl border border-gray-200 p-4 text-center"><div className="text-2xl font-bold text-rose-600">{stats.total_credits_used || 0}</div><div className="text-xs text-gray-400">总消耗积分</div></div>
      </div>

      <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden">
        <div className="px-5 py-3 border-b border-gray-100 font-bold text-gray-700 text-sm">👥 用户管理 ({total})</div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead><tr className="bg-gray-50 text-gray-500"><th className="text-left py-2 px-4">邮箱</th><th className="text-left py-2 px-4">用户名</th><th className="text-left py-2 px-4">角色</th><th className="text-left py-2 px-4">积分</th><th className="text-left py-2 px-4">操作</th></tr></thead>
            <tbody className="divide-y divide-gray-50">
              {users.map(u => (
                <tr key={u.id}>
                  <td className="py-2 px-4">{u.email}</td><td className="py-2 px-4">{u.username}</td>
                  <td className="py-2 px-4"><span className={`px-1.5 py-0.5 rounded-full text-xs ${u.role === "admin" ? "bg-rose-100 text-rose-700" : "bg-gray-100 text-gray-600"}`}>{u.role}</span></td>
                  <td className="py-2 px-4 font-mono">{u.credits}</td>
                  <td className="py-2 px-4">
                    <div className="flex items-center gap-1">
                      <input type="number" min="1" value={addAmt[u.id] || ""} onChange={e => setAddAmt({ ...addAmt, [u.id]: Number(e.target.value) })} placeholder="积分" className="w-16 px-2 py-1 border border-gray-200 rounded text-xs" />
                      <button onClick={() => handleAddCredits(u.id)} className="px-2 py-1 bg-indigo-500 text-white rounded text-xs hover:bg-indigo-600">充值</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
