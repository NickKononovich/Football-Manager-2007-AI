"use strict";
/* Вкладка «Рейтинги» (пользователь 22.12.2026): по каждой стране — рейтинг страны, очки УЕФА, высшая лига и её рейтинг; изменение с первого снимка.
   Данные — engine/world_ratings.py → data/world_ratings.json → /api/world. */
function wDelta(now, was) {
  if (now == null || was == null || now === was) return "";
  const d = Math.round((now - was) * 100) / 100;
  return h("span", { class: d > 0 ? "w-up" : "w-down" }, (d > 0 ? " ▲" : " ▼") + Math.abs(d).toString().replace(".", ","));
}

function renderWorld(d) {
  const snaps = (d && d.snaps) || [];
  if (!snaps.length) { put("world", h("p", { class: "muted" }, "Снимков ещё нет — первый будет в ближайшую игровую неделю.")); return; }
  const last = snaps[snaps.length - 1], first = snaps[0];
  // 23.12.2026 (пользователь): стрелки считались с марта 2006 и выглядели скачком на 4–5 → изменение за последний год:
  // от последнего снимка до 15 июня того года, когда рейтинги обновились; вся история — во всплывающей подсказке
  const upd = d.when && d.when.last && d.when.last.date;
  const base = (upd && snaps.filter((s) => s.date < upd.slice(0, 4) + "-06-15").pop()) || first;
  const steps = (n) => { const out = []; let v = null;
    for (const s of snaps) { const x = (s.rows[n] || [])[0]; if (x == null) continue; out.push(v == null ? `${s.date.slice(0, 4)}: ${x}` : x !== v ? `${s.date}: ${v} → ${x}` : null); v = x; }
    return out.filter(Boolean).join("\n"); };
  let sortKey = 0, dir = -1;
  const open = new Set();
  const filter = h("input", { type: "search", placeholder: "Страна или лига…", class: "w-filter" });
  const body = h("tbody", {});
  const lv = (d.live && d.live.countries) || {};
  const cols = [["Страна", 0], ["Рейтинг страны", 1], ["Очки УЕФА (5 сезонов)", 2], ["Этот сезон (из уходящего)", 5], ["5 сезонов, если закончить сейчас", 6], ["Высшая лига", 3], ["Рейтинг лиги", 4]];
  const rowsOf = () => Object.entries(last.rows).map(([n, v]) => [n, v[0], v[1], v[2], v[3], lv[n] ? lv[n].season : null, lv[n] ? lv[n].after : null]);
  const fx = (x) => x != null ? (Math.round(x * 100) / 100).toString().replace(".", ",") : "—";
  const draw = () => {
    const q = filter.value.trim().toLowerCase();
    const rows = rowsOf().filter((r) => !q || (r[0] + " " + (r[3] || "")).toLowerCase().includes(q))
      .sort((a, b) => { const x = a[sortKey], y = b[sortKey];
        if (x == null) return 1; if (y == null) return -1;
        return (typeof x === "string" ? x.localeCompare(y, "ru") : x - y) * dir; });
    body.replaceChildren(...rows.flatMap((r) => {
      const was = base.rows[r[0]] || [];
      const all = (last.rows[r[0]] || [])[4] || [];
      const wasAll = Object.fromEntries(((base.rows[r[0]] || [])[4] || []).map((x) => [x[0], x[1]]));
      const det = open.has(r[0]) && all.length > 1 ? h("tr", { class: "w-leagues" }, h("td", {}, ""), h("td", { colspan: 6 },
        h("div", {}, all.map(([n, v]) => h("div", {}, `${n} — ${v}`, wDelta(v, wasAll[n])))))) : null;
      return [h("tr", { class: (r[0] === "Belarus" ? "w-home " : "") + "w-row", title: all.length > 1 ? "Щелчок — все лиги страны" : "",
                        onclick: () => { open.has(r[0]) ? open.delete(r[0]) : open.add(r[0]); draw(); } },
        h("td", {}, r[0]),
        h("td", { title: steps(r[0]) }, r[1] != null ? String(r[1]) : "—", wDelta(r[1], was[0])),
        h("td", {}, r[2] != null ? String(r[2]).replace(".", ",") : "—", wDelta(r[2], was[1])),
        // 23.12.2026 (пользователь): сезон ещё идёт — сравнивать его неполные очки с полной суммой нечестно,
        // отсюда «минус» у Англии, Испании, Италии. Сравниваем этот сезон с тем, который уйдёт из суммы: опережает — ▲, отстаёт — «пока ▼»
        h("td", { title: lv[r[0]] ? lv[r[0]].base ? `из базы игры; уйдёт сезон ${fx(lv[r[0]].drops)}` : `клубов в еврокубках ${lv[r[0]].clubs}, полуочков ${lv[r[0]].half}; уйдёт сезон ${fx(lv[r[0]].drops)}` : "" },
          fx(r[5]), lv[r[0]] && r[5] != null ? h("span", { class: "muted" }, ` из ${fx(lv[r[0]].drops)}`) : "",
          lv[r[0]] && r[5] != null && r[5] >= lv[r[0]].drops ? h("span", { class: "w-up" }, " ▲") : ""),
        h("td", { title: "сумма, если сезон закончится с нынешними очками; пока сезон идёт, она растёт" }, fx(r[6])),
        h("td", {}, r[3] || "—"),
        h("td", {}, r[4] != null ? String(r[4]) : "—", wDelta(r[4], was[3]), all.length > 1 ? h("span", { class: "muted" }, `  ▸ ещё ${all.length - 1}`) : "")), det];
    }).filter(Boolean));
  };
  const head = h("tr", {}, cols.map(([t, k]) => h("th", { class: "w-sort", onclick: () => { dir = sortKey === k ? -dir : (k === 0 || k === 3 ? 1 : -1); sortKey = k; draw(); } }, t)));
  sortKey = 1;
  put("world", wWhen(d.when), wHome(d.live), wLevels(d.levels, last, d.live), h("p", { class: "muted" }, `Снимков: ${snaps.length}, с ${first.date} по ${last.date}. Стран: ${Object.keys(last.rows).length}. Щелчок по заголовку — сортировка, по стране — все её лиги. Стрелки — изменение с ${base.date}, то есть за последнее обновление.`),
    filter, h("table", { class: "tbl" }, h("thead", {}, head), body));
  filter.addEventListener("input", draw);
  draw();
}

