// 17.07.2011 (пользователь): data/price_tags.json — engine/price_matrix.py
const pMoney = (v) => v == null ? "—" : v >= 1e6 ? `$${(v / 1e6).toFixed(1).replace(".", ",")} млн` : `$${Math.round(v / 1000)} тыс.`;

function renderPrices(d) {
  const box = document.getElementById("prices");
  if (!d || !d.table) { box.replaceChildren(h("p", { class: "hint" }, "Матрица ещё не посчитана.")); return; }
  const matrix = h("div", { class: "w-scroll" }, h("table", { class: "tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "Уровень"), ...d.ages.map((a) => h("th", { class: "r" }, `${a} лет`)))),
    h("tbody", {}, d.table.map((r) => h("tr", {}, h("td", {}, String(r.ca)), ...r.usd.map((v) => h("td", { class: "r" }, pMoney(v))))))));
  const heads = ["Возраст", "Уровень", "Потолок", "Оценка игры", "Наш минимум", "Просим сначала"];
  const ours = h("div", { class: "w-scroll" }, h("table", { class: "tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "Наш игрок"), ...heads.map((t) => h("th", { class: "r" }, t)))),
    h("tbody", {}, d.players.map((p) => {
      const low = Math.max(p.value || 0, p.tag || 0);
      return h("tr", {}, h("td", {}, p.name), ...[p.age, p.ca, p.pa].map((v) => h("td", { class: "r" }, String(v))),
        ...[p.value, low, low * 1.4].map((v) => h("td", { class: "r" }, pMoney(v))));
    }))));
  const day = d.world.split("-").reverse().join(".");
  box.replaceChildren(
    h("p", { class: "hint" }, `Сколько стоят такие игроки в клубах нашей репутации (${d.rep}); цены мира прочитаны ${day}. До 23 лет — с запасом роста около 25 пунктов.`),
    matrix, h("h3", {}, "Наши игроки"),
    h("p", { class: "hint" }, "Минимум — большее из оценки игры и рыночной цены. Дешевле отдаём только того, кто иначе уйдёт бесплатно. За игрока основы просим в несколько раз больше."),
    ours);
}

let pricesRaw = "";
async function pricesLoad() {
  try {
    const raw = await (await fetch("/api/prices", { cache: "no-store" })).text();
    if (raw !== pricesRaw) { pricesRaw = raw; renderPrices(JSON.parse(raw)); }
  } catch (e) { /* пульт перезапускается */ }
  setTimeout(pricesLoad, 60000);
}
pricesLoad();
