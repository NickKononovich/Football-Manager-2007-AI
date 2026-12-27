"use strict";
// Вкладка «Состав» (пользователь 20.12.2026 → как экран состава в игре): одна таблица наших игроков,
// клик — все атрибуты; ниже «Юниоры под наблюдением» (engine/prospects_watch.py). Данные: /api/squad, /api/prospects.

const SQ = { data: null, pros: null, filter: "основа", sort: null, open: null };
const SQ_WHERE = [["основа", "Основа"], ["дубль", "Дубль"], ["аренда", "В аренде"], ["все", "Все"]];
const GK_KEYS = ["AerialAbility", "CommandOfArea", "Communication", "Handling", "Kicking", "OneOnOnes", "Reflexes", "RushingOut", "Throwing"];
const ATTR_RU = {
  Corners: "Угловые", Crossing: "Навесы", Dribbling: "Дриблинг", Finishing: "Завершение", FirstTouch: "Первое касание", FreeKicks: "Штрафные",
  Heading: "Игра головой", LongShots: "Дальние удары", LongThrows: "Дальние вбросы", Marking: "Опека", Passing: "Пас", PenaltyTaking: "Пенальти",
  Tackling: "Отбор", Technique: "Техника", AerialAbility: "Игра на выходах", CommandOfArea: "Контроль штрафной", Communication: "Коммуникация",
  Eccentricity: "Эксцентричность", Handling: "Игра руками", Kicking: "Удар ногой", OneOnOnes: "Один на один", Reflexes: "Реакция",
  RushingOut: "Выход из ворот", TendencyToPunch: "Отбивает кулаками", Throwing: "Ввод рукой", Aggression: "Агрессивность", Anticipation: "Предвидение",
  Bravery: "Смелость", Composure: "Хладнокровие", Concentration: "Концентрация", Creativity: "Видение поля", Decisions: "Решения",
  Determination: "Решительность", Flair: "Импровизация", Influence: "Лидерство", OffTheBall: "Игра без мяча", Positioning: "Выбор позиции",
  Teamwork: "Командная игра", WorkRate: "Трудолюбие", Acceleration: "Ускорение", Agility: "Ловкость", Balance: "Равновесие", Jumping: "Прыгучесть",
  NaturalFitness: "Природная форма", Pace: "Скорость", Stamina: "Выносливость", Strength: "Сила",
  LeftFoot: "Левая нога", RightFoot: "Правая нога", Dirtiness: "Грубость", Consistency: "Стабильность", ImportantMatches: "Важные матчи",
  InjuryProneness: "Склонность к травмам", Versatility: "Универсальность",
};
// карта позиций как в игре: сверху атака
const POS_MAP = [[null, "FC", null], ["AML", "AMC", "AMR"], ["ML", "MC", "MR"], [null, "DMC", null], ["DL", "DC", "DR"], [null, "GK", null]];

const sqAvg = (p, keys) => {
  const v = keys.map((k) => (p.attrs || {})[k]).filter((x) => x > 0 && x <= 20);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
};
const isGK = (p) => p.best_role === "GK";
function sqEta(d) {
  const t = SQ.today ? new Date(SQ.today) : null, e = new Date(d);
  const m = t ? Math.max(1, Math.round((e - t) / (30.44 * 864e5))) : null;
  return h("span", {}, m != null ? (m >= 12 ? `≈${(m / 12).toFixed(1).replace(".", ",")} г.` : `≈${m} мес.`) : "", h("div", { class: "muted" }, fmtDate(d)));
}

