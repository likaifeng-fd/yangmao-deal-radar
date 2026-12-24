"use strict";

/* Embedded sample fallback so the page also works when opened via file://
   (where fetch of data/deals.json is blocked). Dates are relative to today
   so the demo never shows stale offers as current. */
function daysFromNow(days) {
  const d = new Date(Date.now() + days * 86400000);
  return d.toISOString();
}
function today() { return new Date().toISOString().slice(0, 10); }
const FALLBACK = [
  { id: "sample-s", product: "Example AI Membership (sample)", benefit: "高价值会员 30 天示例",
    originalPrice: "$200/月", category: "ai-membership", tier: "S",
    claimUrl: "https://example.com/claim", sourceUrl: "https://example.com/source",
    verificationStatus: "unverified", discoveredAt: today(), expiresAt: daysFromNow(10),
    permanent: false, conditions: "虚构示例，仅演示界面与标签。",
    risks: { cardRequired: "no", realNameRequired: "unknown", autoRenew: "no", regionRestriction: "unknown", newUserOnly: "yes" }, sample: true },
  { id: "sample-api", product: "Example API Credits (sample)", benefit: "每月免费 Token 额度示例",
    originalPrice: "$20/月", category: "api-credits", tier: "A",
    claimUrl: "https://example.com/pricing", sourceUrl: "https://example.com/pricing",
    verificationStatus: "unverified", discoveredAt: today(), expiresAt: null,
    permanent: true, conditions: "虚构示例：长期免费档。",
    risks: { cardRequired: "no", realNameRequired: "no", autoRenew: "no", regionRestriction: "no", newUserOnly: "no" }, sample: true },
  { id: "sample-game", product: "Example Free Game (sample)", benefit: "限时免费游戏示例，领取后保留",
    originalPrice: "以商店页为准", category: "games", tier: "B",
    claimUrl: "https://example.com/game", sourceUrl: "https://example.com/game",
    verificationStatus: "unverified", discoveredAt: today(), expiresAt: daysFromNow(1),
    permanent: false, conditions: "虚构示例：24 小时内截止演示。",
    risks: { cardRequired: "no", realNameRequired: "unknown", autoRenew: "no", regionRestriction: "unknown", newUserOnly: "no" }, sample: true },
  { id: "sample-domain", product: "Example Domain (sample)", benefit: "首年免费域名示例",
    originalPrice: "$12/年", category: "domains", tier: "C",
    claimUrl: "https://example.com/domain", sourceUrl: "https://example.com/domain",
    verificationStatus: "unverified", discoveredAt: today(), expiresAt: daysFromNow(21),
    permanent: false, conditions: "虚构示例：注意续费价格。",
    risks: { cardRequired: "yes", realNameRequired: "unknown", autoRenew: "yes", regionRestriction: "unknown", newUserOnly: "yes" }, sample: true }
];

const SECTIONS = [
  { key: "today", label: "今日新增" },
  { key: "featured", label: "重磅福利" },
  { key: "expiring", label: "即将过期" },
  { key: "permanent", label: "永久免费" },
  { key: "claimed", label: "已领取" },
  { key: "favorites", label: "我的收藏" }
];
const CATEGORY_LABEL = { "ai-membership": "AI 会员", "api-credits": "免费 API / Token",
  servers: "服务器", domains: "域名", software: "正版软件", games: "游戏",
  memberships: "各类会员", other: "其他" };
const RISK_LABEL = { cardRequired: "绑卡", realNameRequired: "实名",
  autoRenew: "自动续费", regionRestriction: "地区限制", newUserOnly: "仅新用户" };
const TIER_RANK = { S: 0, A: 1, B: 2, C: 3 };

const store = {
  load(key) { try { return new Set(JSON.parse(localStorage.getItem(key) || "[]")); } catch { return new Set(); } },
  save(key, set) { try { localStorage.setItem(key, JSON.stringify([...set])); } catch { /* private mode */ } }
};
const claimed = store.load("yangmao:claimed");
const favorites = store.load("yangmao:favorites");

let deals = [];
let activeSection = "featured";

