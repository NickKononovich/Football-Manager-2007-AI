// Вкладка «Менеджер»: профиль пользователя из игры (engine/manager_card.py). Пользователь 16.12.
(function () {
  const ACH = [[/Finished (\d+)\w* in Belarusian First League/, (m) => `${m[1]}-е место в Первой лиге`], [/Finished (\d+)\w* in Belarusian Highest League/, (m) => `${m[1]}-е место в Высшей лиге`],
    [/Promotion from Belarusian First League/, () => "Вышли в Высшую лигу"], [/Won Belarusian Highest League/, () => "Чемпионы Беларуси"], [/Won Belarusian Cup$/, () => "Кубок Беларуси"],
    [/Knocked out in Belarusian Cup (.+)/, (m) => "Вылетели из Кубка: " + round(m[1])], [/Won in Belarusian Cup (.+)/, (m) => "Прошли в Кубке: " + round(m[1])]];
  const round = (s) => ({ "First Round": "первый круг", "Second Round": "второй круг", "Third Round": "третий круг", "Quarter Final": "четвертьфинал", "Semi Final": "полуфинал", "Final": "финал" }[s] || s);
  const ach = (s) => { for (const [r, f] of ACH) { const m = s.match(r); if (m) return f(m); } return s; };
  const WHY = { "Дисциплина": "как строго спрашиваете с игроков", "Верность тактике": "как редко меняете схему", "Контроль денег": "как бережно тратите",
    "Сам вникает в дела": "сколько делаете сами, а не помощники", "Верность клубу и игрокам": "как держитесь за клуб и людей", "Упор на своих игроков": "как часто берёте игроков своей страны" };
  let lastKey = "";
  function meter(name, v, max, right, note) {
    return h("div", { class: "cl-base" }, h("div", { class: "cl-row" }, h("b", {}, name), h("span", {}, right)),
      h("div", { class: "cl-bar", role: "img", "aria-label": `${name}: ${right}` }, h("i", { style: `width:${Math.max(1, Math.round(v / max * 100))}%` })),
      note ? h("div", { class: "muted" }, note) : null);
  }
  function render(c) {
    if (!c || !c.name) return put("me", h("p", { class: "muted" }, "Данные появятся после обновления скрипта."));
    const fact = (name, value, note) => h("div", { class: "cl-fact" }, h("span", { class: "muted" }, name), h("b", {}, value ?? "—"), note ? h("span", { class: "muted" }, note) : null);
    const num = (v) => Number(v).toLocaleString("ru-RU"), s = c.stats, r = c.reputation, per = (v) => s.played ? (v / s.played).toFixed(1).replace(".", ",") : "—";
    const was = (c.track || []).find((x) => x.date !== c.date), diff = was ? r.now - was.rep : 0;
    put("me",
      h("p", {}, h("b", {}, c.name), ` · Барановичи, ${meSince(c)}`),
      h("h3", {}, "Репутация"),
      meter("В стране", r.now, 10000, `${num(r.now)} из 10 000`, (r.word ? r.word[0].toUpperCase() + r.word.slice(1) : "") + (was ? `${r.word ? ". " : ""}С ${fmtDate(was.date)}: ${diff >= 0 ? "+" : "−"}${num(Math.abs(diff))}` : "")),
      meter("В мире", r.world, 10000, `${num(r.world)} из 10 000`),
      h("h3", {}, "Что о вас думают"),
      h("div", { class: "cl-facts" },
        fact("Доверие совета", c.trust && c.trust.board != null ? `${c.trust.board} из 100` : "—"),
        fact("Доверие болельщиков", c.trust && c.trust.fans != null ? `${c.trust.fans} из 100` : "—")),
      h("h3", {}, "Характеристики"),
      c.traits.map((t) => meter(t.name, t.value, 20, `${t.value} из 20`, WHY[t.name])),
      h("h3", {}, "Матчи"),
      h("div", { class: "cl-facts" },
        fact("Сыграно", num(s.played), `побед ${s.won}, ничьих ${s.drawn}, поражений ${s.lost}`),
        fact("Побеждаем", s.played ? Math.round(s.won / s.played * 100) + " %" : "—"),
        fact("Мячи", `${s.scored}:${s.conceded}`, `за матч ${per(s.scored)} забиваем, ${per(s.conceded)} пропускаем`),
        fact("Трофеи", num(c.trophies || 0), `личных наград ${s.awards}`)),
      h("h3", {}, "Контракт и трансферы"),
      h("div", { class: "cl-facts" },
        fact("Зарплата в месяц", c.contract.wage, c.contract.end ? "контракт до " + c.contract.end : null),
        fact("Куплено игроков", num(s.bought), c.spent && c.spent !== "-" ? "потрачено " + c.spent : null),
        fact("Продано", num(s.sold), `выручено ${c.earned || "—"}; отпущено ${s.released}`)),
      h("h3", {}, "Достижения"),
      c.achievements.length ? h("ul", {}, c.achievements.map((x) => h("li", {}, ach(x)))) : h("p", { class: "muted" }, "Пока нет."),
      h("p", { class: "muted" }, `Данные игры на ${fmtDate(c.date)}. Обновляются каждые несколько игровых дней, экраны игры для этого не открываем.`));
  }
  async function poll() {
    try {
      const c = await (await fetch("/api/me")).json(), key = JSON.stringify(c);
      if (key !== lastKey) { lastKey = key; render(c); }
    } catch (e) { /* сервер перезапускается */ }
    setTimeout(poll, 15000);
  }
  poll();
})();

/* «в клубе 12 лет (4 376 дней), с 6 марта 2006» — от прихода в клуб, а не от последнего контракта */
function meSince(c) {
  const n = Number(c.days) || 0, a = n % 10, b = n % 100, y = Math.floor(n / 365.25);
  const days = `${n.toLocaleString("ru-RU")} ${a === 1 && b !== 11 ? "день" : a >= 2 && a <= 4 && (b < 12 || b > 14) ? "дня" : "дней"}`;
  const years = `${y} ${y % 10 === 1 && y % 100 !== 11 ? "год" : y % 10 >= 2 && y % 10 <= 4 && (y % 100 < 12 || y % 100 > 14) ? "года" : "лет"}`;
  return `в клубе ${y ? `${years} (${days})` : days}` + (c.joined ? `, с ${fmtDate(c.joined)}` : "");
}
