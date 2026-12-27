"use strict";
// Пульт мода FM2007. Без зависимостей. Данные: /api/snapshot и поток /api/stream.

let SNAP = null;
let FILTER = "all";
let TABLE_OPEN = {};

// ---------- утилиты ----------
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const $ = (id) => document.getElementById(id);
function put(id, ...nodes) { const el = $(id); el.replaceChildren(...nodes.flat().filter(Boolean)); }
function money(n) {
  if (n == null) return "—";
  const a = Math.abs(n);
  const s = a >= 1e6 ? (a / 1e6).toFixed(2) + "M" : a >= 1e3 ? (a / 1e3).toFixed(a >= 1e5 ? 0 : 1) + "K" : String(a);
  return (n < 0 ? "−$" : "$") + s;
}
function fmtDate(s) {
  if (!s) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  return m ? `${m[3]}.${m[2]}.${m[1]}` : s;
}
function timeOf(ts) { return ts ? ts.slice(11, 19) : ""; }
const STATUS = {
  good: { dot: "good", icon: "●" }, warning: { dot: "warning", icon: "▲" },
  critical: { dot: "critical", icon: "■" }, idle: { dot: "idle", icon: "○" },
};
function statusBadge(kind, label) {
  return h("span", { class: "badge" }, h("span", { class: "dot " + STATUS[kind].dot }), label);
}

// ---------- шапка ----------
function renderHeader(st) {
  $("demo-flag").hidden = !st.demo;
  const c = st.connections || {};
  const pill = (name, x) => {
    const ok = x && x.ok;
    return h("span", { class: "pill", title: (x && x.detail) || "нет данных" },
      h("span", { class: "dot " + (ok ? "good" : "idle") }), name + ": " + (ok ? "есть" : "нет"),
      x && x.detail ? h("span", { class: "muted" }, " · " + x.detail) : null);
  };
  put("pills", pill("Игра", c.game), pill("fmhook", c.hook), pill("Движок", c.engine));
  const m = st.modes || {};
  const info = { fair: "честный", full: "полный" }[m.info] || "—";
  const dec = { show: "только показать", approve: "ждать одобрения", auto: "авто" }[m.decisions] || "—";
  put("modes",
    h("span", { class: "mode" }, "Информация: ", h("b", {}, info)),
    h("span", { class: "mode" }, "Решения: ", h("b", {}, dec)));
  const g = st.game || {};
  $("subtitle").textContent = g.league ? `${g.league} · сезон ${g.season || ""}` : "FM2007 · детерминированный менеджер";
}

// ---------- плитки ----------
function tile(label, value, sub) {
  return h("div", { class: "tile" }, h("div", { class: "label" }, label), h("div", { class: "value" }, value), sub ? h("div", { class: "sub" }, sub) : null);
}
// ---------- матч ----------
const EV_ICON = { goal: "⚽", chance: "◎", yellow: "▮", red: "▮", sub: "⇄", injury: "✚" };
function renderMatch(st) {
  const m = st.match;
  if (!m) {
    const n = st.next_match;
    put("match", h("div", { class: "empty" }, "Сейчас матча нет.",
      n ? h("div", {}, `Следующий: ${n.opponent} (${n.venue}), ${fmtDate(n.date)} · ${n.comp}`) : null));
    return;
  }
  const s = m.stats || {};
  const statRow = (name, pair, pct) => {
    if (!pair) return null;
    const a = Number(pair[0]) || 0, b = Number(pair[1]) || 0, tot = a + b || 1;
    return h("div", { class: "statrow" },
      h("div", { class: "name" }, name),
      h("span", { class: "v" }, a + (pct ? "%" : "")),
      h("div", { class: "dualbar", role: "img", "aria-label": `${name}: мы ${a}, соперник ${b}` },
        h("span", { class: "h", style: `width:${(a / tot) * 100}%` }), h("span", { class: "a", style: `width:${(b / tot) * 100}%` })),
      h("span", { class: "v r" }, b + (pct ? "%" : "")));
  };
  const condColor = (c) => (c < 50 ? "var(--critical)" : c < 65 ? "var(--warning)" : "var(--good)");
  const players = (m.players || []).filter((p) => p.side !== "away");
  put("match",
    h("div", { class: "score" },
      h("div", { class: "team" }, m.home),
      h("div", {}, h("div", { class: "goals" }, `${m.score[0]} : ${m.score[1]}`),
        h("div", { class: "minute" }, `${m.minute}' · ${m.phase || ""}`)),
      h("div", { class: "team away" }, m.away)),
    m.tactic ? h("div", { class: "tactic" }, `Тактика: ${m.tactic.name} · ${m.tactic.mentality}, темп ${m.tactic.tempo}, ширина ${m.tactic.width}`) : null,
    h("div", { class: "match-cols" },
      h("div", {},
        h("div", { class: "legend" }, h("span", {}, h("span", { class: "sw", style: "background:var(--series-1)" }), m.home),
          h("span", {}, h("span", { class: "sw", style: "background:var(--series-2)" }), m.away)),
        statRow("Владение", s.possession, true), statRow("Удары", s.shots), statRow("В створ", s.on_target),
        statRow("Моменты", s.chances), statRow("Угловые", s.corners), statRow("Верховые выиграно", s.aerials_won_pct, true),
        h("h3", { style: "font-size:13px;margin:12px 0 4px" }, "События"),
        (m.events || []).length
          ? h("ul", { class: "events" }, [...m.events].reverse().map((e) =>
              h("li", {}, h("span", { class: "min" }, e.min + "'"), h("span", { title: e.type }, EV_ICON[e.type] || "·"), h("span", {}, e.text))))
          : h("div", { class: "muted" }, "Пока без событий")),
      h("div", {},
        h("table", {},
          h("thead", {}, h("tr", {}, h("th", {}, "Игрок"), h("th", {}, "Поз."), h("th", { class: "r" }, "Оценка"), h("th", {}, "Физсостояние"), h("th", {}, ""))),
          h("tbody", {}, players.map((p) => h("tr", {},
            h("td", {}, p.name), h("td", { class: "muted" }, p.pos),
            h("td", { class: "r" }, Number(p.rating).toFixed(1)),
            h("td", {}, h("div", { class: "cond", title: p.condition < 65 ? "ниже порога замены 65%" : "" },
              h("div", { class: "bar" }, h("span", { style: `width:${p.condition}%;background:${condColor(p.condition)}` })),
              h("span", { class: "num" }, p.condition + "%"), p.condition < 65 ? h("span", { "aria-label": "ниже порога" }, "▲") : null)),
            h("td", {}, p.card === "yellow" ? h("span", { class: "card-y", title: "жёлтая" }) : p.card === "red" ? h("span", { class: "card-r", title: "красная" }) : null))))))));
}

