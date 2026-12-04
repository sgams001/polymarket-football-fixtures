const list = document.getElementById("list");
const meta = document.getElementById("meta");
const expandAll = document.getElementById("expand-all");
const collapseAll = document.getElementById("collapse-all");
const STORAGE_KEY = "open-leagues";

const fmt = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  weekday: "short",
  hour12: false,
});

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function readOpen() {
  try {
    return new Set(JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]"));
  } catch {
    return new Set();
  }
}

function saveOpen(set) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...set]));
  } catch {
    /* storage unavailable */
  }
}

const SIGNAL_LABELS = { strict: "4+ 强", core: "4+ 核心", watch: "4+ 观察" };

function matchKey(m) {
  return `${m.kickoff}|${m.league.en}|${m.home.en}|${m.away.en}`;
}

function signalBadge(sig) {
  const a = el("a", `sig sig-${sig.tier}`, SIGNAL_LABELS[sig.tier] || "4+");
  a.href = sig.link || "#";
  a.target = "_blank";
  a.rel = "noopener";
  const parts = [];
  if (sig.market_p4p != null) parts.push(`市场P4+ ${Math.round(sig.market_p4p * 100)}%`);
  if (sig.xg_total != null) parts.push(`xG ${Number(sig.xg_total).toFixed(2)}`);
  a.title = [...parts, "TTG4 信号"].join(" · ");
  return a;
}

function matchRow(m, signals) {
  const row = el("li", "match");
  const teams = el("div", "teams");
  teams.append(
    el("span", "team zh", `${m.home.zh} vs ${m.away.zh}`),
    el("span", "team en", `${m.home.en} vs ${m.away.en}`)
  );
  const time = el("div", "time");
  time.append(el("span", "kickoff", fmt.format(new Date(m.kickoff))), el("span", "tz", "北京时间"));
  const sig = signals && signals[matchKey(m)];
  if (sig) row.append(teams, signalBadge(sig), time);
  else row.append(teams, time);
  return row;
}

function leagueSection(nameEn, nameZh, items, openSet, signals) {
  const details = el("details", "league");
  details.dataset.league = nameEn;
  details.open = openSet.has(nameEn);

  const summary = el("summary");
  const title = el("span", "league-title");
  title.append(el("span", "name-zh", nameZh === nameEn ? nameEn : nameZh));
  if (nameZh !== nameEn) title.append(el("small", "name-en", nameEn));
  summary.append(title, el("span", "count", `${items.length} 场`));

  const ul = el("ul", "matches");
  items.forEach((m) => ul.append(matchRow(m, signals)));
  details.append(summary, ul);

  details.addEventListener("toggle", () => {
    const set = readOpen();
    if (details.open) set.add(nameEn);
    else set.delete(nameEn);
    saveOpen(set);
  });
  return details;
}

async function load() {
  try {
    const res = await fetch(`data/matches.json?v=${Date.now()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const matches = data.matches || [];
    const sigRes = await fetch(`data/signals.json?v=${Date.now()}`).catch(() => null);
    const signals = (sigRes && sigRes.ok ? (await sigRes.json()).signals : null) || {};
    const sigCount = Object.keys(signals).length;
    meta.textContent = data.updatedAt
      ? `共 ${matches.length} 场${sigCount ? ` · TTG4 信号 ${sigCount} 场` : ""} · 更新于 ${fmt.format(new Date(data.updatedAt))}（北京时间）`
      : "暂无数据";

    if (!matches.length) {
      list.append(el("p", "empty", "暂时没有抓取到比赛，稍后再试。"));
      return;
    }

    const groups = new Map();
    for (const m of matches) {
      if (!groups.has(m.league.en)) groups.set(m.league.en, []);
      groups.get(m.league.en).push(m);
    }
    const openSet = readOpen();
    for (const [nameEn, items] of groups) {
      list.append(leagueSection(nameEn, items[0].league.zh, items, openSet, signals));
    }
  } catch (err) {
    meta.textContent = "加载失败";
    list.append(el("p", "empty", `数据加载失败：${err.message}`));
  }
}

function setAll(open) {
  const set = open ? new Set() : readOpen();
  list.querySelectorAll("details.league").forEach((node) => {
    node.open = open;
    if (open) set.add(node.dataset.league);
    else set.delete(node.dataset.league);
  });
  saveOpen(set);
}

if (expandAll) expandAll.addEventListener("click", () => setAll(true));
if (collapseAll) collapseAll.addEventListener("click", () => setAll(false));

load();
