"""
多平台评论采集 SaaS 平台 — 主服务
====================================
启动: pip install flask flask-cors requests xhshow; python server.py
访问: http://localhost:5050
管理员: admin@saas.com / admin123
"""

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import time, json, csv, os, threading, webbrowser, sys
from datetime import datetime
from dataclasses import dataclass, asdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from models import (
    create_user, verify_user, get_user, list_users,
    consume_credits, add_credits, log_ai_call,
    save_user_cookie, get_user_cookie,
    create_token, verify_token, get_stats, get_user_stats,
)
from ai_service import (
    call_ai, analyze_comments_ai, summarize_comments,
    generate_report, get_available_models,
)

app = Flask(__name__, static_folder="dist", static_url_path="")
CORS(app)
_collect_tasks: dict = {}

def require_auth(f):
    from functools import wraps
    @wraps(f)
    def w(*a, **kw):
        t = (request.headers.get("Authorization","").replace("Bearer ",""))
        d = verify_token(t)
        if not d: return jsonify({"ok":False,"message":"请先登录"}),401
        request.user_id=d["user_id"]; request.user_role=d["role"]; return f(*a,**kw)
    return w

def require_admin(f):
    from functools import wraps
    @wraps(f)
    def w(*a, **kw):
        t = (request.headers.get("Authorization","").replace("Bearer ",""))
        d = verify_token(t)
        if not d or d["role"]!="admin": return jsonify({"ok":False,"message":"需要管理员权限"}),403
        request.user_id=d["user_id"]; request.user_role=d["role"]; return f(*a,**kw)
    return w

@app.route("/")
def index(): return send_from_directory("dist","index.html")

@app.route("/<path:path>")
def fallback(path):
    if path.startswith("api/"): return jsonify({"ok":False,"message":"API路由不存在"}),404
    fp=os.path.join("dist",path)
    return send_from_directory("dist",path) if os.path.isfile(fp) else send_from_directory("dist","index.html")

# Auth
@app.route("/api/register",methods=["POST"])
def api_register():
    d=request.json; email=d.get("email","").strip(); name=d.get("username","").strip() or email.split("@")[0]; pw=d.get("password","").strip()
    if not email or len(pw)<6: return jsonify({"ok":False,"message":"邮箱格式错误或密码少于6位"})
    return jsonify(create_user(email,name,pw))

@app.route("/api/login",methods=["POST"])
def api_login():
    d=request.json; r=verify_user(d.get("email","").strip(),d.get("password","").strip())
    if r["ok"]:
        u=r["user"]; token=create_token(u)
        return jsonify({"ok":True,"token":token,"user":{"id":u["id"],"email":u["email"],"username":u["username"],"role":u["role"],"credits":u["credits"],"plan":u["plan"]}})
    return jsonify(r)

@app.route("/api/me")
@require_auth
def api_me():
    u=get_user(request.user_id)
    if not u: return jsonify({"ok":False}),404
    return jsonify({"ok":True,"user":{"id":u["id"],"email":u["email"],"username":u["username"],"role":u["role"],"credits":u["credits"],"plan":u["plan"]}})

@app.route("/api/user/stats")
@require_auth
def api_user_stats(): return jsonify({"ok":True,"stats":get_user_stats(request.user_id)})

@app.route("/api/user/credits")
@require_auth
def api_user_credits():
    u=get_user(request.user_id); return jsonify({"ok":True,"credits":u["credits"] if u else 0})