// ---------- план ----------
const PLAN_ST = { doing: ["warning", "делаю"], todo: ["idle", "в очереди"], done: ["good", "сделано"], blocked: ["critical", "ждёт"] };
function renderPlan(st) {
  const p = st.plan || (SNAP && SNAP.manager && SNAP.manager.plan);
  if (!p) { put("plan", h("div", { class: "empty" }, "Плана нет: движок ещё не запущен.")); return; }
  put("plan",
    h("div", { class: "plan-goal" }, p.goal), h("div", { class: "plan-h" }, "Горизонт: " + p.horizon),
    h("ul", { class: "plan-list" }, p.items.map((it) => {
      const [k, lbl] = PLAN_ST[it.status] || PLAN_ST.todo;
      return h("li", {}, statusBadge(k, lbl), h("div", {}, h("div", {}, it.text), it.why ? h("div", { class: "why" }, it.why) : null));
    })));
}

// ---------- журнал ----------
const TYPES = {
  plan: "План", action: "Действие", decision: "Решение", trigger: "Триггер",
  analysis: "Разбор", param_change: "Параметр", system: "Система", review: "Ваш ответ",
};
const FILTERS = [["all", "Все"], ["plan", "План"], ["action", "Действия"], ["decision", "Решения"], ["trigger", "Триггеры"],
  ["analysis", "Разборы"], ["param_change", "Параметры"], ["system", "Система"]];
