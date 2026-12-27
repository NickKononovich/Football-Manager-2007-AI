"use strict";
/* Вкладка «Клуб» (пользователь 16.12). Данные: engine/club_card.py. */
function clubDay(iso) { return new Date(iso + "T00:00:00").toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" }); }

// Сегодняшняя дата игры (приходит вместе с «что сейчас») и «через сколько» (пользователь 16.12).
let GAME_DAY = null, clubLast = null, topLast = null;
function setGameDay(iso) {
  if (!iso || iso === GAME_DAY) return;
  GAME_DAY = iso;
  const el = $("today");
  el.textContent = "Сегодня в игре " + clubDay(iso).replace(/\s*г\.$/, "");
  el.hidden = false;
  if (clubLast) renderClub(clubLast);
}
function plural(n, one, few, many) { const a = n % 10, b = n % 100; return n + " " + (a === 1 && b !== 11 ? one : a > 1 && a < 5 && (b < 12 || b > 14) ? few : many); }
function until(iso) {
  if (!GAME_DAY) return "";
  const d = Math.round((new Date(iso) - new Date(GAME_DAY)) / 864e5);
  return d <= 0 ? "уже готово, уровень обновится при следующем обновлении скрипта" : d === 1 ? "завтра" : d < 21 ? "через " + plural(d, "день", "дня", "дней")
    : d < 60 ? "через " + plural(Math.round(d / 7), "неделю", "недели", "недель") : d < 350 ? "через " + plural(Math.round(d / 30.4), "месяц", "месяца", "месяцев")
    : d < 450 ? "через год" : "через " + (Math.round(d / 36.5) / 10).toString().replace(".", ",") + " года";
}
const readyText = (iso) => `готово ${clubDay(iso).replace(/\s*г\.$/, "")}${GAME_DAY ? " — " + until(iso) : ""}`;

/* «Деньги»: сколько платим игрокам, какой потолок, что свободно (пользователь 16.12). */
function clubMoney(c, num, fact) {
  const usd = (v) => v == null ? "—" : (v < 0 ? "−$" : "$") + num(Math.abs(Math.round(v)));
  const w = c.money.wages, m = c.money.month, spend = (m.players_month || 0) + (m.staff_month || 0) + (m.other_month || 0);
  const gap = m.drift_month != null ? -m.drift_month : spend - (m.tv_month || 0), need = m.per_home_game > 0 ? Math.ceil(gap / m.per_home_game) : null;
  const table = (head, rows) => h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, head.map((t) => h("th", {}, t)))),
    h("tbody", {}, rows.map((r) => h("tr", {}, r.map((t) => h("td", {}, t))))));
  const out = [];
  if (w && w.cap) {
    const over = w.now > w.cap, max = Math.max(w.now, w.cap), pc = (v) => Math.round(v / max * 100);
    out.push(h("h3", {}, "Зарплаты игроков в месяц"),
      h("div", { class: "cl-base" },
        h("div", { class: "cl-row" }, h("b", {}, `Платим ${usd(w.now)}`), h("span", {}, `потолок совета ${usd(w.cap)}`)),
        h("div", { class: "cl-bar", role: "img", "aria-label": `платим ${usd(w.now)} при потолке ${usd(w.cap)}` },
          h("i", { style: `width:${pc(Math.min(w.now, w.cap))}%` }), over ? h("i", { class: "over", style: `width:${pc(w.now - w.cap)}%` }) : null),
        h("div", { class: over ? "cl-over" : "muted" }, over
          ? `Выше потолка на ${usd(w.now - w.cap)}. Пока так, совет не даёт нормальную зарплату ни новичкам, ни при продлении.` : `Свободно ${usd(w.room)} в месяц.`)),
      h("div", { class: "cl-facts" },
        fact("Нужным игрокам", usd(w.first), "основа и те, кого растим"),
        fact("Лишним игрокам", usd(w.spare), w.spare_n ? `${plural(w.spare_n, "игрок", "игрока", "игроков")}: продаём или увольняем` : "таких нет"),
        fact("Потолок на одного", usd(w.one), w.one_date ? `ключевому игроку (совет даёт предел по роли), по контракту от ${fmtDate(w.one_date)}` : null),
        fact("Деньги на покупки", usd(w.transfer), "выделил совет")),
      h("details", { class: "fx" }, h("summary", {}, h("span", {}, "Кому сколько платим")), h("div", { class: "fx-body" },
        table(["Игрок", "В месяц", "Контракт до", "Статус"], w.players.filter((p) => p.wage >= 60).map((p) =>
          [p.name, usd(p.wage), p.end ? p.end.slice(5, 7) + "." + p.end.slice(0, 4) : p.open ? "без срока" : "—", p.spare ? "лишний" : p.kind === "полный" ? "нужен" : "нужен, " + p.kind])),
        h("p", { class: "muted" }, `Юношеские контракты по $40 не показаны: их ${w.players.filter((p) => p.wage < 60).length}.`))));
  }
  out.push(h("h3", {}, "Доходы и расходы"),
    h("div", { class: "cl-facts" },
      fact("На счету", usd(c.money.balance), c.money.low != null ? `за год не упадёт ниже ${usd(c.money.low)}` : null),
      fact("Телеправа в месяц", usd(m.tv_month)),
      fact("С домашнего матча", usd(m.per_home_game), "после расходов на матч"),
      fact("Расходы в месяц", usd(spend), `игроки ${usd(m.players_month)}, штаб ${usd(m.staff_month)}, прочее ${usd(m.other_month)}`)),
    gap > 0 && need ? h("p", {}, `Телеправа не покрывают расходы: не хватает ${usd(gap)} в месяц. Чтобы выйти в ноль, нужно домашних матчей в месяц: ${need}. Разницу закрывают деньги спонсора.`) : null);
  const t = c.money.trade;
  if (t) out.push(h("h3", {}, "Купля-продажа игроков за карьеру"),
    h("div", { class: "cl-facts" },
      fact("Потрачено", usd(t.spent), `куплено ${plural(t.bought, "игрок", "игрока", "игроков")}`),
      fact("Выручено", usd(t.earned), `продано ${plural(t.sold, "игрок", "игрока", "игроков")}`),
      fact("Итог", usd(t.earned - t.spent), t.earned < t.spent ? "пока в минусе" : "заработали"),
      fact("Состав стоит", usd(t.squad), "оценка игры")));
  const y = c.money.year;      // прибыльны ли мы за год (пользователь 24.10.2007)
  if (y) out.push(h("h3", {}, "Год вперёд без продажи игроков"),
    h("p", {}, h("b", {}, y.result < 0 ? `Убыток ${usd(-y.result)} в год.` : `Прибыль ${usd(y.result)} в год.`),
      ` Доход ${usd(y.income)} (телеправа ${usd(y.tv)}, ${plural(y.games, "домашний матч", "домашних матча", "домашних матчей")} ${usd(y.gate)}, призовые за ${y.place}-е место ${usd(y.prize)}${y.sponsor ? `, спонсор ${usd(y.sponsor)}` : ""}${y.other > 0 ? `, прочее по факту счёта ${usd(y.other)}` : ""}), расход ${usd(y.spend)}.`),
    y.steps.length ? table(["Что поможет", "В год", "Разово"], y.steps.map((x) => [x.what[0].toUpperCase() + x.what.slice(1), "+" + usd(x.year_usd), x.once_usd ? usd(x.once_usd) : "—"])) : null,
    y.steps.length ? h("p", { class: "muted" }, `Если сделать всё: ${y.after < 0 ? "убыток " + usd(-y.after) : "прибыль " + usd(y.after)} в год.`) : null);
  if ((c.money.months || []).length)
    out.push(h("details", { class: "fx" }, h("summary", {}, h("span", {}, "Прогноз счёта по месяцам")), h("div", { class: "fx-body" },
      table(["К дате", "Домашних матчей", "На счету"], c.money.months.map((x) => [x.to.slice(8) + "." + x.to.slice(5, 7) + "." + x.to.slice(0, 4), x.home_games, usd(x.balance_usd)])),
      h("p", { class: "muted" }, "Без новых покупок и без денег нового спонсора."))));
  return out;
}

