"""
小红书评论采集 — 参考实现模板
================================
本脚本展示如何使用开源社区工具进行小红书评论采集。

重要声明：
- 仅供学习研究使用，请遵守小红书用户协议及相关法律法规
- 需要手动获取浏览器 Cookie（合法登录后从 DevTools 复制）
- 签名算法会随平台更新而变化，需定期维护
- 务必控制请求频率，避免对平台造成负担

环境安装：
  pip install xhshow requests curl_cffi

Cookie 获取方式：
  1. 用 Chrome/Edge 正常登录小红书网页版
  2. F12 → Application → Cookies → xiaohongshu.com
  3. 复制 a1, web_session, webId 三个值
  4. 填入下方的 COOKIES 字典
"""

from __future__ import annotations
import csv
import json
import os
import time
import random
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field

# ============================================================
# 配置区 — 请替换为你自己的 Cookie
# ============================================================

COOKIES = {
    "a1": "your_a1_cookie_here",          # ← 替换
    "web_session": "your_web_session_here", # ← 替换
    "webId": "your_web_id_here",           # ← 替换
}

# 代理配置（可选，格式: "http://user:pass@host:port"）
PROXY: Optional[str] = None

# 请求间隔（秒），建议 2-5 秒
REQUEST_DELAY = 3.0

# 输出目录
OUTPUT_DIR = Path("./output")


# ============================================================
# 核心实现
# ============================================================

@dataclass
class CommentData:
    """评论数据结构"""
    note_id: str
    note_url: str
    page: int
    comment_id: str
    nickname: str
    user_id: str
    content: str
    likes: int
    create_time: int
    ip_location: str
    parent_comment_id: str = ""


@dataclass
class XhsCommentCrawler:
    """
    小红书评论采集器

    使用 xhshow 库生成签名，配合 requests 发送请求。
    签名算法会自动处理 x-s, x-t, x-s-common, x-b3-traceid 等参数。
    """

    cookies: dict = field(default_factory=dict)
    proxy: Optional[str] = None
    delay: float = 3.0
    _client: object = field(init=False, repr=False)

    def __post_init__(self):
        """初始化 xhshow 客户端"""
        try:
            from xhshow import Xhshow

            self._xhshow = Xhshow()
            self._available = True
            print("✅ xhshow 签名库加载成功")
        except ImportError:
            print("⚠️  xhshow 未安装，请运行: pip install xhshow")
            print("   回退到手动签名模式（可能无法通过验证）")
            self._available = False
            self._xhshow = None

    # ── 签名生成 ──────────────────────────────────────

    def _build_headers(self, uri: str, params: dict | None = None,
                       payload: dict | None = None) -> dict:
        """构建包含完整签名的请求头"""
        base = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": "https://www.xiaohongshu.com/",
            "Origin": "https://www.xiaohongshu.com",
        }

        if self._available:
            try:
                if payload is not None:
                    signed = self._xhshow.sign_headers_post(
                        uri=uri, cookies=self.cookies, payload=payload
                    )
                else:
                    signed = self._xhshow.sign_headers_get(
                        uri=uri, cookies=self.cookies, params=params or {}
                    )
                base.update(signed)
            except Exception as e:
                print(f"  ⚠️ 签名生成失败: {e}")

        return base

    # ── 基础 HTTP 请求 ──────────────────────────────

    def _get(self, url: str, params: dict | None = None) -> dict:
        """发送 GET 请求"""
        uri = url.replace("https://edith.xiaohongshu.com", "")
        headers = self._build_headers(uri, params=params)

        import requests

        proxies = {"http": self.proxy, "https": self.proxy} if self.proxy else None
        resp = requests.get(
            url, params=params, headers=headers,
            cookies=self.cookies, proxies=proxies, timeout=30
        )
        return resp.json()

    # ── 评论采集 ─────────────────────────────────────

    def fetch_comments(self, note_id: str, max_pages: int = 50) -> list[CommentData]:
        """
        获取指定笔记的所有评论（含二级评论）

        参数:
            note_id: 笔记 ID（从 URL 中提取的 24 位字符串）
            max_pages: 最大翻页数

        返回:
            评论数据列表
        """
        all_comments: list[CommentData] = []
        cursor = ""
        base_url = "https://edith.xiaohongshu.com/api/sns/web/v2/comment/page"

        for page in range(1, max_pages + 1):
            print(f"\n📄 第 {page} 页 (cursor={cursor[:20]}...)")

            # 构建参数
            params = {
                "note_id": note_id,
                "top_comment_id": "",
                "image_scenes": "FD_WM_WEBP,CRD_WM_WEBP",
            }
            if cursor:
                params["cursor"] = cursor

            data = self._get(base_url, params)

            # 错误处理
            if not data.get("success"):
                code = data.get("code", "unknown")
                msg = data.get("msg", "unknown error")
                print(f"  ❌ API 返回错误: code={code}, msg={msg}")
                if code == 3000015:
                    print("  → 签名失效，请检查 xhshow 版本或 Cookie 有效性")
                break

            # 解析评论
            comment_list = data.get("data", {}).get("comments", [])
            if not comment_list:
                print("  → 没有更多评论了")
                break

            for c in comment_list:
                comment = CommentData(
                    note_id=note_id,
                    note_url=f"https://www.xiaohongshu.com/explore/{note_id}",
                    page=page,
                    comment_id=c.get("id", ""),
                    nickname=c.get("user_info", {}).get("nickname", ""),
                    user_id=c.get("user_info", {}).get("user_id", ""),
                    content=c.get("content", ""),
                    likes=int(c.get("like_count", 0)),
                    create_time=int(c.get("create_time", 0)),
                    ip_location=c.get("ip_location", ""),
                )
                all_comments.append(comment)

                # 处理二级评论
                sub_count = int(c.get("sub_comment_count", 0))
                if sub_count > 0:
                    sub_comments = c.get("sub_comments", [])
                    for sc in sub_comments:
                        sub = CommentData(
                            note_id=note_id,
                            note_url=f"https://www.xiaohongshu.com/explore/{note_id}",
                            page=page,
                            comment_id=sc.get("id", ""),
                            nickname=sc.get("user_info", {}).get("nickname", ""),
                            user_id=sc.get("user_info", {}).get("user_id", ""),
                            content=sc.get("content", ""),
                            likes=int(sc.get("like_count", 0)),
                            create_time=int(sc.get("create_time", 0)),
                            ip_location=sc.get("ip_location", ""),
                            parent_comment_id=c.get("id", ""),
                        )
                        all_comments.append(sub)

                print(f"  ├─ [{c.get('user_info', {}).get('nickname', '?')}]: "
                      f"{c.get('content', '')[:40]}...")

            # 翻页控制
            has_more = data.get("data", {}).get("has_more", False)
            cursor = data.get("data", {}).get("cursor", "")
            if not has_more:
                print("  → 已到最后一页")
                break

            # 礼貌等待
            wait = self.delay + random.uniform(0, 1)
            time.sleep(wait)

        return all_comments

    # ── 批量处理 ─────────────────────────────────────

    def fetch_comments_batch(self, note_ids: list[str], max_pages: int = 50):
        """批量采集多个笔记的评论"""
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        for i, note_id in enumerate(note_ids):
            print(f"\n{'='*60}")
            print(f"📝 [{i+1}/{len(note_ids)}] 处理笔记: {note_id}")
            print(f"{'='*60}")

            comments = self.fetch_comments(note_id, max_pages)
            self._save_to_csv(comments, note_id)

            if i < len(note_ids) - 1:
                time.sleep(self.delay * 2)  # 笔记间更长间隔

    # ── 保存 ─────────────────────────────────────────

    def _save_to_csv(self, comments: list[CommentData], note_id: str):
        """保存评论到 CSV"""
        if not comments:
            return

        filepath = OUTPUT_DIR / f"comments_{note_id}.csv"
        with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "笔记ID", "笔记链接", "页码", "评论ID",
                "评论者昵称", "评论者ID", "评论内容",
                "点赞数", "评论时间", "IP属地", "父评论ID"
            ])
            for c in comments:
                writer.writerow([
                    c.note_id, c.note_url, c.page, c.comment_id,
                    c.nickname, c.user_id, c.content,
                    c.likes, c.create_time, c.ip_location,
                    c.parent_comment_id,
                ])

        print(f"\n💾 已保存 {len(comments)} 条评论到: {filepath}")


