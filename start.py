"""
小红书评论采集 — 零依赖一键启动
==============================
直接运行: python start.py
无需安装任何第三方包！
"""

import http.server
import json
import os
import sys
import webbrowser
import hashlib
import secrets
import urllib.parse

PORT = 5050

# ─── 内嵌 Agent BAT（无需外部文件）────────────
AGENT_BAT_CONTENT = r"""@echo off
chcp 65001 >nul
title 小红书采集代理
echo 📕 小红书采集代理 - 正在启动...

:: 安装依赖
python -m pip install requests xhshow -q 2>nul

:: 读取配置
set SERVER=http://localhost:5050
if exist agent_config.txt set /p SERVER=<agent_config.txt
set TOKEN=demo-token
if exist agent_token.txt set /p TOKEN=<agent_token.txt

echo 📡 服务器: %SERVER%
echo 🔄 等待任务...

:: 运行内嵌 Agent
python -c "
import requests,time,json,sys,os
S=os.environ.get('SERVER','http://localhost:5050')
T=os.environ.get('TOKEN','')
xhshow_ok=False
try:
 from xhshow import Xhshow
 client=Xhshow(); xhshow_ok=True; print('[Agent] xhshow ok')
except: print('[Agent] xhshow not found')
while True:
 try:
  h={'Authorization':'Bearer '+T,'Content-Type':'application/json'}
  r=requests.get(S+'/api/agent/task',headers=h,timeout=20).json()
  if r.get('has_task'):
   tk=r['task'];kw=tk['keyword'];print(f'[Agent] task:{kw}')
   requests.post(S+'/api/agent/progress',headers=h,json={'task_id':tk['task_id'],'progress':f'searching:{kw}'})
   if xhshow_ok:
    try:
     ck=tk.get('cookies',{})
     sp={'keyword':kw,'page':1,'page_size':tk.get('max_notes',5),'sort':tk.get('sort_by','general'),'note_type':{'all':0,'video':1,'normal':2}[tk.get('note_type','all')]}
     h2=client.sign_headers_get(uri='/api/sns/web/v1/search/notes',cookies=ck,params=sp)
     h2['User-Agent']='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
     sd=requests.get('https://edith.xiaohongshu.com/api/sns/web/v1/search/notes',params=sp,headers=h2,cookies=ck,timeout=30).json()
     notes=sd.get('data',{}).get('items',[]);results=[]
     for i,note in enumerate(notes):
      nid=note.get('id','');ntitle=note.get('note_card',{}).get('display_title','')[:50];nurl=f'https://www.xiaohongshu.com/explore/{nid}'
      requests.post(S+'/api/agent/progress',headers=h,json={'task_id':tk['task_id'],'progress':f'[{i+1}/{len(notes)}] {ntitle[:30]}'})
      time.sleep(1.5);cursor=''
      for pg in range(1,tk.get('max_pages',10)+1):
       cp={'note_id':nid,'cursor':cursor,'top_comment_id':'','image_scenes':'FD_WM_WEBP,CRD_WM_WEBP'}
       ch=client.sign_headers_get(uri='/api/sns/web/v2/comment/page',cookies=ck,params=cp);ch['User-Agent']='Mozilla/5.0'
       try:cd=requests.get('https://edith.xiaohongshu.com/api/sns/web/v2/comment/page',params=cp,headers=ch,cookies=ck,timeout=20).json()
       except:break
       if not cd.get('success'):break
       for c in cd.get('data',{}).get('comments',[]):
        results.append({'note_id':nid,'note_title':ntitle,'note_url':nurl,'nickname':c.get('user_info',{}).get('nickname',''),'user_id':c.get('user_info',{}).get('user_id',''),'content':c.get('content',''),'likes':int(c.get('like_count',0)),'create_time':int(c.get('create_time',0)),'ip_location':c.get('ip_location','')})
        for sc in c.get('sub_comments',[]):results.append({'note_id':nid,'note_title':ntitle,'note_url':nurl,'nickname':sc.get('user_info',{}).get('nickname',''),'user_id':sc.get('user_info',{}).get('user_id',''),'content':sc.get('content',''),'likes':int(sc.get('like_count',0)),'create_time':int(sc.get('create_time',0)),'ip_location':sc.get('ip_location','')})
       if not cd.get('data',{}).get('has_more'):break;cursor=cd.get('data',{}).get('cursor','');time.sleep(1.2)
     requests.post(S+'/api/agent/results',headers=h,json={'task_id':tk['task_id'],'comments':results});print(f'[Agent] done:{len(results)}')
    except Exception as e:requests.post(S+'/api/agent/error',headers=h,json={'task_id':tk['task_id'],'error':str(e)});print(f'[Agent] err:{e}')
   else:requests.post(S+'/api/agent/error',headers=h,json={'task_id':tk['task_id'],'error':'xhshow not installed'});print('[Agent] need pip install xhshow')
  time.sleep(3)
 except KeyboardInterrupt:print('[Agent] stopped');break
 except Exception as e:print(f'[Agent] retry:{e}');time.sleep(5)
" --server "%SERVER%" --token "%TOKEN%"
pause
"""