# Cookies
@app.route("/api/cookies",methods=["POST"])
@require_auth
def api_save_cookie():
    d=request.json; a1=d.get("a1","").strip(); ws=d.get("web_session","").strip(); wId=d.get("webId","").strip()
    if not a1 or not ws: return jsonify({"ok":False,"message":"a1和web_session必填"})
    try:
        import requests as req; from xhshow import Xhshow
        client=Xhshow(); cookies={"a1":a1,"web_session":ws,"webId":wId}
        uri="/api/sns/web/v1/user/self"
        h=client.sign_headers_get(uri=uri,cookies=cookies)
        h.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
        r=req.get(f"https://edith.xiaohongshu.com{uri}",headers=h,cookies=cookies,timeout=15)
        if r.status_code != 200:
            raise Exception(f"小红书返回 HTTP {r.status_code}，Cookie 可能已过期")
        try:
            data=r.json()
        except Exception:
            raise Exception("小红书返回了非 JSON 数据，Cookie 可能已过期或触发了风控")
        if data.get("success"):
            nn=data.get("data",{}).get("nickname","用户")
            save_user_cookie(request.user_id,a1,ws,wId,nn)
            return jsonify({"ok":True,"nickname":nn,"message":f"✅ 登录成功！{nn}"})
        return jsonify({"ok":False,"message":f"Cookie 无效: {data.get('msg','')}"})
    except ImportError:
        save_user_cookie(request.user_id,a1,ws,wId)
        return jsonify({"ok":True,"nickname":"用户","message":"✅ Cookie 已保存（未验证）"})
    except Exception as e:
        # Cookie 验证失败，但依旧保存（让用户先试试能不能采集）
        save_user_cookie(request.user_id,a1,ws,wId)
        return jsonify({"ok":True,"nickname":"用户","message":f"⚠️ Cookie 验证失败: {str(e)}，但已保存，可以尝试采集"})

@app.route("/api/cookies")
@require_auth
def api_get_cookie():
    ck=get_user_cookie(request.user_id)
    return jsonify({"has_cookie":bool(ck),"nickname":ck.get("nickname","") if ck else "","a1_preview":(ck["a1"][:20]+"...") if ck and ck.get("a1") else ""})

# Search + Collect
@app.route("/api/search",methods=["POST"])
@require_auth
def api_search():
    uid=request.user_id
    if uid in _collect_tasks:
        t = _collect_tasks[uid]
        if t.get("running"):
            if t.get("_started_at", 0) > 0 and time.time() - t["_started_at"] > 300:
                t["running"] = False; t["done"] = True; t["progress"] = "⏰ 上次任务超时已自动清理"
            else:
                return jsonify({"ok":False,"message":"已有任务运行中，请等待或刷新页面"})
    d=request.json; kw=d.get("keyword","").strip(); nt=d.get("note_type","all"); sb=d.get("sort_by","general")
    mn=min(int(d.get("max_notes",5)),20); mp=min(int(d.get("max_comment_pages",10)),30)
    if not kw: return jsonify({"ok":False,"message":"请输入搜索关键词"})
    ck=get_user_cookie(uid)
    if not ck: return jsonify({"ok":False,"message":"请先在设置中配置小红书Cookie"})
    cost=mn*5; cr=consume_credits(uid,cost,"xhs_collect",f"关键词:{kw},笔记数:{mn}")
    if not cr["ok"]: return jsonify({"ok":False,"message":cr["message"]})
    _collect_tasks[uid]={"running":True,"progress":"初始化中...","collected":[],"done":False}
    threading.Thread(target=_do_collect,args=(uid,kw,nt,sb,mn,mp,ck),daemon=True).start()
    return jsonify({"ok":True,"message":f"采集已开始（消耗{cost}积分）","cost":cost})

@app.route("/api/status")
@require_auth
def api_status():
    t=_collect_tasks.get(request.user_id,{})
    return jsonify({"running":t.get("running",False),"progress":t.get("progress",""),"total_collected":len(t.get("collected",[])),"done":t.get("done",False),"comments_preview":[asdict(c) for c in t.get("collected",[])[-20:]]})

@app.route("/api/results")
@require_auth
def api_results():
    t=_collect_tasks.get(request.user_id,{}); comments=t.get("collected",[])
    return jsonify({"comments":[asdict(c) for c in comments],"total":len(comments)})