# ============================================================
# 使用示例
# ============================================================

def main():
    """主函数 - 使用示例"""

    # 检查配置
    if COOKIES["a1"] == "your_a1_cookie_here":
        print("=" * 60)
        print("⚠️  请先配置 Cookie！")
        print("=" * 60)
        print("""
获取 Cookie 的步骤:
  1. 用浏览器登录 https://www.xiaohongshu.com
  2. 按 F12 打开开发者工具
  3. 进入 Application → Cookies → xiaohongshu.com
  4. 找到并复制以下三个值:
     - a1 (很长的一串)
     - web_session
     - webId
  5. 填入本文件顶部的 COOKIES 字典

更简单的方案（推荐）:
  直接使用 MediaCrawler 项目，支持扫码登录:
    git clone https://github.com/NanmiCoder/MediaCrawler
    cd MediaCrawler
    pip install -r requirements.txt
    # 修改 config/base_config.py 中 ENABLE_GET_COMMENTS = True
    python main.py --platform xhs --lt qrcode --type search
        """)
        return

    # 初始化采集器
    crawler = XhsCommentCrawler(
        cookies=COOKIES,
        proxy=PROXY,
        delay=REQUEST_DELAY,
    )

    # 示例：采集单个笔记的评论
    # 从笔记链接中提取 note_id:
    # https://www.xiaohongshu.com/explore/6764f52c000000000900c655
    #                                    ^^^^^^^^^^^^^^^^^^^^^^^^
    #                                    这就是 note_id

    example_note_id = "6764f52c000000000900c655"

    print(f"\n开始采集笔记 {example_note_id} 的评论...")
    comments = crawler.fetch_comments(example_note_id, max_pages=20)

    # 保存结果
    crawler._save_to_csv(comments, example_note_id)

    # 简单统计
    print(f"\n📊 采集统计:")
    print(f"   总评论数: {len(comments)}")
    print(f"   总点赞数: {sum(c.likes for c in comments)}")
    print(f"   平均点赞: {sum(c.likes for c in comments) / max(len(comments), 1):.1f}")


if __name__ == "__main__":
    main()