// 21.12.2026 (пользователь). Даты — engine/rating_dates.py
function wWhen(w) {
  if (!w || !w.rating) return null;
  const day = (s) => new Date(s + "T00:00:00").toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" }).replace(/\s*г\.$/, "");
  const word = (n) => { const a = n % 10, b = n % 100; return a === 1 && b !== 11 ? "день" : a >= 2 && a <= 4 && (b < 12 || b > 14) ? "дня" : "дней"; };
  const left = (n) => n > 0 ? `через ${n} ${word(n)}` : "сегодня";
  const card = (t, v, note) => h("div", { class: "cl-fact" }, h("div", { class: "muted" }, t), h("b", {}, v), h("div", { class: "muted" }, note));
  const l = w.last;
  return h("div", { class: "w-live" }, h("h3", {}, `Когда обновляются рейтинги (сегодня в игре ${day(w.today)})`),
    h("div", { class: "cl-facts" },
      card("Рейтинг страны, её лиг и кубков", day(w.rating.next), `${left(w.rating.days)}; раз в год, не больше чем на 1 вверх или вниз; с 2011 года сюда входит и +1 от самой игры за победу в еврокубке`),
      card("Очки УЕФА за 5 сезонов", day(w.uefa.next), `${left(w.uefa.days)}; самый старый сезон уходит, нынешний встаёт на его место`),
      card("Прошлое изменение рейтингов", l ? day(l.date) : "ещё не было", l ? `изменилось стран: ${l.countries}; Беларусь ${l.home || "без изменений"}` : "в этой карьере первое — летом"),
      card("Очки этого сезона", "каждый день", `таблица ниже — раз в неделю${w.table ? `, последняя сверка ${day(w.table)}` : ""}`)));
}

