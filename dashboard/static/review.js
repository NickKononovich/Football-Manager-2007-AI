"use strict";
/* Разбор последнего матча (пользователь 12.11.2006: до 10 пунктов плохого, ниже — хорошее). */
let rvShown = "";

function rvList(cls, items, empty) {
  return items && items.length ? h("ol", { class: "rv-list " + cls }, items.map((t) => h("li", {}, t))) : h("p", { class: "muted" }, empty);
}

function rvDraw(r) {
  if (!r) return $("review").replaceChildren(h("p", { class: "muted" }, "Разбор появится после первого матча."));
  const f = r.forecast;
  $("review").replaceChildren(
    h("p", {}, h("b", {}, r.match), ` · ${fmtDate(r.date)} · ${r.result} · тактика ${r.tactic || "—"}`
      + (f ? ` · прогноз был ${f.diff > 0 ? "+" : ""}${f.diff} гола` : "")),
    h("h3", {}, "Плохо"), rvList("bad", r.causes, "Проблем в записи не видно."),
    h("h3", {}, "Хорошо"), rvList("good", r.good, "Ничего выше обычного."));
}

async function rvPoll() {
  try {
    const all = await (await fetch("/api/review")).json(), key = JSON.stringify(all[0] || null);
    if (key !== rvShown) { rvShown = key; rvDraw(all[0]); }
  } catch (e) { /* сервер перезапускается */ }
  setTimeout(rvPoll, 10000);
}
rvPoll();