function sqGroups(p) {
  return {
    tech: isGK(p) ? sqAvg(p, GK_KEYS) : sqAvg(p, GROUPS["Технические"]),
    ment: sqAvg(p, GROUPS["Ментальные"]),
    phys: sqAvg(p, GROUPS["Физические"]),
  };
}
const ch = (p, k) => (p.character || {})[k];
const lvlColor = (v, hi = 15, lo = 7) => v == null ? "inherit" : v >= hi ? "var(--good-text)" : v <= lo ? "var(--critical)" : "inherit";
function cellColor(v) {
  if (v == null || v <= 1) return "var(--surface-2)";
  if (v >= 18) return "#0a8a1e";
  if (v >= 15) return "#5cb85c";
  if (v >= 11) return "#e2b93b";
  if (v >= 6) return "#e98b4a";
  return "#c9c9c9";
}
function posMap(p, big) {
  const c = p.cells || {};
  const w = big ? 26 : 9, hgt = big ? 18 : 4, gap = big ? 3 : 1;
  const W = 3 * w + 2 * gap, H = 6 * hgt + 5 * gap;
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: big ? W * 1.6 : W * 1.2, height: big ? H * 1.6 : H * 1.2, role: "img",
    "aria-label": "Оценки позиций: " + Object.entries(c).map(([k, v]) => `${k} ${v}`).join(", ") });
  POS_MAP.forEach((row, i) => row.forEach((k, j) => {
    if (!k) return;
    const x = j * (w + gap), y = i * (hgt + gap), v = c[k];
    const r = svgEl("rect", { x, y, width: w, height: hgt, rx: 1.2, fill: cellColor(v) });
    r.append(svgEl("title", {}, `${k}: ${v ?? "—"} из 20`));
    svg.append(r);
    if (big) svg.append(svgEl("text", { x: x + w / 2, y: y + hgt / 2 + 3.5, "text-anchor": "middle", "font-size": 8, style: `fill:${v >= 11 ? "#fff" : "var(--text-primary)"}` }, `${k} ${v ?? ""}`));
  }));
  return svg;
}
const MORALE = [[19, "отличная"], [16, "очень хорошая"], [13, "хорошая"], [10, "нормальная"], [5, "плохая"], [0, "очень плохая"]];
const moraleWord = (m) => m == null ? "—" : MORALE.find(([t]) => m >= t)[1];
function condCell(v) {
  if (v == null) return h("td", { class: "r" }, "—");
  const col = v >= 90 ? "var(--good)" : v >= 75 ? "var(--warning)" : "var(--critical)";
  return h("td", { class: "r", title: `силы ${v.toFixed(0)} %` }, h("div", { class: "cond" }, h("div", { class: "bar" }, h("span", { style: `width:${Math.min(100, v)}%;background:${col}` })), `${v.toFixed(0)}%`));
}
const num = (v, d = 1) => v == null ? "—" : Number(v).toFixed(d).replace(".", ",");
const ym = (s) => s ? `${s.slice(5, 7)}.${s.slice(0, 4)}` : "—";