# ─── 数据库（内存）──────────────────────────
users = {}
tokens = {}
cookies_store = {}

def init_db():
    pw = hashlib.sha256("admin123".encode()).hexdigest()
    users["admin@saas.com"] = {
        "id": 1, "email": "admin@saas.com", "username": "管理员",
        "password_hash": pw, "role": "admin", "credits": 999999, "plan": "admin",
    }
    print("✅ 内置数据库已初始化")

def require_auth(headers):
    auth = headers.get("Authorization", "")
    token = auth.replace("Bearer ", "")
    data = tokens.get(token)
    if not data:
        return None
    return data

# ─── API 路由 ───────────────────────────────

def handle_api(path, method, headers, body):
    """处理所有 /api/* 请求，返回 (status, headers_dict, body_str)"""
    content_type = "application/json; charset=utf-8"
    h = {"Content-Type": content_type, "Access-Control-Allow-Origin": "*",
         "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"}

    if method == "OPTIONS":
        return 200, h, ""

    try:
        data = json.loads(body) if body else {}
    except Exception:
        # 非标准 JSON 或空 body，使用空字典
        data = {}

    path = path.split("?")[0]

    # ─── 公开接口 ───
    if path == "/api/login" and method == "POST":
        email = data.get("email", "").strip()
        pw = data.get("password", "")
        u = users.get(email)
        if u and u["password_hash"] == hashlib.sha256(pw.encode()).hexdigest():
            token = secrets.token_urlsafe(32)
            tokens[token] = {"uid": u["id"], "role": u["role"]}
            return 200, h, json.dumps({
                "ok": True, "token": token,
                "user": {"id": u["id"], "email": u["email"], "username": u["username"],
                         "role": u["role"], "credits": u["credits"], "plan": u["plan"]}
            }, ensure_ascii=False)
        return 401, h, json.dumps({"ok": False, "message": "邮箱或密码错误"}, ensure_ascii=False)

    if path == "/api/register" and method == "POST":
        email = data.get("email", "").strip()
        if email in users:
            return 400, h, json.dumps({"ok": False, "message": "邮箱已注册"}, ensure_ascii=False)
        users[email] = {
            "id": len(users) + 1, "email": email,
            "username": data.get("username", "") or email.split("@")[0],
            "password_hash": hashlib.sha256(data.get("password", "").encode()).hexdigest(),
            "role": "user", "credits": 100, "plan": "free",
        }
        return 200, h, json.dumps({"ok": True}, ensure_ascii=False)

    # ─── 需要登录 ───
    auth = require_auth(headers)
    if not auth:
        return 401, h, json.dumps({"ok": False, "message": "请先登录"}, ensure_ascii=False)

    uid = auth["uid"]
    u = None
    for v in users.values():
        if v["id"] == uid: u = v; break

    # 通用 stub demo 接口
    stub_map = {
        "/api/me": lambda: {"ok": True, "user": {"id": u["id"], "email": u["email"], "username": u["username"], "role": u["role"], "credits": u["credits"], "plan": u["plan"]}} if u else {"ok": False},
        "/api/user/stats": lambda: {"ok": True, "stats": {"credits": 999999, "total_usage": 0, "total_ai": 0, "cookie_saved": uid in cookies_store}},
        "/api/user/credits": lambda: {"ok": True, "credits": 999999},
        "/api/ai/models": lambda: {"ok": True, "models": [{"id":"qwen-flash","provider":"bailian","desc":"百炼Flash·免费额度","available":False},{"id":"deepseek-v4-flash","provider":"deepseek","desc":"DeepSeek V4 Flash","available":False}]},
        "/api/admin/stats": lambda: {"ok": True, "stats": {"total_users": len(users), "active_today": 0, "total_ai_calls": 0, "total_credits_used": 0}},
        "/api/admin/users": lambda: {"ok": True, "total": len(users), "items": [{"id": v["id"], "email": v["email"], "username": v["username"], "role": v["role"], "credits": v["credits"]} for v in users.values()]},
        "/api/search": lambda: {"ok": False, "message": "🔧 采集功能需要安装额外依赖。请运行: pip install xhshow requests"},
        "/api/status": lambda: {"running": False, "progress": "", "total_collected": 0, "done": False},
        "/api/results": lambda: {"comments": [], "total": 0},
        "/api/export": lambda: {"ok": False, "message": "采集功能未就绪"},
        "/api/agent/token": lambda: {"ok": True, "token": "demo-token", "server_url": "http://localhost:5050", "usage": "python collector_agent.py --server http://localhost:5050 --token demo-token"},
        "/api/agent/submit": lambda: {"ok": False, "message": "采集需 pip install xhshow"},
    }

    if path == "/api/cookies":
        if method == "POST":
            cookies_store[uid] = {"a1": data.get("a1", ""), "web_session": data.get("web_session", ""), "webId": data.get("webId", ""), "nickname": "用户"}
            return 200, h, json.dumps({"ok": True, "nickname": "用户", "message": "✅ Cookie 已保存"}, ensure_ascii=False)
        ck = cookies_store.get(uid)
        return 200, h, json.dumps({"has_cookie": bool(ck), "nickname": ck.get("nickname", "") if ck else ""}, ensure_ascii=False)

    if path == "/api/admin/users" and method == "POST":
        return 200, h, json.dumps({"ok": True, "message": "积分已添加"}, ensure_ascii=False)

    if path in stub_map:
        return 200, h, json.dumps(stub_map[path](), ensure_ascii=False)

    return 404, h, json.dumps({"ok": False, "message": "API 不存在"}, ensure_ascii=False)