function renderFilters() {
  put("filters", FILTERS.map(([k, lbl]) => h("button", {
    role: "tab", "aria-selected": String(FILTER === k), onclick: () => { FILTER = k; renderFilters(); renderFeed(SNAP); },
  }, lbl)));
}
async function review(id, verb) {
  try { await fetch(`/api/decision/${id}/${verb}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); }
  catch (e) { alert("Не удалось отправить: " + e); }
}
function renderEvent(e, reviews) {
  const head = h("div", { class: "ev-head" },
    h("span", { class: "ev-type" }, TYPES[e.type] || e.type),
    e.module ? h("span", { class: "chip" }, e.module) : null,
    e.game_date ? h("span", {}, "игра " + fmtDate(e.game_date)) : null,
    h("span", {}, timeOf(e.ts)));
  const body = [];
  if (e.type === "decision") {
    const r = reviews[e.id];
    let status = e.status;
    if (r) status = r.verdict;
    const st = { executed: ["good", "выполнено"], approved: ["good", "одобрено"], pending: ["warning", "ждёт вашего одобрения"],
      rejected: ["critical", "отклонено"], failed: ["critical", "не выполнено"] }[status] || ["idle", status || "—"];
    head.append(statusBadge(st[0], st[1]));
    // 15.12: скрипты движка пишут решения через fmapi.log как {text, detail} — показывать и их (было «undefined»)
    const act = e.action || e.text || "—", why = e.reason || e.detail;
    body.push(h("div", { class: "ev-title" }, act));
    if (why) body.push(h("div", { class: "ev-why" }, "Почему: " + why));
    if (e.alternatives && e.alternatives.length) {
      const max = Math.max(...e.alternatives.map((a) => a.score)) || 1;
      body.push(h("div", { class: "alts" }, e.alternatives.map((a) => h("div", { class: "alt" + (a.chosen ? " chosen" : "") },
        h("span", { class: "lbl" }, (a.chosen ? "✓ " : "") + a.option),
        h("div", { class: "track" }, h("span", { style: `width:${(a.score / max) * 100}%` })),
        h("span", { class: "num muted" }, String(a.score))))));
    }
    if (e.inputs) body.push(h("div", { class: "inputs" }, Object.entries(e.inputs).map(([k, v]) => h("span", { class: "chip" }, `${k}: ${v}`))));
    if (e.note) body.push(h("div", { class: "ev-why" }, e.note));
    if (status === "pending") body.push(h("div", { class: "actions" },
      h("button", { class: "ok", onclick: () => review(e.id, "approve") }, "Одобрить"),
      h("button", { onclick: () => review(e.id, "reject") }, "Отклонить")));
    return h("div", { class: "ev" + (status === "pending" ? " pending" : "") }, head, body);
  }
  if (e.type === "analysis") {
    const kind = { "невезение": "warning", "проблема": "critical", "по делу": "good" }[e.verdict] || "idle";
    head.append(statusBadge(kind, e.verdict));
    body.push(h("div", { class: "ev-title" }, e.match));
    if (e.numbers) body.push(h("div", { class: "inputs" }, Object.entries(e.numbers).map(([k, v]) =>
      h("span", { class: "chip" }, `${{ shots: "удары", on_target: "в створ", chances: "моменты", possession: "владение" }[k] || k}: ${Array.isArray(v) ? v.join("–") : v}`))));
    if (e.causes) body.push(h("ul", { class: "causes" }, e.causes.map((c) => h("li", {}, c))));
    if (e.action) body.push(h("div", { class: "ev-why" }, "Вывод: " + e.action));
    return h("div", { class: "ev" }, head, body);
  }
  if (e.type === "param_change") {
    body.push(h("div", { class: "ev-title" }, `${e.param}: ${e.from} → ${e.to}`, h("span", { class: "muted" }, `  (параметры v${e.version})`)),
      h("div", { class: "ev-why" }, "Основание: " + e.reason));
    return h("div", { class: "ev" }, head, body);
  }
  if (e.type === "trigger") {
    head.append(statusBadge(e.fired === false ? "idle" : "warning", e.fired === false ? "проверен, не сработал" : "сработал"));
    body.push(h("div", { class: "ev-title" }, e.name), h("div", { class: "ev-text" }, e.detail));
    return h("div", { class: "ev" }, head, body);
  }
  if (e.type === "review") {
    const d = ((SNAP && SNAP.events) || []).find((x) => x.id === e.decision_id);
    head.append(statusBadge(e.verdict === "approved" ? "good" : "critical", e.verdict === "approved" ? "одобрено" : "отклонено"));
    body.push(h("div", { class: "ev-text" }, d ? d.action : `решение ${e.decision_id}`));
    return h("div", { class: "ev" }, head, body);
  }
  body.push(h("div", { class: "ev-text" }, e.text || JSON.stringify(e)));
  if (e.why) body.push(h("div", { class: "ev-why" }, "Почему: " + e.why));
  if (e.detail) body.push(h("div", { class: "ev-why" }, e.detail));
  return h("div", { class: "ev" }, head, body);
}
function renderFeed(snap) {
  const evs = (snap && snap.events) || [];
  const reviews = {};
  for (const e of evs) if (e.type === "review") reviews[e.decision_id] = e;
  const shown = evs.filter((e) => FILTER === "all" || e.type === FILTER).slice().reverse();
  put("feed", shown.length ? shown.map((e) => renderEvent(e, reviews)) : h("div", { class: "empty" }, "Записей нет."));
}

// ---------- триггеры ----------
function renderTriggers(st) {
  const ts = st.triggers || [];
  const evs = (SNAP && SNAP.events) || [];
  const fired = {};
  for (const e of evs) if (e.type === "trigger" && e.fired !== false) {
    const f = (fired[e.trigger_id] = fired[e.trigger_id] || { n: 0, last: null });
    f.n++; f.last = e.ts;
  }
  if (!ts.length) { put("triggers", h("div", { class: "empty" }, "Триггеров нет: движок ещё не запущен.")); return; }
  put("triggers", h("table", { class: "trig" },
    h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Триггер"), h("th", { class: "r" }, "Сработал"))),
    h("tbody", {}, ts.map((t) => {
      const f = fired[t.id];
      return h("tr", {},
        h("td", {}, h("span", { class: "dot " + (t.enabled ? "good" : "idle"), title: t.enabled ? "включён" : "выключен" })),
        h("td", {}, h("div", {}, h("b", {}, t.name), " ", h("span", { class: "chip" }, t.module), t.enabled ? null : h("span", { class: "muted" }, " · выключен")),
          h("div", { class: "muted", style: "font-size:12px" }, "Если " + t.when + " → " + t.then)),
        h("td", { class: "r" }, f ? `${f.n} · ${timeOf(f.last)}` : "—"));
    }))));
}

// ---------- графики ----------
function lineChart(id, title, sub, pts, opt = {}) {
  const W = 420, H = 170, L = 40, R = 12, T = 10, B = 26;
  const wrap = h("div", { class: "chart" }, h("h3", {}, title), h("div", { class: "csub" }, sub));
  if (!pts || !pts.length) { wrap.append(h("div", { class: "empty" }, "Нет данных")); return wrap; }
  const ys = pts.map((p) => p.y);
  let lo = opt.min != null ? opt.min : Math.min(...ys), hi = opt.max != null ? opt.max : Math.max(...ys);
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = opt.min != null ? 0 : (hi - lo) * 0.1;
  lo -= pad; hi += opt.max != null ? 0 : pad;
  const x = (i) => L + (pts.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (pts.length - 1));
  const y = (v) => (opt.invert ? T + ((v - lo) / (hi - lo)) * (H - T - B) : H - B - ((v - lo) / (hi - lo)) * (H - T - B));
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, a) => { const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title}: ${pts.map((p) => p.x + " " + (opt.fmt ? opt.fmt(p.y) : p.y)).join(", ")}` });
  const ticks = opt.ticks || 4;
  for (let i = 0; i <= ticks; i++) {
    const v = lo + ((hi - lo) * i) / ticks, yy = y(v);
    svg.append(s("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: "var(--grid)", "stroke-width": 1 }));
    const t = s("text", { x: L - 6, y: yy + 4, "text-anchor": "end", "font-size": 11, fill: "var(--text-secondary)" });
    t.textContent = opt.fmt ? opt.fmt(Math.round(v * 10) / 10) : Math.round(v * 10) / 10; svg.append(t);
  }
  const step = Math.ceil(pts.length / 6);
  pts.forEach((p, i) => {
    if (i % step && i !== pts.length - 1) return;
    const t = s("text", { x: x(i), y: H - 8, "text-anchor": "middle", "font-size": 11, fill: "var(--text-secondary)" });
    t.textContent = p.x; svg.append(t);
  });
  svg.append(s("path", { d: pts.map((p, i) => (i ? "L" : "M") + x(i) + " " + y(p.y)).join(" "), fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  const last = pts.length - 1;
  svg.append(s("circle", { cx: x(last), cy: y(pts[last].y), r: 4, fill: "var(--series-1)", stroke: "var(--surface-1)", "stroke-width": 2 }));
  const cross = s("line", { y1: T, y2: H - B, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" });
  const dot = s("circle", { r: 4, fill: "var(--series-1)", stroke: "var(--surface-1)", "stroke-width": 2, visibility: "hidden" });
  svg.append(cross, dot);
  const hit = s("rect", { x: L, y: T, width: W - L - R, height: H - T - B, fill: "transparent" });
  const tip = $("tip");
  hit.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect(), px = ((ev.clientX - r.left) / r.width) * W;
    let i = Math.round(((px - L) / (W - L - R)) * (pts.length - 1)); i = Math.max(0, Math.min(pts.length - 1, i));
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(pts[i].y)); dot.setAttribute("visibility", "visible");
    tip.hidden = false; tip.textContent = `${pts[i].x}: ${opt.fmt ? opt.fmt(pts[i].y) : pts[i].y}`;
    tip.style.left = ev.clientX + 12 + "px"; tip.style.top = ev.clientY - 30 + "px";
  });
  hit.addEventListener("mouseleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); });
  svg.append(hit);
  wrap.append(svg);
  const det = h("details", { ontoggle: (e) => { TABLE_OPEN[id] = e.target.open; } }, h("summary", {}, "Таблица"),
    h("table", {}, h("tbody", {}, pts.map((p) => h("tr", {}, h("td", {}, p.x), h("td", { class: "r" }, opt.fmt ? opt.fmt(p.y) : p.y))))));
  if (TABLE_OPEN[id]) det.open = true;
  wrap.append(det);
  return wrap;
}
function renderCharts(hist) {
  hist = hist || {};
  put("charts",
    lineChart("pos", "Место в стране", "Высшая + Первая лига: в Первой к месту прибавляется вся Высшая (14) · выше = лучше", hist.position, { invert: true, min: 1, max: hist.position_max || 16, ticks: 3, fmt: (v) => Math.round(v) }),
    lineChart("bal", "Баланс клуба", "по месяцам, тыс. $", hist.balance_k, { fmt: (v) => "$" + Math.round(v) + "K" }),
    lineChart("gpg", "Голы за матч", "атакующий стиль · по периодам", hist.goals_per_game, { min: 0, fmt: (v) => Number(v).toFixed(1) }));
  const g = hist.growth || [];
  put("growth", g.length ? [h("h3", { style: "font-size:13px;margin:4px 0" }, "Рост атрибутов за месяц"),
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Игрок"), h("th", { class: "r" }, "Возраст"), h("th", {}, "Атрибут"), h("th", { class: "r" }, "Было → стало"))),
      h("tbody", {}, g.map((r) => h("tr", {}, h("td", {}, r.name), h("td", { class: "r" }, r.age), h("td", {}, r.attr),
        h("td", { class: "r" }, `${r.from} → ${r.to} `, h("span", { style: "color:var(--good-text)" }, `+${r.to - r.from}`))))))] : null);
}

// ---------- состав ----------
const KEY_ATTRS = [["Finishing", "Зав"], ["Passing", "Пас"], ["Dribbling", "Дрб"], ["Tackling", "Отб"], ["Decisions", "Реш"],
  ["Anticipation", "Пред"], ["Pace", "Скор"], ["Stamina", "Вын"], ["Strength", "Сила"]];
const GROUPS = {
  "Технические": ["Corners", "Crossing", "Dribbling", "Finishing", "FirstTouch", "FreeKicks", "Heading", "LongShots", "LongThrows", "Marking", "Passing", "PenaltyTaking", "Tackling", "Technique"],
  "Вратарские": ["AerialAbility", "CommandOfArea", "Communication", "Eccentricity", "Handling", "Kicking", "OneOnOnes", "Reflexes", "RushingOut", "TendencyToPunch", "Throwing"],
  "Ментальные": ["Aggression", "Anticipation", "Bravery", "Composure", "Concentration", "Creativity", "Decisions", "Determination", "Flair", "Influence", "OffTheBall", "Positioning", "Teamwork", "WorkRate"],
  "Физические": ["Acceleration", "Agility", "Balance", "Jumping", "NaturalFitness", "Pace", "Stamina", "Strength"],
};
let OPEN_ASPECT = null;
let OPEN_PLAYER = null;
function attrCell(v) {
  const c = v >= 15 ? "var(--good-text)" : v <= 6 ? "var(--critical)" : "inherit";
  return h("td", { class: "r", style: `color:${c}` }, v);
}
// renderSquad перенесён в squad.js (20.12.2026: вкладка «Состав» как экран состава в игре, данные /api/squad)

// ---------- вопросы и проект ----------
function renderRatings(r, st) {
  const pl = (r && r.players) || [];
  if (!pl.length) { put("ratings", h("div", { class: "empty" }, "Нет оценок: запустите engine/rating.py.")); return; }
  const full = r.mode === "full" && ((st.modes || {}).info !== "fair");
  $("ratings-hint").textContent = `engine/rating.py, веса ${r.weights}, дата игры ${r.date}, режим ${r.mode}. ` +
    `Сила в роли = взвешенные ключевые характеристики × знание позиции (1..20). Потолок — честный прогноз без PA.`;
  const head = h("tr", {}, h("th", {}, "Игрок"), h("th", { class: "r" }, "Возр"), h("th", {}, "Роль"), h("th", { class: "r" }, "Сила"),
    full ? [h("th", { class: "r" }, "CA"), h("th", { class: "r" }, "PA"), h("th", { class: "r", title: "PA − CA" }, "Рост")] : null,
    h("th", { class: "r" }, "Потолок"), h("th", { class: "r", title: "игры (старт+замена) / голы / средняя оценка за сезон" }, "Игр/Гол/Ср"),
    h("th", {}, "Топ-3 роли"), h("th", {}, "В составе"), h("th", {}, "Оценка скрипта"));
  const slots = ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"];
  const xi = r.xi_442 || [], subs = r.subs || [];
  const rows = pl.map((p) => {
    const top = Object.entries(p.scores).sort((a, b) => b[1] - a[1]).slice(0, 3);
    const i = xi.indexOf(p.name);
    const sel = i >= 0 ? slots[i] : subs.includes(p.name) ? "запас" : "—";
    return h("tr", {}, h("td", {}, p.name), h("td", { class: "r" }, p.age ?? "—"), h("td", {}, p.best_role),
      h("td", { class: "r" }, p.best.toFixed(1)),
      full ? [h("td", { class: "r" }, p.ca), h("td", { class: "r" }, p.pa), h("td", { class: "r" }, p.growth ?? "—")] : null,
      h("td", { class: "r" }, p.fair_potential.toFixed(1)),
      h("td", { class: "r" }, p.season && p.season.avg_rating != null
        ? `${p.season.starts + p.season.subs}/${p.season.goals}/${p.season.avg_rating.toFixed(2)}` : "—"),
      h("td", { class: "muted" }, top.map(([k, v]) => `${k} ${v.toFixed(1)}`).join(", ")),
      h("td", {}, sel),
      h("td", {}, h("span", { class: "verdict" }, p.verdict || "—"), p.verdict_why ? h("div", { class: "muted" }, p.verdict_why) : null));
  });
  put("ratings", h("table", {}, h("thead", {}, head), h("tbody", {}, rows)));
}

function renderManager(m) {
  if (!m || !m.players) { put("manager", h("div", { class: "empty" }, "Нет данных: запустите engine/manager.py.")); return; }
  $("manager-hint").textContent = `engine/manager.py, дата игры ${m.date}, веса ${m.weights}. ` +
    `Статус API: «готово» — скрипт выполняет и проверяет по данным игры; «найдено» — код найден, скрипт не написан; «нет» — не исследовано.`;
  const cls = (a) => a.startsWith("готово") ? "api-ready" : a === "найдено" ? "api-found" : "api-none";
  const col = (title, items, extra) => h("div", {}, h("h3", {}, title),
    items.map((a) => h("div", { class: "mgr-item" },
      h("div", {}, h("span", { class: `api ${cls(a.api)}` }, a.api), h("b", {}, a.action)),
      h("div", {}, a.rec), h("div", { class: "muted" }, a.why))), extra);
  const staffTbl = (m.staff_list || []).length ? h("div", { class: "mgr-item" }, h("b", {}, "Персонал: сырые значения NON_PLAYING_DATA+0x1C (не все — характеристики 1..20; названия ещё не сопоставлены)"),
    h("table", {}, h("tbody", {}, m.staff_list.map((s) => h("tr", {}, h("td", {}, s.name),
      h("td", { class: "muted" }, s.attrs_raw.join(" "))))))) : null;
  put("manager", [col("Игроки", m.players), col("Персонал", m.staff, staffTbl)]);
}

const PITCH_COLORS = { green: "var(--good)", yellow: "var(--warning)", red: "var(--critical)" };
const PITCH_LABEL = { green: "сильнее лиги", yellow: "на уровне лиги", red: "слабее лиги" };

function svgEl(tag, attrs, ...kids) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

function pitchInfo(s, pt) {
  const row = (a, b) => h("tr", {}, h("td", { class: "muted" }, a), h("td", {}, b));
  const diff = s.diff == null ? "—" : (s.diff >= 0 ? "+" : "") + s.diff;
  return h("div", {},
    h("h3", {}, `${s.role} · ${s.name} (${s.age})`),
    h("div", {}, `${PITCH_LABEL[s.color]} · покрытие: ${s.coverage}${s.out_of_position ? " · играет не на своей позиции" : ""}`),
    h("table", {}, h("tbody", {},
      row("Сила в роли", `${s.score}  (лучшая роль ${s.best_role} ${s.best})`),
      row("Среднее лиги на позиции", `${s.league_avg ?? "—"}  (разница ${diff})`),
      row(`Лидер (${pt.leader || "—"})`, s.leader ?? "—"),
      row("Под нашу тактику", `${s.style_fit ?? "—"} из 20 (${(s.style_attrs || []).join(", ")})`))),
    h("h3", {}, "Замена на эту позицию"),
    s.backups && s.backups.length
      ? h("ul", {}, s.backups.map((b) => h("li", {}, `${b.name}: ${b.score} (тактика ${b.style_fit ?? "—"})`)))
      : h("div", { class: "muted" }, "Нет игроков"));
}

function renderPitch(pt) {
  if (!pt || !pt.slots) { put("pitch", h("div", { class: "empty" }, "Карты ещё нет: engine/pitch.py.")); return; }
  $("pitch-hint").textContent = `${pt.date} · ${pt.formation} · сила XI ${pt.xi_total} (лига ${pt.league_avg_total}, лидер ${pt.leader} ${pt.leader_total}). `
    + `Цвет — против среднего лиги, кольцо пунктиром — нет равноценной замены. Таблица — от слабых позиций к сильным.`;
  const W = 68, H = 100;
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Первый состав на поле" },
    svgEl("rect", { class: "pitch-field", x: 0, y: 0, width: W, height: H, rx: 1.5 }),
    svgEl("rect", { class: "pitch-line", x: 2, y: 2, width: W - 4, height: H - 4 }),
    svgEl("line", { class: "pitch-line", x1: 2, y1: H / 2, x2: W - 2, y2: H / 2 }),
    svgEl("circle", { class: "pitch-line", cx: W / 2, cy: H / 2, r: 8 }),
    svgEl("rect", { class: "pitch-line", x: W / 2 - 16, y: 2, width: 32, height: 14 }),
    svgEl("rect", { class: "pitch-line", x: W / 2 - 16, y: H - 16, width: 32, height: 14 }));
  const info = $("pitch-info");
  const nodes = [];
  for (const s of pt.slots) {
    const cx = 2 + (s.xy[0] / 100) * (W - 4), cy = H - 2 - (s.xy[1] / 100) * (H - 4);
    const ringColor = s.coverage === "покрыта" ? "rgba(255,255,255,0.9)" : "var(--critical)";
    const g = svgEl("g", { class: "pitch-pos", tabindex: 0 },
      svgEl("circle", { class: "ring", cx, cy, r: 4.6, stroke: ringColor, "stroke-dasharray": s.coverage === "покрыта" ? "" : "1.2 0.8" }),
      svgEl("circle", { class: "dot", cx, cy, r: 3.6, fill: PITCH_COLORS[s.color] }),
      svgEl("text", { class: "role", x: cx, y: cy + 1 }, s.role),
      svgEl("text", { x: cx, y: cy + 7.3 }, s.name.split(" ").slice(-1)[0]),
      svgEl("text", { x: cx, y: cy + 10.1 }, String(s.score)));
    const show = () => { nodes.forEach((n) => n.classList.remove("sel")); g.classList.add("sel"); info.replaceChildren(pitchInfo(s, pt)); };
    g.addEventListener("mouseenter", show); g.addEventListener("focus", show); g.addEventListener("click", show);
    nodes.push(g); svg.append(g);
  }
  const legend = h("div", { class: "pitch-legend" },
    ...["green", "yellow", "red"].map((c) => h("span", { style: `--sw:${PITCH_COLORS[c]}` }, PITCH_LABEL[c] + (c === "green" ? " (≥ +1)" : c === "red" ? " (≤ −1)" : ""))),
    h("span", { style: "--sw:transparent;outline:1.5px dashed var(--critical);border-radius:50%" }, "пунктирное кольцо — нет равноценной замены"));
  const rowsP = pt.slots.slice().sort((a, b) => a.diff - b.diff).map((s) => {
    const tr = h("tr", { class: "clickable" }, h("td", {}, h("span", { class: "dotc", style: `--sw:${PITCH_COLORS[s.color]}` }), s.role),
      h("td", {}, s.name.split(" ").slice(-1)[0]), h("td", {}, s.score), h("td", { class: "muted" }, s.league_avg ?? "—"),
      h("td", { class: s.diff < -1 ? "bad" : s.diff >= 1 ? "good" : "" }, (s.diff >= 0 ? "+" : "") + s.diff),
      h("td", { class: s.coverage === "покрыта" ? "muted" : "bad" }, s.coverage), h("td", { class: "muted" }, s.style_fit ?? ""));
    tr.addEventListener("click", () => info.replaceChildren(pitchInfo(s, pt)));
    return tr;
  });
  const table = h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Поз.", "Игрок", "Сила", "Лига", "±", "Замена", "Тактика"].map((x) => h("th", {}, x)))), h("tbody", {}, rowsP));
  info.replaceChildren(h("div", { class: "muted" }, "Клик по позиции на поле или в таблице — подробности."));
  put("pitch", h("div", { class: "pitch-svg" }, svg, legend), h("div", {}, table, info));
}

function renderTransfers(t) {
  if (!t) return;
  const ev = (t.events || []).slice().reverse().map((e) => h("li", {}, `${e.game_date || ""} · ${e.text}`,
    e.detail ? h("div", { class: "muted" }, e.detail.slice(0, 220)) : null));
  const tried = Object.entries(t.tried || {}).slice(-40).reverse().map(([n, v]) => {
    const o = typeof v === "object" ? v : { text: v };
    const yes = o.interested === true || (o.text && !/not interested|no desire/.test(o.text));
    return h("tr", {}, h("td", {}, n), h("td", {}, o.age ?? ""), h("td", {}, o.nation ?? ""), h("td", {}, o.score ?? ""),
      h("td", {}, yes ? "готов обсуждать" : "не пойдёт"));
  });
  const cons = ((t.contracts || {}).players || []).map((p) => h("tr", {}, h("td", {}, p.name), h("td", {}, p.age),
    h("td", {}, `${p.ca}/${p.pa}`), h("td", {}, p.renew ? "ПРОДЛИТЬ" : "ок"), h("td", {}, p.why)));
  put("transfers",
    h("h3", {}, "Решения и подписания"), ev.length ? h("ul", {}, ev) : h("div", { class: "muted" }, "—"),
    h("h3", {}, "Проверенные кандидаты (последние 40)"),
    h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Игрок", "Возраст", "Страна", "Сила", "Ответ"].map((x) => h("th", {}, x)))), h("tbody", {}, tried)),
    h("h3", {}, "Контракты перспективных"),
    h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Игрок", "Возраст", "CA/PA", "", "Почему"].map((x) => h("th", {}, x)))), h("tbody", {}, cons)));
}

function renderPlan(pp) {
  if (!pp || !pp.players) { put("plan", h("div", { class: "empty" }, "План появится после обновления движка.")); return; }
  const LN = { DEF: "защита", MID: "полузащита", ATT: "атака", GK: "вратари" };
  put("plan", h("table", { class: "tbl" },
    h("thead", {}, h("tr", {}, ["Игрок", "Возр.", "Роль", "Сила", "Рост", "Тренировки", "XI", "Что делаем"].map((x) => h("th", {}, x)))),
    h("tbody", {}, pp.players.map((r) => h("tr", {}, h("td", {}, r.name), h("td", {}, r.age), h("td", {}, r.role), h("td", {}, r.best),
      h("td", {}, r.growth == null ? "—" : `+${r.growth}`), h("td", {}, LN[r.line] || r.line), h("td", {}, r.in_xi ? "да" : ""),
      h("td", { class: "muted" }, r.actions.join(" · ")))))));
}

function renderCoach(op, tr, dev) {
  const left = h("div", {}, h("h3", {}, op && op.opponent ? `План против: ${op.opponent}` : "План против соперника"),
    op && op.diff ? h("div", { class: "muted" }, Object.entries(op.diff).map(([k, v]) => `${k} ${v > 0 ? "+" : ""}${v}%`).join(" · ")) : null,
    op && op.why ? h("ul", {}, op.why.map((w) => h("li", {}, w))) : h("div", { class: "muted" }, "появится перед матчем"),
    op && op.plan ? h("div", { class: "muted" }, Object.entries(op.plan).map(([k, v]) => `${k} ${v}`).join(", ")) : null);
  const v3 = tr && tr.schedules && !Array.isArray(tr.schedules);
  const schRows = v3 ? Object.entries(tr.schedules).filter(([n]) => !/^XX/.test(n) && /PT|YTH|CENTRE|WIDE|WINGER|ATTACK|Goalkeepers/.test(n))
    : ((tr && tr.schedules) || []).map((x) => [x.name, x.values]);
  const cats = schRows.length ? Object.keys(schRows[0][1]).filter((c) => c !== "Goalkeeping") : [];
  const players = (tr && tr.players) || [];
  const who = (n) => players.filter((p) => (p.schedule || "") === n).map((p) => (p.name || "").split(" ").slice(-1)[0]).join(", ");
  const used = schRows.filter(([n]) => !v3 || who(n));
  const right = h("div", {}, h("h3", {}, v3 ? "Тренировки: свои расписания по позиции и типу контракта" : "Расписания тренировок"),
    used.length ? h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, [h("th", {}, "Расписание")].concat(cats.map((c) => h("th", {}, c.slice(0, 5)))).concat([h("th", {}, "W"), h("th", {}, "Игроки")]))),
      h("tbody", {}, used.map(([n, v]) => h("tr", {}, [h("td", {}, n)].concat(cats.map((c) => h("td", {}, v[c]))).concat([h("td", {}, (tr.workload || {})[n] ?? ""), h("td", { class: "muted" }, who(n))]))))) : h("div", { class: "muted" }, "—"),
    v3 ? h("div", { class: "muted" }, "W — нагрузка игры (предел: F/T 785, P/T 392, Yth ≈560); выше — игра обрезает ползунки при загрузке") : null,
    h("h3", {}, "Развитие по линиям (рост ключевых атрибутов)"),
    dev && dev.by_line ? h("div", {}, h("div", { class: "muted" }, `${dev.from} → ${dev.to}`),
      h("ul", {}, Object.entries(dev.by_line).map(([l, ks]) => h("li", {}, `${{ DEF: "Защита", MID: "Полузащита", ATT: "Атака" }[l] || l}: ` +
        Object.entries(ks).map(([k, v]) => `${k} ${v > 0 ? "+" : ""}${v}`).join(", ")))))
      : h("div", { class: "muted" }, "база — снимок 2006-05-05 (старт плана v2); первый отчёт через 28 игровых дней"));
  put("tactic", left);
  put("coach", right);
}

function renderLast10(sv) {
  if (!sv || !sv.matches) { put("last10", h("div", { class: "empty" }, "Матчей ещё нет.")); return; }
  const ms = sv.matches.filter((m) => m.kind === "лига").slice(-10);
  const all = ms.length ? ms : sv.matches.slice(-10);
  const pts = (xs) => xs.reduce((a, m) => a + (m.res === "В" ? 3 : m.res === "Н" ? 1 : 0), 0);
  const wdl = (xs) => `${xs.filter((m) => m.res === "В").length}-${xs.filter((m) => m.res === "Н").length}-${xs.filter((m) => m.res === "П").length}`;
  const gf = all.reduce((a, m) => a + m.gf, 0), ga = all.reduce((a, m) => a + m.ga, 0);
  const last5 = all.slice(-5), prev5 = all.slice(-10, -5);
  const ppg = (xs) => (xs.length ? (pts(xs) / xs.length).toFixed(2) : "—");
  const diffs = all.filter((m) => m.our_avg && m.opp_avg).map((m) => m.our_avg - m.opp_avg);
  const avgDiff = diffs.length ? (diffs.reduce((a, b) => a + b, 0) / diffs.length).toFixed(2) : "—";
  const trend = prev5.length ? (pts(last5) / last5.length - pts(prev5) / prev5.length) : 0;
  const trendTxt = !prev5.length ? "мало матчей для тренда" : trend > 0.3 ? `↑ лучше: ${ppg(last5)} очка/матч против ${ppg(prev5)}`
    : trend < -0.3 ? `↓ хуже: ${ppg(last5)} очка/матч против ${ppg(prev5)}` : `→ без изменений: ${ppg(last5)} очка/матч`;
  const vs = { "фаворит": [], "равные": [], "аутсайдер": [] };
  all.forEach((m) => { if (vs[m.expectation]) vs[m.expectation].push(m); });
  const vsTxt = Object.entries(vs).filter(([, x]) => x.length).map(([k, x]) => `${k}: ${wdl(x)}`).join(" · ");
  const issues = {};
  const ISS = [["соперник сильнее", /соперник сильнее/], ["вне позиции", /играл [A-Z]+ \(|вне позиции/], ["мало запасных", /запасных|скамейке/],
    ["недоступные", /недоступны/], ["тактика не выставлена", /тактика не|тактика перед матчем не/], ["не забиваем", /ни одного гола/],
    ["много пропускаем", /пропущено/], ["провалы игроков", /провал|оценка [1-5] /], ["точность передач", /передач/], ["усталость", /кондици/]];
  all.forEach((m) => { const seen = new Set(); (m.bad || []).concat(m.improve || []).forEach((t) => ISS.forEach(([k, rx]) => { if (rx.test(t) && !seen.has(k)) { seen.add(k); issues[k] = (issues[k] || 0) + 1; } })); });
  const top = Object.entries(issues).sort((a, b) => b[1] - a[1]).slice(0, 5).map(([k, v]) => `${k} — ${v} из ${all.length}`);
  const detail = h("div", { class: "muted", id: "last10-detail" });
  const rows = all.slice().reverse().map((m) => {
    const reason = (m.bad || [])[0] || (m.good || [])[0] || "";
    const tr = h("tr", { class: "clickable" }, h("td", {}, m.date.slice(5)), h("td", {}, (m.home ? "д · " : "г · ") + m.opponent),
      h("td", {}, h("b", {}, m.score)), h("td", { class: m.res === "В" ? "good" : m.res === "П" ? "bad" : "" }, m.res),
      h("td", {}, m.expectation || "—"), h("td", { class: "muted" }, reason.slice(0, 90)));
    tr.addEventListener("click", () => {
      const list = (t, xs) => h("div", {}, h("h3", {}, t), xs && xs.length ? h("ul", {}, xs.map((x) => h("li", {}, x))) : h("div", { class: "muted" }, "—"));
      const pls = (m.players || []).map((p) => `${p.name.split(" ").slice(-1)[0]} ${p.rating}${p.goals ? ` (${p.goals} г)` : ""}`).join(", ");
      const ts = m.team_stats;
      const tsRow = ts && ts.us ? h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["", "удары", "в створ", "отборы", "головой", "перехв.", "фолы", "передачи"].map((x) => h("th", {}, x)))),
        h("tbody", {}, [["мы", ts.us], [m.opponent, ts.them]].map(([n, t]) => h("tr", {}, [h("td", {}, n), h("td", {}, t.shots), h("td", {}, t.shots_on),
          h("td", {}, `${t.tackles_won}/${t.tackles_att}`), h("td", {}, `${t.headers_won}/${t.headers_att}`), h("td", {}, t.interceptions), h("td", {}, t.fouls),
          h("td", {}, `${t.pass_ok}/${t.pass_att}`)])))) : null;
      detail.replaceChildren(h("b", {}, `${m.date}: ${m.opponent} ${m.score}`), pls ? h("div", {}, "Оценки: " + pls) : null,
        tsRow ? h("div", { class: "muted" }, `Статистика (на ${ts.clock}):`) : null, tsRow,
        h("div", { class: "mgr-cols" }, list("Хорошо", m.good), list("Плохо", m.bad), list("Улучшить", m.improve)));
    });
    return tr;
  });
  put("last10",
    h("div", { class: "kpis" },
      h("div", {}, h("div", { class: "muted" }, "Последние 10 (лига)"), h("b", {}, `${wdl(all)} · ${pts(all)} очк.`)),
      h("div", {}, h("div", { class: "muted" }, "Мячи"), h("b", {}, `${gf}:${ga}`)),
      h("div", {}, h("div", { class: "muted" }, "Тренд"), h("b", {}, trendTxt)),
      h("div", {}, h("div", { class: "muted" }, "Сила XI против соперников"), h("b", {}, `${avgDiff} в среднем`)),
      h("div", {}, h("div", { class: "muted" }, "По ожиданию"), h("b", {}, vsTxt || "—"))),
    h("div", {}, h("span", { class: "muted" }, "Повторяется: "), top.join(" · ") || "—"),
    h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Дата", "Соперник", "Счёт", "", "Мы были", "Главное"].map((x) => h("th", {}, x)))), h("tbody", {}, rows)),
    detail);
}

