"use strict";
/* Вкладка «Расписание» (пользователь 22.12.2026): все матчи сезона — сыгранные со счётом и будущие.
   Данные — engine/schedule.py → data/schedule.json → /api/schedule. */
const SCH_COMP = { BLR_HIGHEST: "Высшая лига", BLR_CUP: "Кубок Беларуси", BLR_SUPER_CUP: "Суперкубок", EUR_UEFA_CUP: "Кубок УЕФА",
  EUR_CHAMPIONS_LEAGUE: "Лига чемпионов", FRIENDLY_COMP: "Товарищеский", FRIENDLY: "Товарищеский" };
const SCH_RES = { W: ["Победа", "sch-w"], D: ["Ничья", "sch-d"], L: ["Поражение", "sch-l"] };

function schDate(iso) {
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

function renderSchedule(d) {
  const all = (d && d.matches) || [];
  if (!all.length) { put("schedule", h("p", { class: "muted" }, "Расписания ещё нет — появится в ближайший игровой день.")); return; }
  const comps = [...new Set(all.map((m) => m.comp))];
  let pick = SCH_STATE.pick;
  const body = h("tbody", {});
  const sum = h("p", { class: "muted" });
  const draw = () => {
    const ms = all.filter((m) => pick === "all" || m.comp === pick);
    const played = ms.filter((m) => m.played && m.result);
    const c = (r) => played.filter((m) => m.result === r).length;
    sum.textContent = `Сезон ${d.season}, сегодня в игре ${schDate(d.date)}. Матчей ${ms.length}: сыграно ${played.length} ` +
      `(победы ${c("W")}, ничьи ${c("D")}, поражения ${c("L")}), впереди ${ms.length - played.length}.`;
    let nextMarked = false;
    body.replaceChildren(...ms.map((m) => {
      const isNext = !m.played && !nextMarked && (nextMarked = true);
      const res = SCH_RES[m.result];
      return h("tr", { class: (m.played ? "" : "sch-future ") + (isNext ? "sch-next" : "") },
        h("td", {}, schDate(m.date)),
        h("td", {}, SCH_COMP[m.comp] || m.comp || "—"),
        h("td", {}, m.home ? "дома" : "в гостях"),
        h("td", {}, m.opponent || "—"),
        h("td", { class: res ? res[1] : "" }, m.score || (isNext ? "следующий" : "—")),     // счёт первого матча в календаре — со стороны хозяев, путал; первый матч и так в списке
        h("td", { class: res ? res[1] : "muted" }, res ? res[0] : ""));
    }));
  };
  const filt = h("div", { class: "sch-filter" }, [["all", "Все турниры"], ...comps.map((c) => [c, SCH_COMP[c] || c])].map(([k, t]) => {
    const b = h("button", { type: "button", class: "chip" }, t);
    b.addEventListener("click", () => { pick = SCH_STATE.pick = k; filt.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); draw(); });
    if (k === pick) b.classList.add("on");
    return b;
  }));
  // 22.12.2026 (пользователь):
  // список в своей прокрутке, при открытии вкладки и после смены фильтра — к текущему матчу (пара сыгранных видна сверху)
  const box = h("div", { class: "sch-scroll" }, h("table", { class: "tbl keep" },
    h("thead", {}, h("tr", {}, ["Дата", "Турнир", "Где", "Соперник", "Счёт", "Итог"].map((t) => h("th", {}, t)))), body));
  const toNow = () => {
    const rows = [...body.children];
    const i = rows.findIndex((r) => r.classList.contains("sch-next"));
    const at = rows[Math.max(0, (i < 0 ? rows.length : i) - 3)];
    if (at && box.clientHeight) box.scrollTop = at.offsetTop - (box.querySelector("thead")?.offsetHeight || 0);
  };
  let shown = false;
  new ResizeObserver(() => { if (box.clientHeight && !shown) { shown = true; toNow(); } else if (!box.clientHeight) shown = false; }).observe(box);
  filt.addEventListener("click", () => setTimeout(toNow, 0));
  box.addEventListener("scroll", () => { SCH_STATE.scroll = box.scrollTop; });
  put("schedule", sum, filt, box);
  draw();
  // обновление данных: тот же следующий матч — оставляем, где листал; сыгран новый матч — снова к текущему
  const nxt = (all.find((m) => !m.played) || {}).date || "";
  if (SCH_STATE.next === nxt && SCH_STATE.scroll != null) box.scrollTop = SCH_STATE.scroll; else toNow();
  SCH_STATE.next = nxt;
}

// 22.12.2026 (пользователь): запрос каждые 30 с, перерисовка — только если данные новые
const SCH_STATE = { pick: "all", scroll: null, next: null, raw: "" };
async function scheduleLoad() {
  try {
    const raw = await (await fetch("/api/schedule", { cache: "no-store" })).text();
    if (raw !== SCH_STATE.raw) { SCH_STATE.raw = raw; renderSchedule(JSON.parse(raw)); }
  } catch (e) { /* пульт перезапускается — попробуем позже */ }
  setTimeout(scheduleLoad, 30000);
}
scheduleLoad();
