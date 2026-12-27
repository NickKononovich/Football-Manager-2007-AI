"use strict";
/* Вкладка «Позиция» (пользователь 16.12.2010): таблица лиги, сетка Кубка Беларуси, группа и сетка еврокубка; на — коротко, где мы.
   Данные — state.table, state.cup, state.euro (engine/euro_table.py через export_state). */
const POS_US = "Baranovichi";
const POS_FULL = { "Финал": "финал", "1/2": "полуфинал", "1/4": "четвертьфинал" };
const posStage = (n) => POS_FULL[n] || (/^[А-Я]/.test(n) ? n.toLowerCase() : null) || (/^1\//.test(n) ? `${n} финала` : n);
const posDay = (d) => `${d.slice(8)}.${d.slice(5, 7)}`;

function posLeague(t) {
  if (!t || !(t.rows || []).length) return null;
  const me = t.rows.find((r) => r.me), lead = t.rows[0], next = t.rows[1];
  if (!me || !t.played) return { big: "сезон ещё не начался", sub: "" };
  return { big: `${me.pos}-е место, ${me.pts} очка`.replace(/(\d+) очка$/, (_, n) => `${n} ${posPts(+n)}`), sub: me.pos === 1 ? `отрыв от второго ${me.pts - next.pts}` : `первый — ${lead.club}, у него ${lead.pts}` };
}
function posPts(n) { const a = n % 10, b = n % 100; return a === 1 && b !== 11 ? "очко" : a > 1 && a < 5 && (b < 12 || b > 14) ? "очка" : "очков"; }

function posNow(b) {                                              // последний раунд, где есть пары: {name, tie}
  const r = [...(b || [])].reverse().find((x) => x.ties.some(Boolean));
  return r ? { name: r.name, tie: r.ties.find((t) => t && t.me) } : null;
}
function posTie1(t) {                                             // {статус словами, подробности}
  const opp = t.a === POS_US ? t.b : t.a, ours = (x) => (t.a === POS_US ? x : [...x].reverse()).join(":");
  const when = t.legs.filter((x) => !x.score).map((x) => `${posDay(x.date)} ${x.home === POS_US ? "дома" : "в гостях"}`).join(" и ");
  if (t.win) return { status: t.win === POS_US ? "выиграли" : "проиграли", sub: opp + (t.sum ? `, по сумме ${ours(t.sum)}` : "") };
  if (!t.sum) return { status: "ещё не сыгран", sub: `${opp}: ${when}` };
  return { status: when ? `первый матч ${ours(t.sum)}` : `сыгран, ${ours(t.sum)}`, sub: `${opp}` + (when ? `, ответный ${when}` : "") };
}
function posCup(c) {
  if (!c) return null;
  if (c.wait) return { big: "ещё не вступили", sub: c.note };       // 22.06.2011: новый розыгрыш начали нижние лиги, а писали «выбыли»
  const rounds = c.bracket || [], n = posNow(rounds);
  if (n && n.tie) { const x = posTie1(n.tie); return { big: `${posStage(n.name)}, ${x.status}`, sub: x.sub }; }
  if (n) {                                                        // нас в последнем раунде нет: где проиграли
    const out = [...rounds].reverse().map((r) => ({ name: r.name, tie: r.ties.find((t) => t && t.me) })).find((x) => x.tie);
    return { big: out ? `выбыли, ${posStage(out.name)}` : "выбыли", sub: out ? posTie1(out.tie).sub : `доигрывают без нас, сейчас ${posStage(n.name)}` };
  }
  const me = (c.rows || []).find((r) => r.me);
  return me ? { big: `группа, ${me.pos}-е место, ${me.pts} ${posPts(me.pts)}`, sub: c.note } : { big: c.note, sub: "" };
}

// ---------- «Клуб»: коротко ----------
function renderTiles(st) {
  const row = (name, x) => x && h("li", {}, h("span", { class: "muted" }, name), h("span", {}, h("b", {}, x.big), x.sub ? h("span", { class: "muted" }, x.sub) : null));
  const items = [row("Лига", posLeague(st.table)), row("Кубок Беларуси", posCup(st.cup)), row(st.euro ? st.euro.title : "", posCup(st.euro))].filter(Boolean);
  if (!items.length) { put("tiles", h("div", { class: "empty" }, "Нет данных: игра не подключена")); return; }
  put("tiles", h("h2", {}, "Где мы сейчас"), h("ul", { class: "pos-now" }, items), h("a", { href: "#position" }, "Таблица и сетки"));
}

// ---------- «Позиция» ----------
function posTable(rows, cut) {
  const n = (v) => h("td", { class: "num" }, v);
  return h("table", { class: "standings keep" },
    h("thead", {}, h("tr", {}, h("th", { class: "num" }, "№"), h("th", {}, "Клуб"), ["И", "Мячи", "±", "Очки"].map((x) => h("th", { class: "num" }, x)))),
    h("tbody", {}, rows.map((r) => h("tr", { class: `${r.me ? "me" : ""} ${cut === r.pos ? "cut" : ""}`.trim() || null },
      n(r.pos), h("td", {}, r.club), n(r.p), n(`${r.gf}:${r.ga}`), n((r.gd > 0 ? "+" : "") + r.gd), h("td", { class: "num pts" }, r.pts)))));
}
function posTie(t) {
  if (!t) return h("div", { class: "br-tie br-wait" }, h("div", {}, "—"), h("div", {}, "—"));
  const side = (c, i) => h("div", { class: `br-side ${t.win === c ? "win" : t.win ? "lost" : ""} ${c === POS_US ? "us" : ""}` }, h("span", {}, c), h("b", {}, t.sum ? t.sum[i] : ""));
  const legs = t.legs.map((x) => (x.score ? (x.home === t.a ? x.score : [...x.score].reverse()).join(":") : posDay(x.date))).join(" · ");
  return h("div", { class: `br-tie ${t.me ? "br-me" : ""} ${t.me && !t.win ? "br-live" : ""}` }, side(t.a, 0), side(t.b, 1), h("div", { class: "br-legs" }, legs));
}
let POS_AT = {};                                                 // куда пользователь сдвинул сетку: перерисовка места не сбивает
function posBracket(b, id) {
  const box = h("div", { class: "br", tabindex: "0", role: "group", "aria-label": "Сетка турнира, листается влево и вправо" }, b.map((r, k) => {
    const next = b[k + 1];
    const body = r.past
      ? h("div", { class: "br-col br-past" }, r.place ? h("div", { class: "br-tie br-me" }, h("div", { class: "br-side us" }, h("span", {}, `${r.place}-е место`), h("b", {}, `${r.pts} ${posPts(r.pts)}`)), h("div", { class: "br-legs" }, "таблица выше")) : posTie(r.ties[0]))
      : h("div", { class: "br-col" }, r.ties.map((t, i) => {
        const on = !r.flat && t && t.win && next && next.ties[i >> 1] && [next.ties[i >> 1].a, next.ties[i >> 1].b].includes(t.win);
        return h("div", { class: `br-slot ${on ? "on" : ""} ${on && t.win === POS_US ? "path" : ""}` }, posTie(t));
      }));
    return h("div", { class: `br-round ${r.past ? "br-was" : ""} ${r.flat ? "br-flat" : ""}`, style: `--k:${k}` }, h("div", { class: "br-name" }, posStage(r.name).replace(/^./, (c) => c.toUpperCase())), body);
  }));
  let goal = null, rest = 0;
  const step = (d) => {                                           // ровно к началу соседнего раунда
    const at = [...box.children].map((c) => c.offsetLeft - box.offsetLeft - 8), x = goal == null ? box.scrollLeft : goal;      // нажали дважды подряд — от цели, а не с полпути
    const to = d > 0 ? at.find((v) => v > x + 6) : [...at].reverse().find((v) => v < x - 6);
    goal = Math.min(box.scrollWidth - box.clientWidth, to == null ? (d > 0 ? box.scrollWidth : 0) : Math.max(0, to));
    POS_AT[id] = goal;
    box.scrollTo({ left: goal, behavior: "smooth" });
    clearTimeout(rest); rest = setTimeout(() => { goal = null; if (Math.abs(box.scrollLeft - POS_AT[id]) > 4) box.scrollLeft = POS_AT[id]; }, 700);
  };
  const prev = h("button", { type: "button", class: "br-btn", "aria-label": "Предыдущий раунд", onclick: () => step(-1) }, "‹");
  const fwd = h("button", { type: "button", class: "br-btn", "aria-label": "Следующий раунд", onclick: () => step(1) }, "›");
  const edge = () => { prev.disabled = box.scrollLeft < 4; fwd.disabled = box.scrollLeft + box.clientWidth > box.scrollWidth - 4; };
  box.addEventListener("scroll", () => { if (box.clientWidth) { if (goal == null) POS_AT[id] = box.scrollLeft; edge(); } });
  let from = null;                                                // мышью — перетаскивание; пальцем листает сам браузер
  box.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse") { from = [e.clientX, box.scrollLeft]; box.setPointerCapture(e.pointerId); box.classList.add("br-drag"); } });
  box.addEventListener("pointermove", (e) => { if (from) box.scrollLeft = from[1] - (e.clientX - from[0]); });
  ["pointerup", "pointercancel"].forEach((n) => box.addEventListener(n, () => { from = null; box.classList.remove("br-drag"); }));
  // открываемся на нынешнем раунде; вкладка может быть ещё скрыта — ждём ширину
  const now = Math.max(0, b.reduce((a, r, k) => (r.ties.some(Boolean) ? k : a), 0));
  let set = false;
  new ResizeObserver(() => {
    if (!set && box.clientWidth) { set = true; box.scrollLeft = POS_AT[id] != null ? POS_AT[id] : Math.max(0, box.children[now].offsetLeft - box.offsetLeft - 8); }
    edge();
  }).observe(box);
  return h("div", { class: "br-wrap" }, h("div", { class: "br-nav" }, prev, fwd), box);
}
function renderPosition(st) {
  const l = posLeague(st.table), c = st.cup, e = st.euro, out = [];
  const head = (title, x) => [h("h2", {}, title), x ? h("p", { class: "pos-lead" }, h("b", {}, x.big), x.sub ? ` — ${x.sub}` : "") : null];
  if (l) out.push(h("section", { class: "card" }, head((st.game || {}).league || "Лига", l), posTable(st.table.rows)));
  if (e) {
    out.push(h("section", { class: "card" }, head(e.title, posCup(e)),
      e.rows.length ? [h("h3", {}, "Группа"), posTable(e.rows, e.places),
        h("ul", { class: "euro-matches" }, e.matches.filter((m) => e.rows.some((r) => r.club === m.opponent)).map((m) => h("li", {}, h("span", { class: "muted" }, posDay(m.date)),
          h("span", {}, `${m.opponent} ${m.home ? "дома" : "в гостях"}`), h("b", {}, m.gf == null ? "впереди" : `${m.gf}:${m.ga}`))))] : null));
  }
  if (e && e.bracket) out.push(h("section", { class: "card pos-wide" }, h("h2", {}, `${e.title}: плей-офф`),
    e.drawn ? null : h("p", { class: "hint" }, "Жеребьёвки ещё не было."), posBracket(e.bracket, "euro")));
  if (c) out.push(h("section", { class: "card pos-wide" }, head(c.title, posCup(c)), c.bracket ? posBracket(c.bracket, "cup") : null));
  put("position", ...(out.length ? out : [h("div", { class: "empty" }, "Нет данных: игра не подключена")]));
}