/* Что с базой: строится, когда просили, что ответили, когда следующая просьба (пользователь) */
function baseText(b, num) {
  const day = (iso) => clubDay(iso).replace(/\s*\d{4}\s*г\.$/, "").trim();
  if (b.level >= 20) return "Максимум.";
  if (b.ready) return `Строится${b.asked && b.asked.agreed ? ` с ${day(b.asked.date)}: совет согласился в тот же день` : ""}. Станет ${b.level + b.plus} из 20, ${readyText(b.ready)}.`;
  const was = b.asked ? `Просили ${day(b.asked.date)} — ${b.asked.agreed ? "совет согласился, работы уже закончены" : "отказ"}. ` : "Совет об этом ещё не просили. ";
  if (b.why) return `Сейчас не строится. ${b.why}`;
  if (b.short_gbp) return `Сейчас не строится. ${was}Не хватает $${num(Math.round(b.short_gbp * 1.9))} на счету.`;
  return `Сейчас не строится. ${was}Следующая просьба — ${b.next && GAME_DAY && b.next > GAME_DAY ? `${day(b.next)}, ${until(b.next)}: чаще раза в 20 дней совет не слушает` : "сегодня"}. Если согласится, стройка начнётся в тот же день и займёт 30–45 дней.`;
}

function renderClub(c) {
  clubLast = c;
  if (!c || !c.stadium) return put("club", h("p", { class: "muted" }, "Данные появятся после обновления скрипта."));
  const num = (v) => v == null ? "—" : Number(v).toLocaleString("ru-RU");
  const fact = (name, value, note) => h("div", { class: "cl-fact" }, h("span", { class: "muted" }, name), h("b", {}, value), note ? h("span", { class: "muted" }, note) : null);
  const bar = (b) => h("div", { class: "cl-base" },
    h("div", { class: "cl-row" }, h("b", {}, b.name[0].toUpperCase() + b.name.slice(1)), h("span", {}, b.level + " из 20")),
    h("div", { class: "cl-bar", role: "img", "aria-label": `${b.name}: ${b.level} из 20` }, h("i", { style: `width:${b.level * 5}%` }), b.plus ? h("i", { class: "next", style: `width:${b.plus * 5}%` }) : null),
    h("div", { class: "muted" }, baseText(b, num)));
  const s = c.stadium, w = s.work;
  const waits = (c.waiting || []).map((x) => h("div", { class: "cl-base" },
    h("div", { class: "cl-row" }, h("b", {}, x.what), h("span", {}, x.state + (x.cost_usd ? ` · $${num(x.cost_usd)}` : ""))),
    h("div", { class: "muted" }, x.why)));
  put("club",
    waits.length ? [h("h3", {}, "Чего ждёт скрипт"), ...waits] : null,
    h("h3", {}, "Стадион"),
    h("div", { class: "cl-facts" },
      fact("Мест сейчас", num(s.capacity), w ? `строится ещё ${num(w.seats)}${s.begun ? ` (начали ${clubDay(s.begun).replace(/\s*г\.$/, "")})` : ""}, ${readyText(w.ready)}` : "стройки нет"),
      fact("Хотят прийти", num(s.demand), `на большой матч до ${num(s.demand_max)}`)),
    stadiumExtras(s, c.money, num),
    h("h3", {}, "Базы"), c.bases.map(bar),
    clubMoney(c, num, fact),
    ...seasonsTable(c.seasons, num),
    h("h3", {}, "Рейтинги"),
    h("div", { class: "cl-facts" },
      fact("Рейтинг страны (лиги Беларуси)", `${c.league_rating} из 20`, "от него согласие игроков и персонала, деньги лиги. " + countryNeed(c.ratings, num)),
      ...((c.ratings && c.ratings.comps) || []).map((x) => fact(`Рейтинг турнира: ${x.name}`, `${x.rating} из 20`,
        `победа двигает репутацию клуба к потолку ${x.rating * 500} (рейтинг ${x.rating} × 500) — шагом, не сразу: чемпионство 2010 дало +455 (3178 → 3633). У нас ${(c.stadium && c.stadium.extras && c.stadium.extras.reputation) || "—"}. ` + compNeed(x, c.league_rating))),
      c.ratings && c.ratings.uefa ? fact("Таблица коэффициентов УЕФА", `${c.ratings.uefa.place}-е из ${c.ratings.uefa.of}`,
        `${num(c.ratings.uefa.points)} очка за 5 сезонов, в этом сезоне ${num(c.ratings.uefa.season)}; 2 места в ЛЧ — примерно от ${num(c.ratings.uefa.two_cl_from)}. ` +
        (c.ratings.uefa.next ? `Чтобы подняться: обойти ${c.ratings.uefa.next.name} — у них ${num(c.ratings.uefa.next.points)}, не хватает ${num(Math.round((c.ratings.uefa.next.points - c.ratings.uefa.points) * 100) / 100)}. ` : "") +
        (c.ratings.uefa.after ? `После этого сезона, если очков больше никто не наберёт: ${c.ratings.uefa.after.place}-е место с ${num(c.ratings.uefa.after.points)}. ` +
          (c.ratings.uefa.after.gap > 0 ? `До 15-го места, где дают 2 места в ЛЧ, не хватает ${num(c.ratings.uefa.after.gap)}; победа в группе даёт ${num(c.ratings.uefa.after.win)}. ` : "Это уже 2 места в ЛЧ. ") : "") +
        "Как набираются очки — в разделе «Формулы».") : null));
}