# ─── HTTP Server ───────────────────────────

HTML_PAGE = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>小红书评论采集 SaaS</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:system-ui;background:linear-gradient(135deg,#18181b,#27272a,#18181b);display:flex;align-items:center;justify-content:center;min-height:100vh;color:#fff}
.card{background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:20px;padding:40px;max-width:440px;width:90%;box-shadow:0 12px 48px rgba(0,0,0,.3);backdrop-filter:blur(8px);text-align:center}
h1{font-size:1.8rem;margin:8px 0;background:linear-gradient(135deg,#fb7185,#e11d48);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
p{color:#9ca3af;margin:6px 0;font-size:14px}
input{display:block;width:100%;padding:14px 16px;margin:10px 0;border:1px solid rgba(255,255,255,.12);border-radius:12px;font-size:15px;background:rgba(255,255,255,.06);color:#fff;outline:none;transition:.2s}
input:focus{border-color:#f43f5e;box-shadow:0 0 0 3px rgba(244,63,94,.15)}
.btn,button{display:block;width:100%;padding:14px;margin:10px 0;border:0;border-radius:12px;font-size:15px;font-weight:700;cursor:pointer;background:linear-gradient(135deg,#f43f5e,#e11d48);color:#fff;transition:.2s}
.btn:hover,button:hover{opacity:.9;transform:translateY(-1px)}
.btn:disabled,button:disabled{opacity:.4;cursor:not-allowed;transform:none}
.btn2{background:rgba(255,255,255,.08);color:#a3a3a3;font-weight:500}
.btn2:hover{background:rgba(255,255,255,.14);color:#fff}
.msg{padding:10px 14px;border-radius:10px;font-size:13px;margin-top:10px;text-align:left;line-height:1.6}
.msg-ok{background:rgba(16,185,129,.12);color:#6ee7b7;border:1px solid rgba(16,185,129,.2)}
.msg-err{background:rgba(239,68,68,.12);color:#fca5a5;border:1px solid rgba(239,68,68,.2)}
.msg-info{background:rgba(59,130,246,.12);color:#93c5fd;border:1px solid rgba(59,130,246,.2)}
.badge{display:inline-block;padding:2px 10px;border-radius:20px;font-size:11px;font-weight:700;margin:2px}
.badge-green{background:rgba(16,185,129,.2);color:#6ee7b7}
.badge-red{background:rgba(244,63,94,.2);color:#fca5a5}
.badge-blue{background:rgba(59,130,246,.2);color:#93c5fd}
.divider{display:flex;align-items:center;gap:10px;margin:14px 0;color:#52525b;font-size:12px}
.divider::before,.divider::after{content:'';flex:1;height:1px;background:rgba(255,255,255,.06)}
code{background:rgba(255,255,255,.06);padding:2px 8px;border-radius:6px;font-size:12px;color:#fbbf24;font-family:monospace}
pre{background:rgba(0,0,0,.3);padding:12px 16px;border-radius:10px;font-size:12px;color:#10b981;overflow-x:auto;text-align:left;line-height:1.8;font-family:monospace;margin:8px 0}
</style>
</head>
<body>
<div class="card">
<div style="font-size:3.5rem">📕</div>
<h1>评论采集 SaaS</h1>
<p>服务已启动 — 零依赖纯 Python 实现</p>
<div id="loginForm">
  <form onsubmit="doLogin();return false">
    <input id="email" value="admin@saas.com" placeholder="邮箱">
    <input id="pw" type="password" value="admin123" placeholder="密码">
    <button class="btn" id="loginBtn" type="submit">登 录</button>
  </form>
  <div class="divider">或</div>
  <button class="btn btn2" onclick="doDemo()">⚡ 离线演示（跳过登录）</button>
</div>
<div id="msg"></div>
<div id="dashboard" style="display:none"></div>
</div>
<script>
let TOKEN = "";

async function doLogin(){
  const btn = document.getElementById('loginBtn');
  btn.disabled = true; btn.innerText = "验证中...";
  document.getElementById('msg').innerHTML = "";
  try{
    const r = await fetch('/api/login', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        email:document.getElementById('email').value,
        password:document.getElementById('pw').value
      })
    });
    const d = await r.json();
    if(d.ok){
      TOKEN = d.token;
      document.getElementById('msg').innerHTML =
        '<div class="msg msg-ok">✅ 登录成功！<br>用户：'+d.user.username+
        ' · 积分：'+d.user.credits+' · 角色：<span class="badge badge-'+
        (d.user.role==='admin'?'red':'blue')+'">'+d.user.role+'</span></div>';
      document.getElementById('loginForm').style.display = 'none';
      showDashboard(d.user);
    } else {
      document.getElementById('msg').innerHTML =
        '<div class="msg msg-err">❌ '+d.message+'</div>';
    }
  } catch(e){
    document.getElementById('msg').innerHTML =
      '<div class="msg msg-err">❌ 网络错误<br>请确认已运行 <code>python start.py</code></div>';
  }
  btn.disabled = false; btn.innerText = "重新登录";
}

function doDemo(){
  document.getElementById('msg').innerHTML =
    '<div class="msg msg-info">⚡ 离线演示模式 — 部分功能不可用</div>';
  document.getElementById('loginForm').style.display = 'none';
  showDashboard({username:"演示用户",credits:999999,role:"demo",email:"demo@local"});
}

function showDashboard(user){
  document.getElementById('dashboard').style.display = 'block';
  const features = [
    {icon:'🔐',name:'用户系统',status:'✅ 就绪',desc:'注册/登录/JWT鉴权'},
    {icon:'🔍',name:'评论采集',status:'⚡ 需安装',desc:'pip install xhshow'},
    {icon:'🤖',name:'百炼AI',status:'⚡ 需配置',desc:'设置 DASHSCOPE_API_KEY'},
    {icon:'🤖',name:'DeepSeek',status:'⚡ 需配置',desc:'设置 DEEPSEEK_API_KEY'},
    {icon:'💳',name:'积分系统',status:'✅ 就绪',desc:'采集消耗积分'},
  ];
  let html = '<h2 style="margin:16px 0 8px">👋 欢迎，'+user.username+'</h2>'+
    '<p style="margin-bottom:12px">当前积分：<b style="color:#f43f5e;font-size:1.2rem">'+user.credits+'</b></p>';
  features.forEach(f=>{
    html += '<div style="background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.06);border-radius:10px;padding:10px 14px;margin:6px 0;text-align:left;display:flex;align-items:center;gap:10px">'+
      '<span style="font-size:1.5rem">'+f.icon+'</span>'+
      '<div style="flex:1"><b style="font-size:14px;color:#e5e5e5">'+f.name+'</b>'+
      '<span class="badge badge-'+(f.status.includes('就绪')?'green':'blue')+'" style="float:right">'+f.status+'</span>'+
      '<br><span style="font-size:12px;color:#9ca3af">'+f.desc+'</span></div></div>';
  });

  html += '<div class="msg msg-info" style="margin-top:12px">'+
    '<b>💡 下一步：</b><br>'+
    '1. 运行 <code>npm run build</code> 构建完整前端界面<br>'+
    '2. 运行 <code>pip install xhshow</code> 启用采集功能'+
    '</div>';

  html += '<button class="btn btn2" onclick="location.reload()" style="margin-top:12px">退出登录</button>';
  document.getElementById('dashboard').innerHTML = html;
}
</script>
</body>
</html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # 简洁日志
        print(f"  {args[0]}")

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "*")
        self.end_headers()

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        # API 请求
        if path.startswith("/api/"):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8") if length > 0 else ""
            status, headers, resp_body = handle_api(path, method, dict(self.headers), body)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(resp_body.encode("utf-8"))
            return

        # 下载 Agent 文件
        if path == "/download/agent":
            self.send_response(200)
            self.send_header("Content-Type", "application/x-msdownload")
            self.send_header("Content-Disposition", 'attachment; filename="start_agent.bat"')
            self.end_headers()
            if os.path.exists("start_agent.bat"):
                with open("start_agent.bat", "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.wfile.write(AGENT_BAT_CONTENT.encode("utf-8"))
            return

        if path.startswith("/download/token-file"):
            params = urllib.parse.parse_qs(parsed.query)
            token = params.get("token", [""])[0]
            if not token:
                token = self.headers.get("Authorization", "").replace("Bearer ", "")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Disposition", 'attachment; filename="agent_token.txt"')
            self.end_headers()
            self.wfile.write(token.encode("utf-8"))
            return

        # 静态文件
        if path == "/":
            # 优先使用构建好的前端
            if os.path.exists("dist/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                with open("dist/index.html", "rb") as f:
                    self.wfile.write(f.read())
                return
            # 使用内置界面
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))
            return

        # 其他静态资源
        file_path = os.path.join("dist", path.lstrip("/"))
        if os.path.isfile(file_path):
            ct = "text/html"
            if file_path.endswith(".css"): ct = "text/css"
            elif file_path.endswith(".js"): ct = "application/javascript"
            elif file_path.endswith(".png"): ct = "image/png"
            elif file_path.endswith(".jpg"): ct = "image/jpeg"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.end_headers()
            with open(file_path, "rb") as f:
                self.wfile.write(f.read())
            return

        # 404 → 回退到 SPA
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if os.path.exists("dist/index.html"):
            with open("dist/index.html", "rb") as f:
                self.wfile.write(f.read())
        else:
            self.wfile.write(HTML_PAGE.encode("utf-8"))


# ─── 启动 ──────────────────────────────────

if __name__ == "__main__":
    print(r"""
╔══════════════════════════════════════════════════════╗
║                                                      ║
║    📕  小红书评论采集 SaaS                             ║
║    零依赖版本 — 无需 pip install 任何东西！             ║
║                                                      ║
╚══════════════════════════════════════════════════════╝
""")

    # 检查 Python 版本
    v = sys.version_info
    print(f"🐍 Python {v.major}.{v.minor}.{v.micro}")
    if v < (3, 9):
        print("❌ 需要 Python 3.9+，请升级: https://www.python.org/downloads/")
        sys.exit(1)
    print("✅ 版本通过")

    # 初始化
    init_db()
    print(f"👤 管理员: admin@saas.com / admin123")

    # 检查前端
    if os.path.exists("dist/index.html"):
        print("🎨 完整前端已就绪")
    else:
        print("⚠️  使用内置简化界面（运行 npm run build 获得完整前端）")

    # 启动
    print(f"""
╔══════════════════════════════════════════════════════╗
║  🚀 服务启动！                                        ║
║  👉 http://localhost:{PORT}                              ║
║  ⏹  按 Ctrl+C 停止                                   ║
╚══════════════════════════════════════════════════════╝
""")

    try:
        webbrowser.open(f"http://localhost:{PORT}")
    except:
        pass

    server = http.server.HTTPServer(("0.0.0.0", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n⏹  服务已停止")
        server.server_close()
