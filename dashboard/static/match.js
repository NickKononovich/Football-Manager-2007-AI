// Экран матча (пользователь 27.09): живой вид, последний матч остаётся до следующего, ползунок от начала до конца.
// Данные: /api/match ← engine/match_brain.py (кадры по ходу матча, мысли, действия). Использует h() и put() из app.js.
const MV = { data: null, stamp: "", pos: -1, follow: true, timer: null };
const MV_POS = [[50, 117], [85, 99], [15, 99], [63, 102], [37, 102], [85, 83], [15, 83], [62, 88], [38, 88], [60, 71], [40, 71]];
const SVGNS = "http://www.w3.org/2000/svg";

function sv(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, v);
  for (const k of kids.flat()) if (k != null) el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return el;
}

const mvIdx = (d) => Object.fromEntries(d.fields.map((n, i) => [n, i]));
const mvLast = (s) => (s || "").split(" ").slice(-1)[0];
const mvClass = (r) => (r >= 8 ? "great" : r >= 7 ? "good" : r >= 6 ? "mid" : r > 0 ? "bad" : "none");

// кто сейчас стоит на каждом из 11 мест: ушедшего заменяет вышедший в ту же минуту
function mvOnPitch(d, rows) {
  const i = mvIdx(d), subs = rows.slice(11).filter((r) => r[i.on_min]);
  return rows.slice(0, 11).map((r) => {
    let cur = r, guard = 0;
    while (cur[i.off_min] && guard++ < 3) {
      const k = subs.findIndex((s) => Math.abs(s[i.on_min] - cur[i.off_min]) <= 1);
      if (k < 0) break;
      cur = subs.splice(k, 1)[0];
    }
    return cur;
  });
}

function mvPitch(d, f) {
  const i = mvIdx(d), g = [];
  const line = (a) => sv(a.tag, { ...a, tag: null, class: "pitch-line" });
  g.push(sv("rect", { x: 0, y: 0, width: 100, height: 130, class: "pitch-field" }), line({ tag: "rect", x: 3, y: 3, width: 94, height: 124 }),
    line({ tag: "line", x1: 3, y1: 65, x2: 97, y2: 65 }), line({ tag: "circle", cx: 50, cy: 65, r: 10 }),
    line({ tag: "rect", x: 25, y: 3, width: 50, height: 17 }), line({ tag: "rect", x: 25, y: 110, width: 50, height: 17 }));
  [1 - d.us, d.us].forEach((t) => {
    const ours = t === d.us;
    mvOnPitch(d, f.rows[t]).forEach((r, n) => {
      const [x0, y0] = MV_POS[n], x = ours ? x0 : 100 - x0, y = ours ? y0 : 130 - y0, p = d.people[r[i.id]] || ["?"];
      const c = r[i.condition] || 0;
      g.push(sv("g", { class: "mv-p " + (ours ? "us" : "them") },
        sv("title", {}, `${p[0]} — оценка ${r[i.rating]}, сил ${c}%, удары ${r[i.shots]} (в створ ${r[i.shots_on]}), пас ${r[i.pass_ok]}/${r[i.pass_att]}, отборы ${r[i.tackles_won]}/${r[i.tackles_att]}`),
        sv("circle", { cx: x, cy: y, r: 4.6, class: "mv-dot " + mvClass(r[i.rating]) }),
        sv("text", { x, y: y + 1.5, class: "mv-num" }, r[i.rating] || "–"),
        sv("rect", { x: x - 5, y: y + 5.4, width: 10, height: 1.1, class: "mv-track" }),
        sv("rect", { x: x - 5, y: y + 5.4, width: Math.max(0.2, c / 10), height: 1.1, class: "mv-cond " + (c < 65 ? "low" : c < 75 ? "warn" : "ok") }),
        sv("text", { x, y: y + 9.6, class: "mv-name" }, mvLast(p[0]).slice(0, 12))));
    });
  });
  return sv("svg", { viewBox: "0 0 100 130", class: "mv-pitch", role: "img", "aria-label": "Расстановка: сверху соперник, снизу мы" }, g);
}