/* Что нужно для роста рейтинга (пользователь 19.12.2026). Страна — мод M1 раз в год (июль): +1, если за 5 сезонов набрано
   столько, сколько по кривой всей Европы соответствует рейтингу +0,75 (league_rating.need_points). Турниры — за страной (мод). */
function countryNeed(r, num) {
  const n = r && r.country_need;
  if (!n) return "";
  return `Чтобы стал ${n.rating + 1}: за 5 сезонов нужно ${num(n.need)} очка УЕФА, сейчас ${num(n.have)}. В июле уйдёт старый сезон (${num(n.drop)}) — ` +
    `значит, в этом сезоне белорусским клубам нужно набрать ${num(n.season_need)}. Ещё +1 даёт победа нашего клуба в еврокубке.`;
}
function compNeed(x, country) {
  if (x.cls === "BLR_HIGHEST") return "Равен рейтингу страны: растёт и падает вместе с ним.";
  if (x.cls === "BLR_CUP") return "Идёт за Высшей лигой в пропорции базы: 8/9 от неё.";
  if (x.cls === "BLR_FIRST") return "Идёт за Высшей лигой в пропорции базы: 5/9 от неё.";
  return "";
}

/* Как набираются очки УЕФА (пользователь 19.12.2026).
   Правила УЕФА тех лет, на которых построена таблица игры (NATION+0x194). Точный расчёт игры ещё сверяем по её же таблице. */