// 22.12.2026 (пользователь): живые очки УЕФА сезона и что нужно Беларуси для шага рейтинга.
// Формула игры (0xCBE460, data/probe/formula_uefa_coef.json): очки страны за сезон = очки её клубов ÷ число её клубов в ЛЧ и Кубке УЕФА.
function wHome(live) {
  if (!live || !live.home) return null;
  const hm = live.home, c = (live.countries || {})[hm.name] || {}, cl = live.club || {};
  const f = (x) => x != null ? (Math.round(x * 100) / 100).toString().replace(".", ",") : "—";
  const f3 = (x) => x != null ? x.toFixed(3).replace(".", ",") : "—";          // до тысячных, чтобы столбик сходился
  const y = Number(String(live.date).slice(0, 4)), y0 = String(live.date).slice(5) >= "06-15" ? y : y - 1,      // сезон закрывается 15 июня
     yy = (a) => `${a}/${String((a + 1) % 100).padStart(2, "0")}`;
  const cur = yy(y0), old = yy(y0 - 5);
  const line = (name, val, note, cls) => h("tr", { class: cls || "" }, h("td", {}, name, note ? h("div", { class: "muted" }, note) : ""), h("td", {}, val));
  return h("div", { class: "w-live" },
    h("h3", {}, `Беларусь: очки УЕФА этого сезона (на ${live.date})`),
    // 25.11.2010 (пользователь): было четыре отдельные карточки — теперь один расчёт
    h("table", { class: "w-balance" }, h("tbody", {},
      line("Сейчас, за 5 сезонов", f3(c.sum5), ""),
      line(`Уйдёт сезон ${old}`, "− " + f3(c.drops), "15 июня"),
      line(`Придёт сезон ${cur}`, "+ " + f3(c.season), c.clubs ? `пока столько: ${f(c.half / 2)} очков наших клубов ÷ ${c.clubs}, Барановичи дали ${cl.points ?? "—"}` : c.base ? "из базы игры" : "наших клубов в еврокубках нет"),
      line("Будет", f3(hm.after), hm.per_win ? `каждая победа наших клубов в основной стадии — ещё +${f(hm.per_win)}` : "", "w-total"),
      line(`Нужно, чтобы рейтинг страны вырос с ${hm.rating} до ${hm.rating + 1}`, f3(hm.need_sum5),
        hm.gap > 0 ? `не хватает ${f3(hm.gap)}` + (hm.wins_more ? ` — это ≈ ${hm.wins_more} побед` : "") : `хватает, запас ${f3(hm.after - hm.need_sum5)}`, hm.gap > 0 ? "w-lack" : "w-enough"))),
    h("p", { class: "hint" }, "Как игра считает: победа в основной стадии — 2 очка клубу, ничья — 1; в квалификации клубу 0, стране половина. " +
      "Выход в 1/16, 1/4, 1/2 и финал — +1. Групповой этап ЛЧ — +3 сразу. Очки страны за сезон = сумма очков её клубов ÷ число её клубов в еврокубках" +
      `${hm.per_win ? ` (сейчас одна наша победа даёт Беларуси +${f(hm.per_win)})` : ""}. Сезон закрывается 15 июня: самый старый из 5 сезонов уходит, этот встаёт на его место; ` +
      "после 1 июля мод двигает рейтинг страны на 1 к заслуженному по этой сумме."));
}

