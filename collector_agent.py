"""
采集代理 (Collector Agent) — 用户本地运行
===========================================
作用：接收 SaaS 平台的采集任务，使用用户本地 IP 执行实际采集，
     结果回传到平台。完全隔离每个用户的网络流量。

启动方式：
  pip install requests xhshow
  python collector_agent.py --server http://你的服务器IP:5050 --token 你的登录Token

工作流程：
  1. 用户在浏览器操作 SaaS 平台，提交采集任务
  2. SaaS 平台将任务放入队列
  3. 本代理从队列拉取任务 → 用本地 IP 执行采集 → 回传结果
  4. 用户在浏览器看到实时进度和结果

架构图：
  ┌──────────────┐     ┌──────────────────┐     ┌──────────────┐
  │  你的浏览器    │────▶│  SaaS 平台(服务器) │◀────│  collector    │
  │  操作界面      │◀────│  认证/计费/存储    │────▶│  agent(本地)  │
  └──────────────┘     └──────────────────┘     └──────────────┘
                              │                       │
                              │  任务队列              │  实际 HTTP 请求
                              │  (Redis/SQLite)       │  (用你的IP)
                              │                       │
                                                   ┌──────────────┐
                                                   │  小红书服务器   │
                                                   └──────────────┘
"""

import requests
import time
import json
import sys
import os
import argparse
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import Optional

# ─── 配置 ──────────────────────────────────────────

@dataclass
class Config:
    server_url: str = "http://localhost:5050"
    token: str = ""
    poll_interval: int = 3  # 轮询间隔（秒）
    request_delay: float = 1.5  # 每次请求间隔

config = Config()

# ─── Agent 核心逻辑 ────────────────────────────────