function uefaHow() {
  const row = (a, b) => h("tr", {}, h("td", {}, a), h("td", {}, b));
  return [h("details", { class: "fx" },
    h("summary", {}, h("span", {}, "Как набираются очки УЕФА")),
    h("div", { class: "fx-body" },
      h("p", {}, "Очки страны за сезон = все очки её клубов в еврокубках ÷ число её клубов, которые там играли. В таблицу идут 5 последних сезонов."),
      h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["За что", "Очков клубу"].map((t) => h("th", {}, t)))),
        h("tbody", {},
          row("Победа в отборочном раунде (ЛЧ и Кубок УЕФА)", "1"), row("Ничья в отборочном раунде", "0,5"),
          row("Победа в основной сетке (группа и дальше)", "2"), row("Ничья в основной сетке", "1"),
          row("Выход в групповой этап Лиги чемпионов", "+3 (бонус)"), row("Выход в 1/8 финала ЛЧ, в 1/4, в 1/2, в финал", "+1 за каждый раунд"),
          row("Выход в 1/8 финала Кубка УЕФА и дальше", "+1 за каждый раунд"),
          row("Чемпионат Европы, чемпионат мира (сборные)", "0 — в таблицу клубов не идут"))),
      h("p", { class: "muted" }, "Сборная влияет на свой рейтинг сборных, но не на места страны в Лиге чемпионов. Пример: 4 наших победы в отборе ЛЧ + выход в группу ЛЧ ≈ 4 + 3 = 7 очков клубу; если в Европе играли 4 белорусских клуба — стране +1,75 за сезон. Лиги Европы в 2012 году ещё нет — её место занимает Кубок УЕФА.")))];
}