// колонки: [ключ, заголовок, подсказка, значение для сортировки, ячейка]
function sqColumns(d) {
  const slotOf = {};
  (d.xi || []).forEach((n, i) => { slotOf[n] = (d.slots || [])[i]; });
  (d.subs || []).forEach((n) => { slotOf[n] = slotOf[n] || "запас"; });
  return [
    ["name", "Игрок", null, (p) => p.name, (p) => h("td", {}, (SQ.open === p.name ? "▾ " : "▸ ") + p.name,
      slotOf[p.name] ? [" ", h("span", { class: "chip", title: slotOf[p.name] === "запас" ? "в заявке запасным" : "в стартовом составе" }, slotOf[p.name] === "запас" ? "запас" : "XI " + slotOf[p.name])] : null,
      p.where === "аренда" ? [" ", h("span", { class: "chip" }, "аренда" + (p.loan_club ? ": " + p.loan_club : ""))] : null,
      p.injured ? [" ", h("span", { class: "chip", style: "color:var(--critical)", title: p.injury || "травма" }, "травма" + (p.out_until ? " до " + fmtDate(p.out_until) : ""))] : null)],
    ["age", "Возр", null, (p) => p.age, (p) => h("td", { class: "r" }, p.age ?? "—")],
    ["nation", "Страна", null, (p) => p.nation || "", (p) => h("td", { class: "muted" }, p.nation || "—")],
    ["positions", "Позиции", null, (p) => p.positions || "", (p) => h("td", { class: "muted" }, p.positions || p.best_role || "—")],
    ["ca", "CA", "текущее умение (1..200)", (p) => p.ca, (p) => h("td", { class: "r" }, p.ca ?? "—")],
    ["pa", "PA", "потолок (1..200)", (p) => p.pa, (p) => h("td", { class: "r" }, p.pa ?? "—")],
    // 23.12.2026 (пользователь)
    ["growth", "Рост", "прирост CA в месяц: по факту за полгода или по модели (молодым, без истории); и CA через год", (p) => p.growth_per_month ?? -99,
      (p) => h("td", { class: "r", title: p.growth_basis || "", style: `color:${p.growth_per_month > 1 ? "var(--good,#2e7d32)" : p.growth_per_month > 0.3 ? "inherit" : "var(--muted,#999)"}` },
        p.growth_per_month != null ? (p.growth_per_month >= 0 ? "+" : "") + num(p.growth_per_month) + "/мес" : "—",
        p.ca_in_1y != null ? h("div", { class: "muted" }, `через год ${p.ca_in_1y}`) : null)],
    ["eta", "До основы", "когда догонит основного на своём месте при нынешнем темпе (место, где он ближе всего к основе)", (p) => p.eta || (p.gap_to_starter != null ? "9999" : "99999"),
      (p) => h("td", { title: p.eta_why || "" }, p.eta && p.eta <= (SQ.today || "") ? h("b", {}, p.eta_why && p.eta_why.startsWith("основной") ? "основной" : "уже") :
        p.eta ? sqEta(p.eta) : (p.eta_why ? (/^(потолка|не растёт|не успеет)/.test(p.eta_why) ? h("span", { style: "color:var(--bad,#c62828)" }, p.eta_why.startsWith("не растёт") ? "не растёт" : "не дорастёт",
          h("div", { class: "muted" }, p.plan ? p.plan.split(":")[0] : "держим под квоту или уйдёт")) : h("span", { class: "muted" }, "—")) : "—"),
        p.role ? h("div", { class: "muted" }, `${p.role}: ${p.gap_to_starter > 0 ? "−" + num(p.gap_to_starter) : "≥"} до ${(p.starter || "").split(" ").slice(-1)[0]}`) : null)],
    ["best", "Роль", "лучшая роль и сила в ней (1..20: CA × знание позиции + навыки роли)", (p) => p.best ?? -1,
      (p) => h("td", {}, p.best_role || "—", p.best != null ? h("b", {}, " " + num(p.best)) : null)],
    ["condition", "Силы", "физическое состояние", (p) => p.condition ?? -1, (p) => condCell(p.condition)],
    ["morale", "Мораль", "1..20", (p) => p.morale ?? -1, (p) => h("td", { title: p.morale != null ? `${p.morale} из 20` : "", style: `color:${lvlColor(p.morale, 15, 8)}` }, moraleWord(p.morale))],
    ["contract", "Контракт", "до какого месяца и зарплата в месяц", (p) => p.contract_end || "", (p) => h("td", { class: "muted", title: p.contract_kind || "" },
      p.contract_end ? `до ${ym(p.contract_end)}` : "—", p.wage != null ? h("div", {}, money(p.wage) + "/мес") : null)],
    ["tech", "Тех", "среднее технических; у вратаря — вратарских (с пометкой «вр»)", (p) => sqGroups(p).tech ?? -1,
      (p) => { const v = sqGroups(p).tech; return h("td", { class: "r", style: `color:${lvlColor(v, 14, 8)}` }, num(v), isGK(p) && v != null ? h("span", { class: "muted" }, " вр") : null); }],
    ["ment", "Мен", "среднее ментальных", (p) => sqGroups(p).ment ?? -1, (p) => { const v = sqGroups(p).ment; return h("td", { class: "r", style: `color:${lvlColor(v, 14, 8)}` }, num(v)); }],
    ["phys", "Физ", "среднее физических", (p) => sqGroups(p).phys ?? -1, (p) => { const v = sqGroups(p).phys; return h("td", { class: "r", style: `color:${lvlColor(v, 14, 8)}` }, num(v)); }],
    ["prof", "Проф", "профессионализм (скрытый, 1..20): +1 ≈ +0,05 уровня в год", (p) => ch(p, "профессионализм") ?? -1,
      (p) => h("td", { class: "r", style: `color:${lvlColor(ch(p, "профессионализм"))}` }, ch(p, "профессионализм") ?? "—")],
    ["amb", "Чест", "честолюбие (скрытое, 1..20)", (p) => ch(p, "честолюбие") ?? -1,
      (p) => h("td", { class: "r", style: `color:${lvlColor(ch(p, "честолюбие"))}` }, ch(p, "честолюбие") ?? "—")],
    ["map", "Места", "карта позиций как в игре: зелёный — родная (18–20) и хорошо знакомая, жёлтый — знакомая, серый — чужая", null,
      (p) => h("td", {}, p.cells ? posMap(p, false) : "—")],
  ];
}