class CollectorAgent:
    def __init__(self):
        self.running = True
        self.active_task = False
        self.xhshow_available = False

        try:
            from xhshow import Xhshow
            self.xhshow_available = True
            print("✅ xhshow 签名库已加载")
        except ImportError:
            print("⚠️  xhshow 未安装，请运行: pip install xhshow")
            print("   采集功能将不可用（但 Agent 可以运行等待）")

    def _api(self, path: str, method: str = "GET", body: dict = None) -> dict:
        """调用 SaaS 平台 API"""
        headers = {
            "Authorization": f"Bearer {config.token}",
            "Content-Type": "application/json",
        }
        url = f"{config.server_url}/api{path}"
        try:
            if method == "GET":
                resp = requests.get(url, headers=headers, timeout=15)
            else:
                resp = requests.post(url, headers=headers, json=body, timeout=15)
            return resp.json()
        except Exception as e:
            return {"ok": False, "message": f"连接失败: {e}"}

    def verify_token(self) -> bool:
        """验证 Token 是否有效"""
        data = self._api("/me")
        if data.get("ok"):
            user = data.get("user", {})
            print(f"✅ 已连接到 SaaS 平台")
            print(f"   用户: {user.get('username')} ({user.get('email')})")
            print(f"   积分: {user.get('credits')}")
            print(f"   套餐: {user.get('plan')}")
            return True
        else:
            print(f"❌ 连接失败: {data.get('message', '未知错误')}")
            print(f"   请检查 Token 是否正确，或服务器是否在运行")
            return False

    def poll_for_task(self) -> Optional[dict]:
        """轮询是否有待执行的采集任务"""
        data = self._api("/agent/task")
        if data.get("ok") and data.get("has_task"):
            return data.get("task")
        return None

    def execute_collect(self, task: dict):
        """执行采集任务 —— 用本地 IP 发请求"""
        self.active_task = True
        keyword = task["keyword"]
        note_type = task.get("note_type", "all")
        sort_by = task.get("sort_by", "general")
        max_notes = task.get("max_notes", 5)
        max_pages = task.get("max_pages", 10)
        cookies = task.get("cookies", {})

        if not self.xhshow_available:
            self._report_error(task["task_id"], "xhshow 未安装")
            self.active_task = False
            return

        from xhshow import Xhshow
        client = Xhshow()
        results = []

        try:
            # 更新状态
            self._update_progress(task["task_id"], f"🔍 搜索: {keyword}")

            # 1. 搜索笔记
            sp = {
                "keyword": keyword, "page": 1, "page_size": max_notes,
                "sort": sort_by,
                "note_type": {"all": 0, "video": 1, "normal": 2}[note_type],
            }
            uri = "/api/sns/web/v1/search/notes"
            url = f"https://edith.xiaohongshu.com{uri}"
            headers = client.sign_headers_get(uri=uri, cookies=cookies, params=sp)
            headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            headers["Referer"] = "https://www.xiaohongshu.com/"

            resp = requests.get(url, params=sp, headers=headers, cookies=cookies, timeout=30)
            sd = resp.json()

            if not sd.get("success"):
                self._report_error(task["task_id"], f"搜索失败: {sd.get('msg', '')}")
                self.active_task = False
                return

            notes = sd.get("data", {}).get("items", [])
            if not notes:
                self._update_progress(task["task_id"], "😕 未找到笔记")
                self._submit_results(task["task_id"], [])
                self.active_task = False
                return

            self._update_progress(task["task_id"], f"✅ 找到 {len(notes)} 篇笔记，开始采集评论...")

            # 2. 逐篇采集评论
            for i, note in enumerate(notes):
                nid = note.get("id", "")
                ntitle = note.get("note_card", {}).get("display_title", "")[:50]
                nurl = f"https://www.xiaohongshu.com/explore/{nid}"

                self._update_progress(
                    task["task_id"],
                    f"📝 [{i+1}/{len(notes)}] {ntitle[:30]}..."
                )
                time.sleep(config.request_delay)

                cursor = ""
                for pg in range(1, max_pages + 1):
                    cp = {
                        "note_id": nid, "cursor": cursor,
                        "top_comment_id": "",
                        "image_scenes": "FD_WM_WEBP,CRD_WM_WEBP",
                    }
                    uri2 = "/api/sns/web/v2/comment/page"
                    url2 = f"https://edith.xiaohongshu.com{uri2}"
                    ch = client.sign_headers_get(uri=uri2, cookies=cookies, params=cp)
                    ch["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    ch["Referer"] = nurl

                    try:
                        cr = requests.get(url2, params=cp, headers=ch, cookies=cookies, timeout=20)
                        cd = cr.json()
                    except:
                        break

                    if not cd.get("success"):
                        break

                    for c in cd.get("data", {}).get("comments", []):
                        results.append({
                            "note_id": nid, "note_title": ntitle, "note_url": nurl,
                            "nickname": c.get("user_info", {}).get("nickname", ""),
                            "user_id": c.get("user_info", {}).get("user_id", ""),
                            "content": c.get("content", ""),
                            "likes": int(c.get("like_count", 0)),
                            "create_time": int(c.get("create_time", 0)),
                            "ip_location": c.get("ip_location", ""),
                        })
                        for sc in c.get("sub_comments", []):
                            results.append({
                                "note_id": nid, "note_title": ntitle, "note_url": nurl,
                                "nickname": sc.get("user_info", {}).get("nickname", ""),
                                "user_id": sc.get("user_info", {}).get("user_id", ""),
                                "content": sc.get("content", ""),
                                "likes": int(sc.get("like_count", 0)),
                                "create_time": int(sc.get("create_time", 0)),
                                "ip_location": sc.get("ip_location", ""),
                            })

                    if not cd.get("data", {}).get("has_more"):
                        break
                    cursor = cd.get("data", {}).get("cursor", "")
                    time.sleep(config.request_delay)

            # 3. 提交结果
            self._update_progress(task["task_id"], f"🎉 完成！共 {len(results)} 条")
            self._submit_results(task["task_id"], results)

        except Exception as e:
            self._report_error(task["task_id"], str(e))
        finally:
            self.active_task = False

    def _update_progress(self, task_id: str, progress: str):
        self._api("/agent/progress", "POST", {
            "task_id": task_id, "progress": progress,
        })

    def _submit_results(self, task_id: str, results: list):
        self._api("/agent/results", "POST", {
            "task_id": task_id, "comments": results,
        })

    def _report_error(self, task_id: str, error: str):
        self._api("/agent/error", "POST", {
            "task_id": task_id, "error": error,
        })

    def run(self):
        """主循环"""
        if not self.verify_token():
            return

        print(f"\n🔄 开始监听采集任务（每 {config.poll_interval} 秒检查一次）")
        print(f"   📍 采集流量来自: 本机IP（完全隔离）")
        print(f"   ⏹  按 Ctrl+C 停止\n")

        while self.running:
            try:
                if not self.active_task:
                    task = self.poll_for_task()
                    if task:
                        print(f"\n📥 收到任务: {task['keyword']}")
                        print(f"   笔记数: {task['max_notes']}, 每篇评论页数: {task['max_pages']}")
                        self.execute_collect(task)
                        print(f"✅ 任务完成，继续监听...\n")
                time.sleep(config.poll_interval)
            except KeyboardInterrupt:
                print("\n⏹  已停止")
                break
            except Exception as e:
                print(f"⚠️ 异常: {e}，5秒后重试...")
                time.sleep(5)


# ─── 入口 ──────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="小红书采集代理 - 本地运行版")
    parser.add_argument("--server", default="http://localhost:5050", help="SaaS 平台地址")
    parser.add_argument("--token", required=True, help="登录 Token（在平台页面按 F12 → Console → 输入 getToken() 获取）")
    parser.add_argument("--interval", type=int, default=3, help="轮询间隔（秒）")
    parser.add_argument("--delay", type=float, default=1.5, help="请求延时（秒）")

    args = parser.parse_args()
    config.server_url = args.server.rstrip("/")
    config.token = args.token
    config.poll_interval = args.interval
    config.request_delay = args.delay

    print("""
╔══════════════════════════════════════════════════════╗
║  📕 小红书采集代理 (Collector Agent)                   ║
║                                                      ║
║  作用: 接收平台任务，用本机 IP 执行采集                 ║
║  你的小红书 Cookie 不会上传到服务器                     ║
║  采集流量完全走你的网络，与服务器解耦                    ║
╚══════════════════════════════════════════════════════╝
    """)

    agent = CollectorAgent()
    agent.run()


if __name__ == "__main__":
    main()