/* Мы по сезонам (пользователь 19.12.2026):
   итог каждого сезона (последний снимок года) и сейчас; стрелка — против прошлого сезона, зелёная — лучше, красная — хуже. */
function seasonsTable(x, num) {
  if (!x || !x.cols) return [];
  const val = (v) => (v == null ? "—" : typeof v === "number" ? num(v) : v);
  const lead = (v) => (typeof v === "string" ? parseFloat(v) : v);
  // 19.12.2026 (пользователь): текущий сезон — левая колонка, прошлые — направо; стрелка — против сезона справа (предыдущего)
  const order = x.cols.map((_, i) => i).reverse();
  const cell = (r, i) => {
    const v = r.vals[i], p = i ? r.vals[i - 1] : null;
    const show = (v) => (r.about && r.about[i] && v != null ? "≈ " : "") + val(v);
    if (i === 0 || !r.better || v == null || p == null || isNaN(lead(v)) || isNaN(lead(p)) || lead(v) === lead(p)) return h("td", {}, show(v));
    const better = (lead(v) - lead(p)) * r.better > 0;
    return h("td", { class: better ? "good" : "bad" }, `${show(v)} ${better ? "▲" : "▼"}`);
  };
  const head = order.map((i) => (x.cols[i].now ? `Сейчас (${fmtDate(x.cols[i].date)})` : `Итог ${x.cols[i].year}`));
  return [h("h3", {}, "Мы по сезонам"),
    h("p", { class: "muted" }, "Слева — сегодня, правее — итоги прошлых сезонов. Стрелка — против сезона справа: зелёная — лучше, красная — хуже. Место и очки «сейчас» — посреди сезона. " +
      (x.world_of ? `Место в мире — среди всех ${num(x.world_of)} клубов игры; у прошлых сезонов оно примерное (≈): игра не хранит показатели чужих клубов за прошлые годы, поэтому тогдашние наши числа сравниваем с сегодняшними клубами.` : "")),
    h("div", { class: "mv-scroll" }, h("table", { class: "tbl keep seasons" },       // 19.12.2026 (пользователь): таблицей и на телефоне
      h("thead", {}, h("tr", {}, ["", ...head].map((t) => h("th", {}, t)))),
      h("tbody", {}, x.rows.map((r) => h("tr", r.sub ? { class: "sub" } : {}, h("td", {}, r.what), ...order.map((i) => cell(r, i)))))))];
}

/* Подогрев и крыша (пользователь 30.09.2007): есть ли, цена и чего не хватает. Условия — код игры 0x765DD0, engine/stadium_extras.py. */
function stadiumExtras(s, money, num) {
  const x = s.extras;
  if (!x) return [];
  const usd = (v) => "$" + num(Math.round(v)), n = x.need;
  const row = (what, now, want) => h("tr", {}, h("td", {}, what), h("td", {}, now), h("td", { class: "muted" }, want));
  return [h("details", { class: "fx" },
    h("summary", {}, h("span", {}, `Подогрев поля: ${x.heating ? "есть" : "нет"}. Крыша: ${x.roof ? "есть" : "нет"}`)),
    h("div", { class: "fx-body" },
      x.heating ? null : [
        h("p", {}, `Подогрев стоит ${usd(x.heating_usd)}. Совет ставит его сам, когда выполнены все три условия:`),
        h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["", "Сейчас", "Нужно"].map((t) => h("th", {}, t)))),
          h("tbody", {}, row("На счету", usd(money.balance), "от " + usd(n.cash)), row("Репутация клуба", num(x.reputation), "от " + num(n.reputation)),
            row("Мест на стадионе", num(s.capacity), "от " + num(n.seats)))),
        h("p", { class: "muted" }, "Раньше он появится, только если его потребует турнир. Пользы для игры в коде не нашлось, а содержание стадиона дорожает на 10 %.")],
      x.roof ? null : h("p", {}, `Крыша стоит ${usd(x.roof_usd)}. Она бывает только на новом стадионе: репутация выше ${num(n.roof_reputation)} и удача, один шанс из трёх. Содержание стадиона с ней дороже на 25 %.`)))];
}