// 23.12.2026 (пользователь). Пороги — league_rating.levels()
function wLevels(levels, last, live) {
  if (!levels || !levels.length) return null;
  const f = (x) => x.toFixed(2).replace(".", ",");
  const hm = (live && live.home) || {}, lv = (live && live.countries) || {}, own = lv[hm.name] || {};
  // 23.12.2026 (пользователь): считали по закрытым сезонам (10,38), а рейтинг в июле
  // решает сумма после 15 июня (16,88 — строка «Будет»). С 15 июня до проверки 1 июля эта сумма уже закрыта — берём её саму
  const closed = own.sum5 != null ? own.sum5 : (last.rows[hm.name] || [])[1];
  const md = String((live && live.date) || "").slice(5), ahead = hm.after != null && !(md >= "06-15" && md <= "07-01");
  const sum = ahead ? hm.after : closed;
  const at = {};                                          // страны Европы с этим рейтингом, сильные по очкам — первыми
  for (const [n, v] of Object.entries(last.rows)) if (v[1] != null) (at[v[0]] = at[v[0]] || []).push([n, v[1]]);
  const reach = sum == null ? null : Math.max(...levels.filter((l) => l.up <= sum).map((l) => l.n));
  const rows = levels.slice().reverse().map((l) => {
    const who = (at[l.n] || []).sort((a, b) => b[1] - a[1]).map((x) => x[0]);
    const now = l.n === hm.rating, lack = sum != null ? l.up - sum : null;
    const us = sum == null ? "—" : now ? "сейчас здесь" : l.n < hm.rating ? "пройдено" : lack <= 0 ? "очков хватает"
      : `ещё ${f(lack)}` + (hm.per_win ? ` (побед: ≈ ${Math.ceil(lack / hm.per_win)})` : "");
    return h("tr", { class: now ? "w-home w-now" : "" },
      h("td", {}, l.n === 16 ? "16 — богатая страна" : l.n === 8 ? "8 — средняя страна" : String(l.n)), h("td", {}, l.up ? f(l.up) : "0"), h("td", {}, l.keep == null ? "ниже не бывает" : `${f(l.keep)} и меньше`),
      h("td", { class: l.n > hm.rating && lack <= 0 ? "w-up" : "" }, us),
      h("td", {}, String(l.n * 500)),
      h("td", { title: who.join(", ") }, who.length ? who.slice(0, 3).join(", ") + (who.length > 3 ? ` и ещё ${who.length - 3}` : "") : "—"));
  });
  const have = `Рейтинг Беларуси — ${hm.rating}. ` + (ahead ? `15 июня у неё будет ${f(sum)} очка, если больше ничего не набрать (сейчас, по закрытым сезонам, — ${f(closed)}).` : `Очков — ${f(sum)}.`);
  const word = hm.rating == null || reach == null ? "" : reach > hm.rating
    ? `${have} Этого хватает до рейтинга ${reach}, но он растёт не больше чем на 1 в год: в ближайшем июле станет ${hm.rating + 1}, дальше — если очки удержатся.`
    : `${have} Чтобы рейтинг вырос, нужно больше очков.`;
  return h("div", { class: "w-live" }, h("h3", {}, "Сколько очков УЕФА нужно для каждого рейтинга"),
    word ? h("p", {}, word) : "",
    h("div", { class: "w-scroll" }, h("table", { class: "tbl w-levels" },
      h("thead", {}, h("tr", {}, ["Рейтинг страны", "Очков, чтобы подняться", "Очков, при которых снизят", ahead ? "Беларуси не хватает (к 15 июня)" : "Беларуси не хватает", "Репутация клуба за титул, до", "Кто сейчас здесь"].map((t) => h("th", {}, t)))),
      h("tbody", {}, rows))),
    h("p", { class: "hint" }, "С рейтинга 8 бедная страна становится средней, с 16 — богатой; это навсегда, даже если рейтинг потом упадёт (правило для всех стран). Богатая страна: игроки из богатых стран перестают отказывать сразу, " +
      "но стройка стадиона и содержание баз вдвое дороже. Доля от телевидения в Лиге чемпионов — вдвое больше."),
    h("p", { class: "hint" }, "Очки — сумма за 5 закрытых сезонов. Проверка раз в год, 1 июля: рейтинг меняется не больше чем на 1, даже если очков хватает на несколько уровней. " +
      "К сумме добавляются очки Интертото (обычно десятые доли). Рейтинг высшей лиги равен рейтингу страны; титул в ней поднимает репутацию клуба не выше числа в таблице."));
}

// 23.12.2026 (пользователь): данные загружались один раз — новая карьера записала первый снимок
// позже, чем открыли страницу. Теперь опрос раз в минуту, перерисовка только при новых данных
let worldRaw = "";
async function worldLoad() {
  try {
    const raw = await (await fetch("/api/world", { cache: "no-store" })).text();
    if (raw !== worldRaw) { worldRaw = raw; renderWorld(JSON.parse(raw)); }
  } catch (e) { /* пульт перезапускается */ }
  setTimeout(worldLoad, 60000);
}
worldLoad();