// лента перевеса: вверх — мы лучше, вниз — соперник; отметки — голы, замены, смены тактики
function mvStrip(d, pos) {
  const W = 1000, H = 92, mid = 40, x = (m) => 8 + (Math.min(m, 95) / 95) * (W - 16), g = [];
  g.push(sv("line", { x1: 0, x2: W, y1: mid, y2: mid, class: "mv-axis" }));
  [0, 15, 30, 45, 60, 75, 90].forEach((m) => g.push(sv("text", { x: x(m), y: H - 2, class: "mv-tick" }, m + "′")));
  d.frames.forEach((f, n) => {
    const v = (f.control / 100) * 34, next = d.frames[n + 1], w = Math.max(3, Math.min(28, (next ? x(next.min) : x(f.min) + 10) - x(f.min) - 2));
    g.push(sv("rect", { x: x(f.min), width: w, y: v >= 0 ? mid - v : mid, height: Math.max(1, Math.abs(v)), rx: 2,
      class: (v >= 0 ? "mv-up" : "mv-down") + (n > pos ? " later" : "") }, sv("title", {}, `${f.min}′: перевес ${f.control > 0 ? "+" : ""}${f.control}`)));
  });
  d.frames.forEach((f, n) => {
    const p = d.frames[n - 1], a = p ? p.score : [0, 0];
    [0, 1].forEach((t) => { if (f.score[t] > a[t]) g.push(sv("text", { x: x(f.min), y: t === d.us ? 8 : mid + 36, class: "mv-mark" }, "⚽")); });
  });
  (d.actions || []).forEach((a) => g.push(sv("text", { x: x(a.min), y: 76, class: "mv-mark" }, a.kind === "sub" ? "⇄" : a.kind === "opp" ? "◎" : "◆", sv("title", {}, `${a.min}′ ${a.text}: ${a.why}`))));
  const cur = d.frames[pos];
  if (cur) g.push(sv("line", { x1: x(cur.min), x2: x(cur.min), y1: 0, y2: H - 14, class: "mv-cursor" }));
  return sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "mv-strip", role: "img", "aria-label": "Перевес по ходу матча" }, g);
}

function mvStats(d, f) {
  const i = mvIdx(d), sum = (t, k) => f.rows[t].reduce((a, r) => a + (r[i[k]] || 0), 0);
  const pct = (t, a, b) => (sum(t, b) ? Math.round((100 * sum(t, a)) / sum(t, b)) : 0), u = d.us, o = 1 - d.us;
  const rows = [["Удары", sum(u, "shots"), sum(o, "shots"), ""], ["В створ", sum(u, "shots_on"), sum(o, "shots_on"), ""], ["Ключевые передачи", sum(u, "key_passes"), sum(o, "key_passes"), ""],
    ["Точность паса", pct(u, "pass_ok", "pass_att"), pct(o, "pass_ok", "pass_att"), "%"], ["Выигранные отборы", pct(u, "tackles_won", "tackles_att"), pct(o, "tackles_won", "tackles_att"), "%"],
    ["Борьба вверху", pct(u, "headers_won", "headers_att"), pct(o, "headers_won", "headers_att"), "%"], ["Обводки", sum(u, "runs_past"), sum(o, "runs_past"), ""]];
  return h("div", { class: "mv-stats" }, h("div", { class: "mv-legend" }, h("span", { class: "us" }, "Мы"), h("span", { class: "them" }, "Соперник")),
    rows.map(([t, a, b, z]) => h("div", { class: "mv-stat" }, h("b", { class: "num" }, a + z), h("span", {}, t), h("b", { class: "num" }, b + z),
      h("div", { class: "mv-bar" }, h("i", { class: "us", style: `flex:${a || 0.02}` }), h("i", { class: "them", style: `flex:${b || 0.02}` })))));
}