function renderTop(r) {
  if (!r || !r.items) return put("improve", h("p", { class: "muted" }, "Список появится после обновления скрипта."));
  $("improve-hint").textContent = `Посчитано на ${fmtDate(r.date)} по данным игры. Порядок — от самого большого отставания от цели; решённое из списка уходит само.`;
  put("improve", h("ol", { class: "im-list" }, r.items.map((x) => h("li", {},
    h("div", { class: "cl-row" }, h("b", {}, x.what), h("span", { class: "muted" }, `отставание ${Math.round(x.lack * 100)} %`)),
    h("div", { class: "cl-bar", role: "img", "aria-label": `пройдено ${Math.round((1 - x.lack) * 100)} %` }, h("i", { style: `width:${Math.round((1 - x.lack) * 100)}%` })),
    h("div", {}, "Сейчас: " + x.now + ". Цель: " + x.goal + "."),
    h("div", { class: "muted" }, "Зачем: " + x.why + "."),
    h("div", { class: "muted" }, "Скрипт: " + x.does + ".")))));
}

function renderReserves(r) {
  if (!r || !r.players) return put("reserves", h("p", { class: "muted" }, "Данные появятся после обновления скрипта."));
  const game = (g) => `${fmtDate(g.date)} ${g.home ? "дома" : "в гостях"} ${g.opponent}` + (g.score ? ` ${g.score}` : "");
  put("reserves",
    h("p", {}, h("b", {}, "Сыграли: "), r.played.slice(-6).map(game).join("; ") || "ещё нет"),
    h("p", { class: "muted" }, "Дальше: " + (r.next.map(game).join("; ") || "матчей нет")),
    h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Игрок", "Возр.", "Роль", "Уровень", "Потолок", "Матчей", "Голов", "Средняя"].map((t) => h("th", {}, t)))),
      h("tbody", {}, r.players.map((p) => h("tr", {}, h("td", {}, p.name + (p.injured ? " (травма)" : "")), h("td", {}, p.age), h("td", {}, p.role), h("td", {}, p.ca), h("td", {}, p.pa),
        h("td", {}, p.games), h("td", {}, p.goals), h("td", {}, p.rating ? String(p.rating).replace(".", ",") : "—"))))));
}

let clubShown = "", topShown = "", resShown = "";
async function clubPoll() {
  try {
    const t = await (await fetch("/api/improve")).json(), k = JSON.stringify(t);
    if (k !== topShown) { topShown = k; renderTop(t); }
    const r = await (await fetch("/api/reserves")).json(), rk = JSON.stringify(r);
    if (rk !== resShown) { resShown = rk; renderReserves(r); }
    const c = await (await fetch("/api/club")).json(), key = JSON.stringify(c);
    if (key !== clubShown) { clubShown = key; renderClub(c); }
  } catch (e) { /* сервер перезапускается */ }
  setTimeout(clubPoll, 10000);
}
clubPoll();

/* Пауза (пользователь 16.12). Кнопка — только на этом компьютере, с телефона видно состояние. */
const PAUSE_LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
async function pausePoll(send) {
  const box = $("pause");
  try {
    if (send !== undefined) await fetch("/api/pause", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: send }) });
    const p = await (await fetch("/api/pause")).json();
    const text = p.paused ? "Игра на паузе: можно смотреть всё, что хочешь." : p.asked ? "Ставлю на паузу. Если идёт матч, остановлюсь после него." : "Скрипт сейчас играет.";
    const btn = PAUSE_LOCAL ? h("button", { type: "button", class: "pause-btn" }, p.asked ? "Продолжить игру" : "Пауза, хочу посмотреть игру") : null;
    if (btn) btn.addEventListener("click", () => pausePoll(!p.asked));
    if (box.dataset.k !== JSON.stringify(p)) { box.dataset.k = JSON.stringify(p); box.replaceChildren(...[btn, h("span", {}, text)].filter(Boolean)); box.hidden = !PAUSE_LOCAL && !p.asked; }
  } catch (e) { /* сервер перезапускается */ }
  if (send === undefined) setTimeout(pausePoll, 3000);
}
pausePoll();
