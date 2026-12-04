const list = document.getElementById("list");
const meta = document.getElementById("meta");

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

function matchRow(m) {
  const row = el("li", "match");
  const teams = el("div", "teams");
  teams.append(
    el("span", "team zh", `${m.home.zh} vs ${m.away.zh}`),
    el("span", "team en", `${m.home.en} vs ${m.away.en}`)
  );
  const time = el("div", "time");
  time.append(el("span", "kickoff", fmt.format(new Date(m.kickoff))), el("span", "tz", "北京时间"));
  row.append(teams, time);
  return row;
}

function leagueSection(nameEn, nameZh, items) {
  const section = el("section", "league");
  const head = el("h2");
  head.append(el("span", null, nameZh === nameEn ? nameEn : nameZh));
  if (nameZh !== nameEn) head.append(el("small", null, nameEn));
  const ul = el("ul", "matches");
  items.forEach((m) => ul.append(matchRow(m)));
  section.append(head, ul);
  return section;
}

async function load() {
  try {
    const res = await fetch(`data/matches.json?v=${Date.now()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const matches = data.matches || [];
    meta.textContent = data.updatedAt
      ? `共 ${matches.length} 场 · 更新于 ${fmt.format(new Date(data.updatedAt))}（北京时间）`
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
    for (const [nameEn, items] of groups) {
      list.append(leagueSection(nameEn, items[0].league.zh, items));
    }
  } catch (err) {
    meta.textContent = "加载失败";
    list.append(el("p", "empty", `数据加载失败：${err.message}`));
  }
}

load();