function sqDetail(p, ncol) {
  const full = !!(SNAP && SNAP.state && (SNAP.state.modes || {}).info === "full");
  const grp = Object.entries(GROUPS).filter(([g]) => g !== "Вратарские" || isGK(p));
  if (isGK(p)) grp.unshift(grp.pop());
  const list = (pairs) => h("table", {}, h("tbody", {}, pairs.map(([k, v]) => h("tr", {}, h("td", {}, ATTR_RU[k] || k), attrCell(v)))));
  const top = Object.entries(p.scores_ca || {}).sort((a, b) => b[1] - a[1]).slice(0, 4);
  const se = p.season || {};
  const box = h("div", { class: "sq-detail" },
    p.attrs ? grp.map(([g, keys]) => h("div", {}, h("b", {}, g), list(keys.map((k) => [k, p.attrs[k]])))) : h("div", { class: "muted" }, "Атрибуты появятся, когда прогон запишет карточку состава (data/squad_view.json)."),
    h("div", {},
      h("b", {}, "Позиции"), h("div", { style: "margin:4px 0 8px" }, p.cells ? posMap(p, true) : "—"),
      top.length ? h("div", { class: "muted" }, "Сила по ролям: " + top.map(([r, v]) => `${r} ${num(v)}`).join(", ")) : null,
      h("div", { class: "muted" }, `Сезон: ${(se.starts || 0) + (se.subs || 0)} игр (${se.subs || 0} выходов на замену), голов ${se.goals ?? 0}` + (se.avg_rating ? `, средняя ${num(se.avg_rating, 2)}` : "")),
      p.sharp != null ? h("div", { class: "muted" }, `Игровая практика ${p.sharp.toFixed(0)} %`) : null,
      p.plan ? h("div", { class: "muted" }, "План состава: " + p.plan) : null),
    p.character && Object.keys(p.character).length ? h("div", {}, h("b", {}, "Характер (скрытый)"), list(Object.entries(p.character))) : null,
    full && p.hidden ? h("div", {}, h("b", {}, "Скрытые"), list(Object.entries(p.hidden))) : null);
  return h("tr", { class: "sq-open" }, h("td", { colspan: ncol }, box));
}

function renderSquadTable() {
  const d = SQ.data;
  if (!d || !(d.players || []).length) { put("squad", h("div", { class: "empty" }, "Нет данных: прогон ещё не записал состав.")); return; }
  SQ.today = d.date;
  const cols = sqColumns(d);
  const count = (w) => w === "все" ? d.players.length : d.players.filter((p) => p.where === w).length;
  let rows = d.players.filter((p) => SQ.filter === "все" || p.where === SQ.filter);
  const sortCol = SQ.sort && cols.find((c) => c[0] === SQ.sort.key);
  if (sortCol) {
    const f = sortCol[3], dir = SQ.sort.dir;
    rows = rows.slice().sort((a, b) => { const x = f(a), y = f(b); return (x > y ? 1 : x < y ? -1 : 0) * dir; });
  } else {
    const order = Object.fromEntries((d.xi || []).map((n, i) => [n, i]));
    (d.subs || []).forEach((n, i) => { order[n] = 20 + i; });
    rows = rows.slice().sort((a, b) => (order[a.name] ?? 99) - (order[b.name] ?? 99) || (b.best ?? 0) - (a.best ?? 0));
  }
  const bar = h("div", { class: "filters", role: "tablist", "aria-label": "Какие игроки" }, SQ_WHERE.map(([k, t]) =>
    h("button", { type: "button", role: "tab", "aria-selected": SQ.filter === k ? "true" : "false", onclick: () => { SQ.filter = k; renderSquadTable(); } }, `${t} · ${count(k)}`)));
  const head = h("tr", {}, cols.map(([k, t, tip, f]) => h("th", {
    class: ["age", "ca", "pa", "tech", "ment", "phys", "prof", "amb", "condition"].includes(k) ? "r" : null, title: tip,
    style: f ? "cursor:pointer;white-space:nowrap" : "white-space:nowrap",
    onclick: f ? () => { SQ.sort = SQ.sort && SQ.sort.key === k ? (SQ.sort.dir === -1 ? { key: k, dir: 1 } : null) : { key: k, dir: -1 }; renderSquadTable(); } : null,
  }, t, SQ.sort && SQ.sort.key === k ? (SQ.sort.dir === -1 ? " ▼" : " ▲") : "")));
  const body = [];
  for (const p of rows) {
    body.push(h("tr", { class: "clickable", onclick: () => { SQ.open = SQ.open === p.name ? null : p.name; renderSquadTable(); } }, cols.map((c) => c[4](p))));
    if (SQ.open === p.name) body.push(sqDetail(p, cols.length));
  }
  $("squad-hint").textContent = `Наши игроки на ${fmtDate(d.date)}: основа, дубль и отданные в аренду. Клик по строке — все атрибуты, характер и карта позиций; ` +
    `клик по заголовку — сортировка. XI и «запас» — выбор скрипта на ближайший матч.` + (d.view_date ? "" : " Дубль пока без атрибутов: их запишет прогон (карточка состава).");
  put("squad", bar, h("div", { class: "mv-scroll" }, h("table", { class: "keep sq-table" }, h("thead", {}, head), h("tbody", {}, body))));
}

