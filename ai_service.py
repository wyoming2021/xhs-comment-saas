"""
AI 服务集成 — 百炼 (DashScope) + DeepSeek
===========================================
通过 OpenAI 兼容接口调用：

百炼 (阿里云 DashScope):
  base_url: https://dashscope.aliyuncs.com/compatible-mode/v1
  模型: qwen-plus, qwen-max, qwen-turbo, qwen-flash

DeepSeek:
  base_url: https://api.deepseek.com
  模型: deepseek-v4-flash, deepseek-v4-pro
"""

import os
import json
import time
from typing import Optional
from dataclasses import dataclass


# ─── 模型定价 (RMB / 百万 tokens) ──────────────────

MODELS = {
    # 百炼
    "qwen-flash":    {"provider": "bailian", "input": 0.15, "output": 1.5,  "desc": "百炼·轻量·免费额度充足"},
    "qwen-plus":     {"provider": "bailian", "input": 0.8,  "output": 2.0,  "desc": "百炼·中档·性价比之选"},
    "qwen-max":      {"provider": "bailian", "input": 2.0,  "output": 6.0,  "desc": "百炼·旗舰·最强能力"},
    "qwen-turbo":    {"provider": "bailian", "input": 0.3,  "output": 0.6,  "desc": "百炼·快速·低延迟"},
    # DeepSeek
    "deepseek-v4-flash": {"provider": "deepseek", "input": 1.0, "output": 2.0, "desc": "DeepSeek V4·轻量·成本极低"},
    "deepseek-v4-pro":   {"provider": "deepseek", "input": 12.0, "output": 24.0, "desc": "DeepSeek V4·旗舰·最强推理"},
    "deepseek-chat":     {"provider": "deepseek", "input": 1.0, "output": 2.0, "desc": "DeepSeek·旧版兼容"},
}

PROVIDER_BASE = {
    "bailian":  "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "deepseek": "https://api.deepseek.com",
}


def get_api_key(provider: str) -> Optional[str]:
    """从环境变量获取 API Key，也支持从数据库配置读取"""
    env_map = {
        "bailian": "DASHSCOPE_API_KEY",
        "deepseek": "DEEPSEEK_API_KEY",
    }
    key = os.getenv(env_map.get(provider, ""), "")
    if key:
        return key
    # 也可以从数据库 configs 表读取
    try:
        from models import get_db
        db = get_db()
        row = db.execute("SELECT value FROM configs WHERE key=?", (f"{provider}_api_key",)).fetchone()
        db.close()
        if row:
            return row["value"]
    except:
        pass
    return None


def call_ai(
    model: str,
    messages: list[dict],
    stream: bool = False,
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> dict:
    """
    统一 AI 调用接口
    返回: {"ok": True/False, "content": "...", "usage": {...}, "cost_rmb": ..., "error": "..."}
    """
    if model not in MODELS:
        return {"ok": False, "error": f"不支持的模型: {model}。可选: {', '.join(MODELS.keys())}"}

    config = MODELS[model]
    provider = config["provider"]
    base_url = PROVIDER_BASE[provider]
    api_key = get_api_key(provider)

    if not api_key:
        return {
            "ok": False,
            "error": f"未配置 {provider} API Key。\n"
                     f"百炼: 在阿里云百炼控制台获取 → 设置环境变量 DASHSCOPE_API_KEY\n"
                     f"DeepSeek: 在 platform.deepseek.com 获取 → 设置环境变量 DEEPSEEK_API_KEY"
        }

    try:
        import requests

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        # DeepSeek 思维链支持
        if provider == "deepseek" and "pro" in model:
            payload["extra_body"] = {"thinking": {"type": "enabled"}}

        if stream:
            payload["stream"] = True

        resp = requests.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=120,
        )

        if resp.status_code != 200:
            return {"ok": False, "error": f"API 返回错误 {resp.status_code}: {resp.text[:300]}"}

        data = resp.json()

        if stream:
            # 流式聚合
            full_content = ""
            for line in resp.iter_lines():
                if line:
                    line_str = line.decode("utf-8")
                    if line_str.startswith("data: "):
                        chunk_str = line_str[6:]
                        if chunk_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(chunk_str)
                            delta = chunk.get("choices", [{}])[0].get("delta", {})
                            full_content += delta.get("content", "")
                        except:
                            pass
            return {"ok": True, "content": full_content, "usage": {}, "cost_rmb": 0}
        else:
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            usage = data.get("usage", {})
            input_tokens = usage.get("prompt_tokens", 0)
            output_tokens = usage.get("completion_tokens", 0)
            cost = (input_tokens * config["input"] + output_tokens * config["output"]) / 1_000_000
            return {
                "ok": True,
                "content": content,
                "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
                "cost_rmb": round(cost, 6),
                "model": model,
                "provider": provider,
            }

    except ImportError:
        return {"ok": False, "error": "缺少 requests 库，请执行: pip install requests"}
    except Exception as e:
        return {"ok": False, "error": f"AI 调用异常: {str(e)}"}