function renderSeason(sv) {
  if (!sv || !sv.matches) { put("season", h("div", { class: "empty" }, "Обзора ещё нет.")); return; }
  const lg = sv.league || {}, fr = sv.friendly || {};
  const tot = (t, name) => `${name}: ${t.games || 0} матчей · ${t.w}-${t.d}-${t.l} · мячи ${t.gf}:${t.ga} · очков ${t.points} (${t.ppg ?? "—"} за матч)`;
  const rec = (sv.recurring || []).map((r) => h("li", {}, `${r.issue}: ${r.matches} из ${r.of} матчей`, h("div", { class: "muted" }, r.example)));
  const pl = (sv.players || []).map((p) => h("tr", {}, h("td", {}, p.name), h("td", {}, p.games), h("td", {}, p.avg),
    h("td", {}, p.goals), h("td", {}, p.poor)));
  const detail = h("div", { id: "season-detail", class: "muted" }, "Выберите матч.");
  const rows = (sv.matches || []).slice().reverse().map((m) => {
    const tr = h("tr", { class: "clickable" }, h("td", {}, m.date), h("td", {}, m.kind), h("td", {}, (m.home ? "дома · " : "в гостях · ") + m.opponent),
      h("td", {}, h("b", {}, m.score)), h("td", {}, m.res), h("td", {}, m.expectation ? `${m.expectation} (${m.our_avg} / ${m.opp_avg})` : "—"));
    tr.addEventListener("click", () => {
      const list = (t, xs) => h("div", {}, h("h3", {}, t), xs && xs.length ? h("ul", {}, xs.map((x) => h("li", {}, x))) : h("div", { class: "muted" }, "—"));
      const pls = (m.players || []).map((p) => `${p.name} ${p.rating}${p.goals ? ` (${p.goals} г)` : ""}`).join(", ");
      detail.replaceChildren(h("div", {}, h("b", {}, `${m.date}: ${m.home ? "Барановичи " + m.score + " " + m.opponent : m.opponent + " — Барановичи " + m.score}`)),
        pls ? h("div", { class: "muted" }, "Оценки: " + pls) : h("div", { class: "muted" }, "Оценок нет (отчёт не собран)"),
        m.good.length || m.bad.length ? h("div", { class: "mgr-cols" }, list("Хорошо", m.good), list("Плохо", m.bad), list("Улучшить", m.improve))
          : h("div", { class: "muted" }, "Разбора по этому матчу нет."));
    });
    return tr;
  });
  put("season",
    h("div", {}, h("b", {}, tot(lg, "Лига")), h("div", { class: "muted" }, tot(fr, "Товарищеские"))),
    h("h3", {}, "Повторяющиеся проблемы (лига)"), rec.length ? h("ul", {}, rec) : h("div", { class: "muted" }, "—"),
    h("h3", {}, "Матчи"),
    h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Дата", "Тип", "Соперник", "Счёт", "", "Сила XI (мы / они)"].map((x) => h("th", {}, x)))), h("tbody", {}, rows)),
    detail,
    h("h3", {}, "Форма игроков в лиге"),
    h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Игрок", "Матчи", "Ср. оценка", "Голы", "Оценок ≤5"].map((x) => h("th", {}, x)))), h("tbody", {}, pl)));
}

function renderAnalysis(a) {
  if (!a || !a.score) { put("analysis", h("div", { class: "empty" }, "Разбора ещё нет: появится после следующего матча.")); return; }
  $("analysis-hint").textContent = `engine/match_analysis.py, ${a.date}: правила без ИИ. Не измерено пока: ${(a.not_measured || []).join(", ")}.`;
  const list = (title, xs, cls) => h("div", {}, h("h3", {}, title), xs && xs.length
    ? h("ul", {}, xs.map((x) => h("li", { class: cls }, x))) : h("div", { class: "muted" }, "—"));
  const st = a.strength || {};
  const pl = (a.players || []).map((p) => `${p.name} ${p.rating}${p.goals ? ` (${p.goals} г)` : ""}`).join(", ");
  put("analysis",
    h("div", {}, h("b", {}, `Барановичи ${a.score} ${a.opponent} — ${a.result}`), h("span", { class: "muted" },
      ` · ${a.home ? "дома" : "в гостях"} · сила XI ${st.our_avg} против ${st.opp_avg ?? "?"} (${st.expectation})`)),
    pl ? h("div", { class: "muted" }, "Оценки: " + pl) : null,
    h("div", { class: "mgr-cols" }, list("Хорошо", a.good, ""), list("Плохо", a.bad, ""), list("Улучшить", a.improve, "")));
}

function renderAspects(a, dec) {
  const rows = (a && a.aspects) || [];
  if (!rows.length) { put("aspects", h("div", { class: "empty" }, "Нет данных: запустите engine/day.py --status.")); return; }
  const done = rows.reduce((n, r) => n + Object.values(r.status).filter((v) => v === "готово").length, 0);
  $("aspects-hint").textContent = `engine/day.py: ${rows.length} аспектов, готово частей ${done} из ${rows.length * 3}. ` +
    `«готово» — скрипт работает и проверен по данным игры; «найдено» — код/элемент игры найден; «нет» — не исследовано. Клик — что известно и что найти.`;
  const cls = (v) => v === "готово" ? "api-ready" : v === "найдено" ? "api-found" : "api-none";
  const cell = (v) => h("td", {}, h("span", { class: `api ${cls(v)}` }, v));
  const lastDec = {};
  for (const d of (dec && dec.decisions) || []) (lastDec[d.aspect] = lastDec[d.aspect] || []).push(d);
  const groups = {};
  for (const r of rows) (groups[r.group] = groups[r.group] || []).push(r);
  const body = [];
  for (const [g, list] of Object.entries(groups)) {
    body.push(h("tr", {}, h("td", { colspan: 6 }, h("b", {}, g))));
    for (const r of list) {
      const open = OPEN_ASPECT === r.key;
      body.push(h("tr", { style: "cursor:pointer", onclick: () => { OPEN_ASPECT = open ? null : r.key; renderAspects(a, dec); } },
        h("td", {}, (open ? "▾ " : "▸ ") + r.title), h("td", { class: "muted" }, r.when),
        cell(r.status.read), cell(r.status.decide), cell(r.status.act),
        h("td", { class: "muted" }, (lastDec[r.key] || []).map((d) => d.action).join("; ") || "—")));
      if (open) body.push(h("tr", {}, h("td", { colspan: 6 }, h("div", { style: "display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;padding:6px 0" },
        h("div", {}, h("b", {}, "Скрипты"), h("ul", {}, (r.scripts.length ? r.scripts : ["—"]).map((x) => h("li", {}, x)))),
        h("div", {}, h("b", {}, "Известно в памяти игры"), h("ul", {}, (r.memory.length ? r.memory : ["—"]).map((x) => h("li", {}, x)))),
        h("div", {}, h("b", {}, "Найти / написать"), h("ul", {}, (r.todo.length ? r.todo : ["—"]).map((x) => h("li", {}, x))))))));
    }
  }
  put("aspects", h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Аспект"), h("th", {}, "Когда"), h("th", {}, "Чтение"),
    h("th", {}, "Решение"), h("th", {}, "Действие"), h("th", {}, "Последние решения"))), h("tbody", {}, body)));
}

