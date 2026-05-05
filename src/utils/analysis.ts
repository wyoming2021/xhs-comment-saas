/**
 * 评论分析工具函数
 * 情感分析 + 广告检测 + 质量评分 + 关键词高亮 + CSV导出
 */

export type Sentiment = "positive" | "negative" | "neutral";

const POSITIVE_WORDS = [
  "好用", "推荐", "喜欢", "赞", "不错", "好", "棒", "优秀", "完美",
  "值得", "种草", "爱了", "绝了", "太棒", "超级", "好物", "本命",
  "惊喜", "回购", "无限回购", "效果佳", "性价比高", "温和", "清爽",
  "滋润", "吸收快", "不油腻", "友好", "精致", "细腻", "有效",
  "强烈推荐", "年度爱用", "心水", "满意", "👍",
];

const NEGATIVE_WORDS = [
  "差", "不好", "垃圾", "失望", "后悔", "过敏", "红疹", "闷痘",
  "油腻", "不吸收", "没效果", "一般", "太贵", "不值", "性价比低",
  "广告", "水军", "取关", "不推荐", "别买", "踩雷", "难用",
  "刺激", "泛红", "刺痛", "智商税", "忽悠", "夸大",
];

export const sentimentLabels: Record<Sentiment, string> = {
  positive: "正面 👍",
  negative: "负面 👎",
  neutral: "中性 ➖",
};

/**
 * 简易情感分析（基于关键词）
 */
export function analyzeSentiment(text: string): Sentiment {
  let pos = 0, neg = 0;
  for (const w of POSITIVE_WORDS) if (text.includes(w)) pos++;
  for (const w of NEGATIVE_WORDS) if (text.includes(w)) neg++;
  if (pos > neg) return "positive";
  if (neg > pos) return "negative";
  return "neutral";
}

/**
 * 检测疑似广告/水军（接受宽松类型）
 */
const spamPatterns = [
  /加.*[微vV][信xX]/,
  /[+＋]\s*\d{5,}/,
  /私我/,
  /代购/,
  /优惠渠道/,
  /正品保证/,
  /免税店/,
  /直邮/,
  /联系我/,
  /加好友/,
];

export function isSpam(c: { content?: string; nickname?: string; likes?: number }): boolean {
  const content = c.content || "";
  const likes = c.likes ?? 0;
  const nickname = c.nickname || "";
  for (const p of spamPatterns) if (p.test(content)) return true;
  if (content.length < 5 && likes === 0) return true;
  if (/^[👍👎❤️🔥⭐💯✨🎉🙏😊😍🥰😘]+$/.test(content.trim())) return true;
  if (nickname.includes("代购") || nickname.includes("代理")) return true;
  return false;
}

/**
 * 评论质量评分 (0-100，接受宽松类型)
 */
export function qualityScore(c: { content?: string; likes?: number; subCommentCount?: number; isTop?: boolean; nickname?: string }): number {
  let score = 0;
  const len = (c.content || "").length;
  if (len >= 10 && len <= 200) score += 25;
  else if (len > 200) score += 20;
  else if (len >= 5) score += 10;
  const likes = c.likes ?? 0;
  if (likes > 500) score += 30;
  else if (likes > 100) score += 25;
  else if (likes > 10) score += 15;
  else if (likes > 0) score += 5;
  const sub = c.subCommentCount ?? 0;
  if (sub > 20) score += 20;
  else if (sub > 5) score += 15;
  else if (sub > 0) score += 8;
  if (c.isTop) score += 15;
  if (isSpam(c)) score -= 30;
  if (/(医生|配方师|成分|博士|教授|专家)/.test(c.nickname || "")) score += 10;
  return Math.max(0, Math.min(100, score));
}

/**
 * 关键词高亮
 */
export function highlightKeywords(text: string, keywords: string[]): { matched: boolean; fragments: { text: string; highlight: boolean }[] } {
  const active = keywords.filter(k => k.trim().length > 0);
  if (!active.length) return { matched: true, fragments: [{ text, highlight: false }] };
  const regex = new RegExp(`(${active.map(e => e.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  const parts = text.split(regex);
  const fragments = parts.filter(p => p !== "").map(part => ({
    text: part,
    highlight: active.some(kw => part.toLowerCase() === kw.toLowerCase()),
  }));
  return { matched: fragments.some(f => f.highlight), fragments };
}

/**
 * 导出 CSV（前端下载）
 */
export function exportToCSV(items: Record<string, any>[]): void {
  if (!items.length) return;
  const headers = Object.keys(items[0]);
  const rows = items.map(item =>
    headers.map(h => `"${String(item[h] ?? "").replace(/"/g, '""')}"`).join(",")
  );
  const csv = "\uFEFF" + [headers.join(","), ...rows].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `xhs_comments_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}