const MV_KIND = { verdict: "Игра", tactic: "Тактика", threat: "Угроза", weak: "Слабое место", sub: "Силы", next: "План" };
function mvThink(f) {
  return h("ul", { class: "mv-think" }, (f.think || []).map((t) => h("li", {}, h("span", { class: "mv-tag" }, MV_KIND[t.kind] || t.kind),
    h("div", {}, h("div", {}, t.text, t.status ? h("em", {}, " · " + t.status) : null), h("div", { class: "muted" }, t.why)))));
}

function mvLog(d, f) {
  const list = [...(d.checks || []).map((c) => ({ ...c, t: c.changed ? "did" : "hold" })), ...(d.actions || []).map((a) => ({ ...a, t: "did" }))]
    .filter((x) => x.min <= f.min).sort((a, b) => b.min - a.min);
  if (!list.length) return h("div", { class: "muted" }, d.note || "решений пока нет");
  return h("ul", { class: "mv-log" }, list.map((x) => h("li", { class: x.t }, h("b", { class: "num" }, x.min + "′"), h("div", {}, h("div", {}, x.text), h("div", { class: "muted" }, x.why)))));
}

// как менялись силы и оценки наших: сейчас и с начала матча
function mvSquad(d, pos) {
  const i = mvIdx(d), f = d.frames[pos], first = d.frames[0], u = d.us;
  const on = f.rows[u].map((r, n) => [r, n]).filter(([r, n]) => n < 11 || r[i.on_min]);
  const spark = (n) => {
    const pts = d.frames.slice(0, pos + 1).map((q) => q.rows[u][n] && q.rows[u][n][i.condition]).filter((v) => v);
    if (pts.length < 2) return null;
    const p = pts.map((v, k) => `${((k / (pts.length - 1)) * 60).toFixed(1)},${(16 - ((v - 50) / 50) * 15).toFixed(1)}`).join(" ");
    return sv("svg", { viewBox: "0 0 60 17", class: "mv-spark", "aria-hidden": "true" }, sv("polyline", { points: p }));
  };
  return h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Игрок", "Оценка", "Силы", "По ходу", "Пас", "Отборы", "Удары"].map((t) => h("th", {}, t)))),
    h("tbody", {}, on.map(([r, n]) => {
      const p = d.people[r[i.id]] || ["?"], c0 = first.rows[u][n] && first.rows[u][n][i.condition], off = r[i.off_min];
      return h("tr", { class: off ? "mv-off" : null }, h("td", {}, mvLast(p[0]) + (r[i.on_min] ? ` (вышел ${r[i.on_min]}′)` : "") + (off ? ` (ушёл ${off}′)` : "")),
        h("td", {}, h("span", { class: "mv-chip " + mvClass(r[i.rating]) }, r[i.rating] || "–")),
        h("td", { class: "num" }, r[i.condition] + "%" + (pos > 0 && c0 ? ` (${r[i.condition] - c0})` : "")), h("td", {}, spark(n)),
        h("td", { class: "num" }, r[i.pass_ok] + "/" + r[i.pass_att]), h("td", { class: "num" }, r[i.tackles_won] + "/" + r[i.tackles_att]), h("td", { class: "num" }, r[i.shots] + (r[i.shots_on] ? ` (${r[i.shots_on]})` : "")));
    })));
}