function isExpired(deal) { return deal.expiresAt && new Date(deal.expiresAt) < new Date(); }
function inSection(deal, key) {
  const now = Date.now();
  switch (key) {
    case "today": return deal.discoveredAt === today() && !isExpired(deal);
    case "featured": return (deal.tier === "S" || deal.tier === "A") && !isExpired(deal);
    case "expiring": return deal.expiresAt && !isExpired(deal) &&
      new Date(deal.expiresAt).getTime() - now <= 7 * 86400000;
    case "permanent": return deal.permanent && !isExpired(deal);
    case "claimed": return claimed.has(deal.id);
    case "favorites": return favorites.has(deal.id);
    default: return true;
  }
}
function countdownText(deal) {
  if (!deal.expiresAt) return deal.permanent ? "长期免费" : "无公布截止日";
  const ms = new Date(deal.expiresAt).getTime() - Date.now();
  if (ms <= 0) return "已截止";
  const hours = Math.floor(ms / 3600000);
  if (hours < 24) return `剩余 ${hours} 小时 ${Math.floor(ms % 3600000 / 60000)} 分`;
  return `剩余 ${Math.floor(hours / 24)} 天 ${hours % 24} 小时`;
}
function esc(text) {
  return String(text ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function riskTags(deal) {
  return Object.entries(RISK_LABEL).map(([key, label]) => {
    const value = deal.risks?.[key] ?? "unknown";
    if (value === "yes") return `<span class="tag warn">${key === "newUserOnly" ? label : "需" + label}</span>`;
    if (value === "unknown") return `<span class="tag">${label}待确认</span>`;
    return `<span class="tag ok">免${label}</span>`;
  }).join("");
}
function cardHtml(deal) {
  const verified = deal.verificationStatus === "verified";
  const link = verified ? deal.claimUrl : (deal.sourceUrl || deal.claimUrl);
  const linkText = verified ? "官方领取" : "查看来源";
  const deadline = deal.expiresAt
    ? new Date(deal.expiresAt).toLocaleString("zh-CN", { hour12: false }) : "—";
  return `<article class="card${isExpired(deal) ? " expired" : ""}">
    <div class="card-head">
      <div class="logo" aria-hidden="true">${esc((deal.product || "?").trim().charAt(0).toUpperCase())}</div>
      <h2>${esc(deal.product)}</h2>
      <span class="tier tier-${esc(deal.tier)}">${esc(deal.tier)}级</span>
    </div>
    <p class="benefit">${esc(deal.benefit)}</p>
    <p class="meta">原价：${esc(deal.originalPrice || "—")} · 分类：${esc(CATEGORY_LABEL[deal.category] || deal.category)}<br>
    条件：${esc(deal.conditions || "—")}<br>
    截止：${esc(deadline)} · <span class="countdown">${esc(countdownText(deal))}</span><br>
    核实：${verified ? "已核实官方页" : "未核实，请以来源页为准"}${deal.sample ? " · 示例数据" : ""}</p>
    <div class="tags">${riskTags(deal)}</div>
    <div class="actions">
      <a class="claim" href="${esc(link)}" target="_blank" rel="noopener noreferrer">${linkText}</a>
      <button data-action="favorite" data-id="${esc(deal.id)}" aria-pressed="${favorites.has(deal.id)}">${favorites.has(deal.id) ? "已收藏" : "收藏"}</button>
      <button data-action="claim" data-id="${esc(deal.id)}" aria-pressed="${claimed.has(deal.id)}">${claimed.has(deal.id) ? "已领取" : "标记已领取"}</button>
    </div>
  </article>`;
}
function renderSections() {
  document.getElementById("sections").innerHTML = SECTIONS.map(s =>
    `<button data-section="${s.key}" class="${s.key === activeSection ? "active" : ""}">${s.label}</button>`).join("");
}
function render() {
  renderSections();
  const query = document.getElementById("search").value.trim().toLowerCase();
  const category = document.getElementById("category").value;
  const tier = document.getElementById("tier").value;
  const visible = deals
    .filter(d => inSection(d, activeSection))
    .filter(d => !category || d.category === category)
    .filter(d => !tier || d.tier === tier)
    .filter(d => !query || `${d.product} ${d.benefit}`.toLowerCase().includes(query))
    .sort((a, b) => (TIER_RANK[a.tier] - TIER_RANK[b.tier]) ||
      String(a.expiresAt || "9999").localeCompare(String(b.expiresAt || "9999")));
  document.getElementById("cards").innerHTML = visible.map(cardHtml).join("");
  document.getElementById("empty").hidden = visible.length > 0;
  document.getElementById("status").textContent =
    `共 ${deals.length} 条收录 · 当前专区 ${visible.length} 条 · 已领取 ${claimed.size} · 收藏 ${favorites.size}`;
}

document.getElementById("sections").addEventListener("click", event => {
  const button = event.target.closest("[data-section]");
  if (button) { activeSection = button.dataset.section; render(); }
});
document.getElementById("cards").addEventListener("click", event => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const set = button.dataset.action === "favorite" ? favorites : claimed;
  const key = button.dataset.action === "favorite" ? "yangmao:favorites" : "yangmao:claimed";
  set.has(button.dataset.id) ? set.delete(button.dataset.id) : set.add(button.dataset.id);
  store.save(key, set);
  render();
});
for (const id of ["search", "category", "tier"]) {
  document.getElementById(id).addEventListener("input", render);
}
setInterval(render, 60000);

fetch("data/deals.json")
  .then(response => { if (!response.ok) throw new Error(response.status); return response.json(); })
  .then(data => { deals = Array.isArray(data) ? data : (data.deals || []); })
  .catch(() => { deals = FALLBACK; })
  .finally(render);