function renderQuestions(p) {
  const qs = (p && p.questions) || [];
  const kind = (s) => (/подтвержд/.test(s) ? "good" : /гипотез/.test(s) ? "warning" : /опроверг/.test(s) ? "critical" : "idle");
  put("questions", qs.length ? qs.map((q) => h("div", { class: "q" },
    h("div", { class: "qh" }, h("span", { class: "qid" }, q.id), h("b", {}, q.q), statusBadge(kind(q.status), q.status)),
    q.known ? h("div", { class: "qk" }, q.known) : null)) : h("div", { class: "empty" }, "Вопросов нет."));
}
function renderProject(p) {
  const st = (p && p.roadmap && p.roadmap.stages) || [];
  const done = st.filter((s) => s.done).length;
  const g = (p && p.ghidra) || {};
  const gk = { done: ["good", "анализ завершён"], running: ["warning", "анализ идёт"], failed: ["critical", "ошибка анализа"], not_started: ["idle", "не запущен"] }[g.state] || ["idle", g.state];
  put("project",
    h("div", { style: "margin-bottom:8px" }, h("b", {}, `${done} из ${st.length}`), " этапов"),
    h("ul", { class: "stages" }, st.map((s) => h("li", { class: s.done ? "done" : "" },
      h("span", { class: "check" + (s.done ? " done" : "") }, s.done ? "✓" : "·"), h("span", {}, `${s.n}. ${s.title}`)))),
    h("div", { class: "ghidra" }, h("b", {}, "Ghidra: "), statusBadge(gk[0], gk[1]),
      g.note ? h("span", { class: "muted" }, " · " + g.note) : null,
      g.log_mtime ? h("span", { class: "muted" }, " · лог обновлён " + g.log_mtime.replace("T", " ")) : null,
      g.tail && g.tail.length ? h("pre", {}, g.tail.join("\n")) : null));
}