const READY_STYLE = { "основа": "var(--good)", "скамейка": "var(--series-1)", "кубок/товарищеские": "var(--warning)", "пока рано": "var(--axis)" };
function spark(hist) {
  const pts = (hist || []).slice(-12);
  if (pts.length < 2) return null;
  const v = pts.map((x) => x[1]), lo = Math.min(...v), hi = Math.max(...v), k = hi > lo ? 15 / (hi - lo) : 0;
  const svg = svgEl("svg", { class: "mv-spark", viewBox: "0 0 60 17", role: "img", "aria-label": `CA: ${pts.map((x) => x[1]).join(" → ")}` },
    svgEl("polyline", { points: pts.map((x, i) => `${(i * 60) / (pts.length - 1)},${16 - (x[1] - lo) * k}`).join(" ") }));
  svg.append(svgEl("title", {}, pts.map((x) => `${fmtDate(x[0])}: ${x[1]}`).join("\n")));
  return svg;
}
// 23.12.2026 (пользователь): блок строится из карточки состава (prospects_watch.outlook) по всем странам — не только
// граждане Беларуси; ушедшие не показываем. Правило: ниже основного на своём месте и потолок выше, сортировка по потолку, первые PR_TOP
const PR_TOP = 10;
function renderProspects() {
  const d = SQ.data;
  if (!d || !(d.players || []).length) { put("prospects", h("div", { class: "empty" }, "Нет данных состава.")); return; }
  const rows = d.players.filter((p) => p.gap_to_starter > 0 && p.pa > p.ca && p.eta)
    .sort((a, b) => b.pa - a.pa || a.gap_to_starter - b.gap_to_starter).slice(0, PR_TOP);
  $("prospects-hint").textContent = `Игроки, которые сейчас слабее основного на своём месте, но дорастут до него (потолок позволяет), — ` +
    `с самым высоким потолком, первые ${PR_TOP}. Срок — когда догонит основного при нынешнем темпе роста. На ${fmtDate(d.date)}.`;
  if (!rows.length) { put("prospects", h("div", { class: "empty" }, "Таких сейчас нет: все, кто ниже основы, до неё не дорастут.")); return; }
  const tr = (x) => h("tr", {},
    h("td", {}, h("b", {}, x.name), h("div", { class: "muted" }, x.nation || "")),
    h("td", { class: "r" }, x.age ?? "—"),
    h("td", {}, x.where + (x.loan_club ? ": " + x.loan_club : "")),
    h("td", { class: "r" }, `${x.ca} / ${x.pa}`, x.ca_in_1y != null ? h("div", { class: "muted" }, `через год ≈${x.ca_in_1y}`) : null),
    h("td", {}, spark(x.ca_history), h("div", { class: "muted", title: x.growth_basis || "" }, x.growth_per_month != null ? `${x.growth_per_month >= 0 ? "+" : "−"}${num(Math.abs(x.growth_per_month))} в мес.` : "—")),
    h("td", {}, h("b", {}, `${x.role} ${num(x.role_strength)}`), h("div", { class: "muted" }, `основной ${(x.starter || "").split(" ").slice(-1)[0]} ${num(x.starter_strength)}, отстаёт ${num(x.gap_to_starter)}`)),
    h("td", {}, x.eta ? sqEta(x.eta) : "—", h("div", { class: "muted" }, x.eta_why || "")));
  put("prospects", h("table", { class: "tbl" },
    h("thead", {}, h("tr", {}, [["Игрок"], ["Возр", "r"], ["Где"], ["CA / PA", "r"], ["Рост"], ["Место: сила"], ["Догонит основного"]].map(([t, c]) => h("th", { class: c }, t)))),
    h("tbody", {}, rows.map(tr))));
}

let sqShown = "", prShown = "";
async function squadPoll() {
  try {
    const d = await (await fetch("/api/squad")).json(), k = JSON.stringify(d);
    if (k !== sqShown) { sqShown = k; SQ.data = d; renderSquadTable(); renderProspects(); }
    const r = await (await fetch("/api/prospects")).json(), rk = JSON.stringify(r);
    if (rk !== prShown) { prShown = rk; SQ.pros = r; renderProspects(); }
  } catch (e) { /* сервер перезапускается */ }
  setTimeout(squadPoll, 15000);
}
squadPoll();

// «Подробности» помнят, открыты ли
(function () {
  const d = document.getElementById("squad-more");
  if (!d) return;
  try { d.open = localStorage.getItem("squad-more") === "1"; } catch (e) { /* без памяти */ }
  d.addEventListener("toggle", () => { try { localStorage.setItem("squad-more", d.open ? "1" : "0"); } catch (e) { /* без памяти */ } });
})();