function mvDraw() {
  const d = MV.data;
  if (!d || !d.frames || !d.frames.length) { put("mview", h("div", { class: "muted" }, "Появится с первым матчем.")); return; }
  const n = d.frames.length;
  if (MV.follow || MV.pos < 0 || MV.pos >= n) MV.pos = n - 1;
  const f = d.frames[MV.pos], card = $("mview");
  if (!card.querySelector("input")) {
    const range = h("input", { type: "range", min: "0", max: "0", value: "0", id: "mv-range", "aria-label": "Минута матча" });
    range.addEventListener("input", () => { MV.pos = +range.value; MV.follow = MV.pos === MV.data.frames.length - 1; mvStop(); mvDraw(); });
    put("mview", h("div", { id: "mv-head" }), h("div", { id: "mv-strip" }), h("div", { class: "mv-ctl" },
      h("button", { type: "button", id: "mv-play", onclick: mvPlay }, "▶ Проиграть"), range, h("span", { id: "mv-min", class: "num" })),
      h("div", { class: "mv-grid" }, h("div", { id: "mv-pitch" }), h("div", {}, h("h3", {}, "Что думает скрипт"), h("div", { id: "mv-think" }), h("h3", {}, "Решения по минутам"), h("div", { id: "mv-log" })),
        h("div", {}, h("h3", {}, "Статистика"), h("div", { id: "mv-stats" }))),
      h("h3", {}, "Наши игроки"), h("div", { id: "mv-squad", class: "mv-scroll" }));
  }
  const r = $("mv-range");
  r.max = String(n - 1); r.value = String(MV.pos); r.disabled = n < 2;
  $("mv-play").disabled = n < 2;
  $("mv-min").textContent = f.min + "′" + (n < 2 ? " · записан только конец матча" : "");
  put("mv-head", h("div", { class: "mv-score" }, h("span", { class: d.us === 0 ? "us" : "them" }, d.home), h("b", { class: "num" }, f.score[0] + " : " + f.score[1]),
    h("span", { class: d.us === 1 ? "us" : "them" }, d.away), h("span", { class: "muted" }, (d.broken ? d.broken + ", " : d.live ? "● идёт, " : "окончен, ") + fmtDate(d.date) + (d.tactic ? " · " + d.tactic : ""))));
  put("mv-strip", mvStrip(d, MV.pos));
  put("mv-pitch", mvPitch(d, f));
  put("mv-think", mvThink(f));
  put("mv-log", mvLog(d, f));
  put("mv-stats", mvStats(d, f));
  put("mv-squad", mvSquad(d, MV.pos));
}

function mvStop() { if (MV.timer) { clearInterval(MV.timer); MV.timer = null; const b = $("mv-play"); if (b) b.textContent = "▶ Проиграть"; } }
function mvPlay() {
  if (MV.timer) return mvStop();
  if (MV.pos >= MV.data.frames.length - 1) MV.pos = 0;
  MV.follow = false;
  $("mv-play").textContent = "❚❚ Пауза";
  MV.timer = setInterval(() => {
    if (MV.pos >= MV.data.frames.length - 1) { MV.follow = true; return mvStop(); }
    MV.pos++; mvDraw();
  }, 600);
  mvDraw();
}

function mvNow(n) {
  const el = $("mv-now");
  if (!el) return;
  if (!n) { el.textContent = ""; return; }
  const quiet = n.ago > 120;
  el.className = "mv-now" + (quiet ? " quiet" : "");
  el.textContent = `${quiet ? "○ Тишина" : "● Сейчас"} · в игре ${fmtDate(n.date)} · ${n.text} · ${n.ago < 60 ? n.ago + " с" : Math.round(n.ago / 60) + " мин"} назад`;
}

async function mvPoll() {
  try {
    const r = await (await fetch("/api/match?v=" + encodeURIComponent(MV.stamp))).json();
    mvNow(r.now);
    if (r.now && typeof setGameDay === "function") setGameDay(r.now.date);
    if (!r.same) {
      const fresh = !MV.data || !r.match || r.match.date !== MV.data.date;
      MV.data = r.match; MV.stamp = r.stamp;
      if (fresh) { MV.follow = true; MV.pos = -1; }
      mvDraw();
    }
  } catch (e) { /* сервер перезапускается — попробуем снова */ }
  setTimeout(mvPoll, MV.data && MV.data.live ? 1500 : 3000);
}