// ---------- сборка ----------
// Перерисовываем секцию, только если её данные изменились: иначе кнопки
// и раскрытые таблицы пересоздаются каждую секунду и клики теряются.
const LAST = {};
function changed(key, value) {
  const sig = JSON.stringify(value === undefined ? null : value);
  if (LAST[key] === sig) return false;
  LAST[key] = sig;
  return true;
}
function render(snap) {
  SNAP = snap;
  const st = snap.state || {};
  if (changed("head", [st.demo, st.connections, st.modes, st.game])) renderHeader(st);
  if (changed("tiles", [st.table, st.cup, st.euro])) { renderTiles(st); renderPosition(st); }
  if (changed("match", [st.match, st.next_match])) renderMatch(st);
  if (changed("feed", [snap.events, FILTER])) renderFeed(snap);
  if (changed("trig", [st.triggers, (snap.events || []).filter((e) => e.type === "trigger")])) renderTriggers(st);
  if (changed("ratings", [snap.ratings, st.modes])) renderRatings(snap.ratings, st);
  if (changed("manager", snap.manager)) renderManager(snap.manager);
  if (changed("analysis", snap.analysis) && $("analysis")) renderAnalysis(snap.analysis);
  if (changed("season", snap.season)) { if ($("season")) renderSeason(snap.season); renderLast10(snap.season); }
  if (changed("pitch", snap.pitch)) renderPitch(snap.pitch);
  if (changed("coach", [snap.opponent, snap.training, snap.development])) renderCoach(snap.opponent, snap.training, snap.development);
  if (changed("plan", [snap.player_plan])) renderPlan(snap.player_plan);
  if (changed("staff", snap.staff)) renderStaff(snap.staff);
  if (changed("transfers", snap.transfers)) renderTransfers(snap.transfers);
  if (changed("aspects", [snap.aspects, snap.decisions, OPEN_ASPECT])) renderAspects(snap.aspects, snap.decisions);
  if (changed("hist", snap.history)) renderCharts(snap.history);
  if (changed("q", snap.project && snap.project.questions)) renderQuestions(snap.project);
  if (changed("proj", snap.project && [snap.project.roadmap, snap.project.ghidra])) renderProject(snap.project);
  $("foot").textContent = `Обновлено ${snap.server_time.replace("T", " ")} · данные: ${snap.data_dir}`;
}