@app.route("/api/export",methods=["POST"])
@require_auth
def api_export():
    comments=request.json.get("comments",[]) if request.json else []
    if not comments:
        t=_collect_tasks.get(request.user_id,{}); comments=[asdict(c) for c in t.get("collected",[])]
    fn=f"xhs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    fp=os.path.join(os.path.dirname(__file__),"data","exports",fn); os.makedirs(os.path.dirname(fp),exist_ok=True)
    if comments:
        with open(fp,"w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(comments[0].keys())); w.writeheader(); w.writerows(comments)
    return jsonify({"ok":True,"filepath":fp,"filename":fn,"count":len(comments)})

# AI
@app.route("/api/ai/models")
@require_auth
def api_ai_models(): return jsonify({"ok":True,"models":get_available_models()})

@app.route("/api/ai/analyze",methods=["POST"])
@require_auth
def api_ai_analyze():
    d=request.json; comments=d.get("comments",[]); model=d.get("model","qwen-flash"); action=d.get("action","analyze")
    if not comments: return jsonify({"ok":False,"message":"没有评论数据"})
    cost=10 if action=="summary" else 20
    cr=consume_credits(request.user_id,cost,f"ai_{action}",f"模型:{model}")
    if not cr["ok"]: return jsonify({"ok":False,"message":cr["message"]})
    if action=="summary": result=summarize_comments(comments,model)
    elif action=="report": result=generate_report(comments,d.get("keyword",""),model)
    else: result=analyze_comments_ai(comments,model)
    if result["ok"]: log_ai_call(request.user_id,model,result.get("provider","unknown"),result.get("usage",{}).get("input_tokens",0),result.get("usage",{}).get("output_tokens",0),result.get("cost_rmb",0))
    return jsonify({**result,"cost":cost})

@app.route("/api/ai/chat",methods=["POST"])
@require_auth
def api_ai_chat():
    d=request.json; messages=d.get("messages",[]); model=d.get("model","qwen-flash")
    if not messages: return jsonify({"ok":False,"message":"请提供对话内容"})
    cr=consume_credits(request.user_id,5,"ai_chat",f"模型:{model}")
    if not cr["ok"]: return jsonify({"ok":False,"message":cr["message"]})
    result=call_ai(model,messages)
    if result["ok"]: log_ai_call(request.user_id,model,result.get("provider","unknown"),result.get("usage",{}).get("input_tokens",0),result.get("usage",{}).get("output_tokens",0),result.get("cost_rmb",0))
    return jsonify({**result,"cost":5})

# Admin
@app.route("/api/admin/stats")
@require_admin
def api_admin_stats(): return jsonify({"ok":True,"stats":get_stats()})

@app.route("/api/admin/users")
@require_admin
def api_admin_users():
    page=int(request.args.get("page",1)); size=int(request.args.get("size",20))
    return jsonify({"ok":True,**list_users(page,size)})

@app.route("/api/admin/users/<int:uid>/credits",methods=["POST"])
@require_admin
def api_admin_add_credits(uid):
    amt=int(request.json.get("amount",0))
    if amt<=0: return jsonify({"ok":False,"message":"积分数量必须大于0"})
    remaining=add_credits(uid,amt)
    return jsonify({"ok":True,"remaining":remaining,"message":f"已添加{amt}积分"})

# Collector
@dataclass
class CI:
    note_id:str=""; note_title:str=""; note_url:str=""; nickname:str=""; user_id:str=""; content:str=""; likes:int=0; create_time:int=0; ip_location:str=""

def _do_collect(uid,kw,nt,sb,mn,mp,ck):
    import requests as req
    t=_collect_tasks[uid]; t["collected"]=[]
    try:
        from xhshow import Xhshow; client=Xhshow(); cookies={"a1":ck["a1"],"web_session":ck["web_session"],"webId":ck.get("webId","")}
    except ImportError: t["progress"]="\u274c xhshow未安装，请执行 pip install xhshow"; t["running"]=False; return
    try:
        t["progress"]=f"\U0001f50d 搜索: {kw}"
        sp={"keyword":kw,"page":1,"page_size":mn,"sort":sb,"note_type":{"all":0,"video":1,"normal":2}[nt]}
        uri="/api/sns/web/v1/search/notes"
        h=client.sign_headers_get(uri=uri,cookies=cookies,params=sp)
        h.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
        sd=req.get(f"https://edith.xiaohongshu.com{uri}",params=sp,headers=h,cookies=cookies,timeout=30).json()
        notes=sd.get("data",{}).get("items",[])
        if not notes: t["progress"]="\U0001f615 未找到笔记"; t["done"]=True; t["running"]=False; return
        if not sd.get("success"): t["progress"]=f"\u274c 搜索失败: {sd.get('msg','')}"; t["done"]=True; t["running"]=False; return
        t["progress"]=f"\u2705 找到{len(notes)}篇笔记，开始采集评论..."
        for i,note in enumerate(notes):
            if not t.get("running"): break
            nid=note.get("id",""); ntitle=note.get("note_card",{}).get("display_title","")[:50]; nurl=f"https://www.xiaohongshu.com/explore/{nid}"
            t["progress"]=f"\U0001f4dd [{i+1}/{len(notes)}] {ntitle[:30]}..."; time.sleep(1.5)
            cursor=""
            for pg in range(1,mp+1):
                cp={"note_id":nid,"cursor":cursor,"top_comment_id":"","image_scenes":"FD_WM_WEBP,CRD_WM_WEBP"}
                uri2="/api/sns/web/v2/comment/page"
                ch=client.sign_headers_get(uri=uri2,cookies=cookies,params=cp)
                ch.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
                try: cd=req.get(f"https://edith.xiaohongshu.com{uri2}",params=cp,headers=ch,cookies=cookies,timeout=20).json()
                except: break
                if not cd.get("success"): break
                for c in cd.get("data",{}).get("comments",[]):
                    t["collected"].append(CI(note_id=nid,note_title=ntitle,note_url=nurl,nickname=c.get("user_info",{}).get("nickname",""),user_id=c.get("user_info",{}).get("user_id",""),content=c.get("content",""),likes=int(c.get("like_count",0)),create_time=int(c.get("create_time",0)),ip_location=c.get("ip_location","")))
                    for sc in c.get("sub_comments",[]): t["collected"].append(CI(note_id=nid,note_title=ntitle,note_url=nurl,nickname=sc.get("user_info",{}).get("nickname",""),user_id=sc.get("user_info",{}).get("user_id",""),content=sc.get("content",""),likes=int(sc.get("like_count",0)),create_time=int(sc.get("create_time",0)),ip_location=sc.get("ip_location","")))
                if not cd.get("data",{}).get("has_more"): break
                cursor=cd.get("data",{}).get("cursor",""); time.sleep(1.2)
        t["progress"]=f"\U0001f389 完成！共{len(t['collected'])}条评论"; t["done"]=True
    except Exception as e: t["progress"]=f"\u274c 异常: {str(e)}"
    finally: t["running"]=False

# ─── Agent API（采集代理模式 — 用户本地运行 collector_agent.py）───
# 架构：用户在浏览器提交任务 → 平台存队列 → 本地 Agent 拉取任务
#       → Agent 用本地 IP 执行采集 → 回传结果 → 平台展示

_pending_tasks: dict[str, dict] = {}  # task_id -> {user_id, task_data, status, ...}

@app.route("/api/agent/token", methods=["GET"])
@require_auth
def api_agent_token():
    """用户获取自己的 Token，用于本地 Agent 连接平台"""
    t = (request.headers.get("Authorization","").replace("Bearer ",""))
    u = get_user(request.user_id)
    return jsonify({
        "ok": True,
        "token": t,
        "server_url": request.host_url.rstrip("/"),
        "user": {"username": u["username"], "email": u["email"], "credits": u["credits"]} if u else None,
        "usage": f"python collector_agent.py --server {request.host_url.rstrip('/')} --token {t}",
    })


@app.route("/api/agent/task", methods=["GET"])
@require_auth
def api_agent_poll():
    """Agent 轮询是否有待执行任务"""
    import uuid
    uid = request.user_id
    
    # 检查是否有待处理的用户采集任务
    task = _collect_tasks.get(uid, {})
    if task.get("agent_pending") and task.get("agent_task"):
        at = task["agent_task"]
        task["agent_pending"] = False
        return jsonify({"ok": True, "has_task": True, "task": at})

    return jsonify({"ok": True, "has_task": False})


@app.route("/api/agent/submit", methods=["POST"])
@require_auth
def api_agent_submit():
    """用户通过浏览器提交任务到 Agent 队列"""
    uid = request.user_id
    data = request.json
    keyword = data.get("keyword", "").strip()
    
    if not keyword:
        return jsonify({"ok": False, "message": "请输入关键词"})
    
    ck = get_user_cookie(uid)
    if not ck:
        return jsonify({"ok": False, "message": "请先在设置中配置 Cookie"})

    cost = min(int(data.get("max_notes", 5)), 20) * 5
    cr = consume_credits(uid, cost, "xhs_collect_agent", f"关键词:{keyword}")
    if not cr["ok"]:
        return jsonify({"ok": False, "message": cr["message"]})

    import secrets
    task_id = secrets.token_hex(8)
    
    _collect_tasks[uid] = {
        "running": True,
        "progress": "等待 Agent 领取任务...",
        "collected": [],
        "done": False,
        "agent_pending": True,
        "agent_task": {
            "task_id": task_id,
            "keyword": keyword,
            "note_type": data.get("note_type", "all"),
            "sort_by": data.get("sort_by", "general"),
            "max_notes": min(int(data.get("max_notes", 5)), 20),
            "max_pages": min(int(data.get("max_comment_pages", 10)), 30),
            "cookies": {"a1": ck["a1"], "web_session": ck["web_session"], "webId": ck.get("webId", "")},
        },
    }
    
    return jsonify({"ok": True, "task_id": task_id, "message": f"任务已提交，等待本地 Agent 执行（消耗 {cost} 积分）"})


@app.route("/api/agent/progress", methods=["POST"])
@require_auth
def api_agent_progress():
    """Agent 回传进度"""
    uid = request.user_id
    data = request.json
    t = _collect_tasks.get(uid, {})
    t["progress"] = data.get("progress", "")
    return jsonify({"ok": True})


@app.route("/api/agent/results", methods=["POST"])
@require_auth
def api_agent_results():
    """Agent 回传采集结果"""
    uid = request.user_id
    data = request.json
    t = _collect_tasks.get(uid, {})
    for c in data.get("comments", []):
        t.setdefault("collected", []).append(CI(**{k: c.get(k, "") if k in ["note_id","note_title","note_url","nickname","user_id","content","ip_location"] else c.get(k, 0) for k in c}))
    t["done"] = True
    t["running"] = False
    t["progress"] = f"🎉 Agent 完成！共 {len(t['collected'])} 条评论"
    return jsonify({"ok": True, "count": len(t["collected"])})


@app.route("/api/agent/error", methods=["POST"])
@require_auth
def api_agent_error():
    """Agent 回传错误"""
    uid = request.user_id
    data = request.json
    t = _collect_tasks.get(uid, {})
    t["progress"] = f"❌ Agent 错误: {data.get('error', '未知')}"
    t["done"] = True
    t["running"] = False
    return jsonify({"ok": True})


if __name__=="__main__":
    if not os.path.exists("dist/index.html"): print("\u26a0\ufe0f 前端未构建！请运行 npm run build"); exit(1)
    print("""
\u2554\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2557
\u2551  \U0001f4d5 \u591a\u5e73\u53f0\u8bc4\u8bba\u91c7\u96c6 SaaS \u5e73\u53f0                 \u2551
\u2551  \U0001f449 http://localhost:5050                      \u2551
\u2551  \u9ed8\u8ba4\u7ba1\u7406\u5458: admin@saas.com / admin123    \u2551
\u2551  Ctrl+C \u505c\u6b62                                    \u2551
\u255a\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u255d""")
    webbrowser.open("http://localhost:5050")
    app.run(host="127.0.0.1",port=5050,debug=False)