# ─── 高层应用函数 ─────────────────────────────────

def analyze_comments_ai(comments: list[dict], model: str = "qwen-flash") -> dict:
    """用 AI 深度分析评论数据"""
    if not comments:
        return {"ok": False, "error": "没有评论数据"}

    # 构建评论摘要
    sample = comments[:50]  # 最多50条
    comments_text = "\n".join([
        f"[{c.get('nickname','?')} | 👍{c.get('likes',0)} | {c.get('ip_location','')}]: {c.get('content','')[:200]}"
        for c in sample
    ])

    prompt = f"""你是一个社交媒体数据分析专家。请分析以下小红书评论区数据，用中文回复。

评论数据（{len(sample)}条）：
{comments_text}

请从以下维度分析：
1. 📊 整体情感倾向（正面/负面比例估算）
2. 🔥 用户关注的核心话题（提取3-5个关键词）
3. 💬 最有价值的前3条评论（引述并说明原因）
4. ⚠️ 需要注意的负面反馈或风险点
5. 💡 总结建议（1-2句话）

请用简洁的结构化格式回复，每条不超过2行。"""

    result = call_ai(model, [
        {"role": "system", "content": "你是一个专业的数据分析师，回复简洁、结构化、有洞察。"},
        {"role": "user", "content": prompt},
    ], temperature=0.3, max_tokens=1500)

    return result


def summarize_comments(comments: list[dict], model: str = "qwen-flash") -> dict:
    """AI 总结评论"""
    if not comments:
        return {"ok": False, "error": "没有评论数据"}
    text = "\n".join([c.get("content", "")[:150] for c in comments[:30]])
    prompt = f"用100字以内总结以下小红书评论的核心观点和情绪：\n\n{text}"

    return call_ai(model, [
        {"role": "system", "content": "你是一个社交媒体评论总结助手。"},
        {"role": "user", "content": prompt},
    ], temperature=0.5, max_tokens=300)


def generate_report(comments: list[dict], keyword: str, model: str = "qwen-plus") -> dict:
    """生成完整分析报告"""
    text = "\n".join([f"[{c.get('nickname','')}]: {c.get('content','')[:100]}" for c in comments[:40]])
    prompt = f"""基于以下小红书关于「{keyword}」的评论数据，生成一份简洁的分析报告（200字以内）：

{text}

报告结构：
1. 总体评价
2. 主要关注点
3. 用户情绪
4. 一句话建议"""

    return call_ai(model, [
        {"role": "system", "content": "你是专业的市场研究分析师。"},
        {"role": "user", "content": prompt},
    ], temperature=0.4, max_tokens=500)


def get_available_models() -> list[dict]:
    """返回可用模型列表（仅列出已配置 API Key 的）"""
    available = []
    for model_id, config in MODELS.items():
        key = get_api_key(config["provider"])
        available.append({
            "id": model_id,
            "provider": config["provider"],
            "desc": config["desc"],
            "input_price": config["input"],
            "output_price": config["output"],
            "available": bool(key),
        })
    return available