renderFilters();
fetch("/api/snapshot").then((r) => r.json()).then(render).catch((e) => { $("foot").textContent = "Нет связи с сервером пульта: " + e; });
const es = new EventSource("/api/stream");
es.addEventListener("snapshot", (e) => render(JSON.parse(e.data)));
es.onerror = () => { $("foot").textContent = "Связь с сервером пульта потеряна, переподключаюсь…"; };

// 29.06.2011 (пользователь): страница, открытая до правки, показывала новые данные старым кодом.
// Раз в 20 с сверяем версию файлов пульта; поменялась — перезагружаемся на той же вкладке и на том же месте
let codeVersion = null;
async function codeWatch() {
  try {
    const v = (await (await fetch("/api/version", { cache: "no-store" })).json()).v;
    if (codeVersion && v !== codeVersion) { sessionStorage.setItem("scrollY", String(window.scrollY)); location.reload(); return; }
    codeVersion = v;
  } catch (e) { /* пульт перезапускается — спросим ещё раз */ }
  setTimeout(codeWatch, 20000);
}
codeWatch();
{
  const y = sessionStorage.getItem("scrollY");
  if (y != null) { sessionStorage.removeItem("scrollY"); setTimeout(() => window.scrollTo(0, Number(y)), 1200); }
}
