// Карточки «Тренеры» и «Стройка» (пользователь 22.09).
// Формулы игры 0xBCCED0 (качества 1..20), звёзды 0x5A2EE0. Использует h() и put() из app.js.
const STAFF_ATTR = [["fit", "Fitness"], ["gk", "Coaching Goalkeepers"], ["tac", "Tactical"], ["tec", "Technical"],
  ["men", "Mental"], ["def", "Defending"], ["att", "Attacking"]];
const STAFF_F = [["Strength", { fit: 5 }], ["Aerobic", { fit: 5 }], ["Goalkeeping", { gk: 5 }], ["Tactics", { tac: 5 }],
  ["Ball Control", { tec: 4, men: 1 }], ["Defending", { def: 4, tac: 1 }], ["Attacking", { att: 4, tac: 1 }],
  ["Shooting", { tec: 4, att: 1 }], ["Set Pieces", { tec: 3, men: 1, att: 1 }]];
const CALC = { fit: 16, gk: 2, tac: 8, tec: 11, men: 3, def: 3, att: 19, n: 1 };

const starsOf = (v) => (v >= 90 ? 5 : v >= 70 ? 4 : v >= 50 ? 3 : v >= 30 ? 2 : v > 0 ? 1 : 0);
const starText = (v) => "★".repeat(starsOf(v)) + "☆".repeat(5 - starsOf(v));
const attrName = (k) => STAFF_ATTR.find((a) => a[0] === k)[1];
const formulaText = (f) => Object.entries(f).map(([k, w]) => attrName(k) + (w > 1 ? " × " + w : "")).join(" + ");
const headRow = (names) => h("thead", {}, h("tr", {}, names.map((t) => h("th", {}, t))));

function staffNow(s) {
  const cats = (s && s.categories) || [];
  if (!cats.length) return h("div", { class: "muted" }, "появится после обновления движка");
  const rows = cats.map((c) => h("tr", {}, h("td", {}, c.name), h("td", {}, String(c.now)), h("td", {}, starText(c.now)),
    h("td", {}, c.coach), h("td", {}, c.after === c.now ? "—" : c.after + " " + starText(c.after))));
  return h("table", { class: "tbl" }, headRow(["Категория", "Балл", "Звёзды", "Кто ведёт", "Если придут приглашённые"]), h("tbody", {}, rows));
}

function staffWeak(s) {
  const w = (s && s.weakest) || [];
  if (!w.length) return null;
  return h("div", {}, h("b", {}, "Слабые звенья: "), w.map((x) => x.what + " " + x.score + " (" + x.who + ")").join(" · "));
}

function staffOthers(s) {
  const list = (s && s.others) || [];
  if (!list.length) return null;
  const rows = [];
  list.forEach((o) => {
    const wait = o.waiting ? "ждём ответа: " + o.waiting.name + ", $" + o.waiting.want + " в месяц" : "";
    if (!o.people.length) rows.push(h("tr", {}, h("td", {}, o.role), h("td", {}, "никого"), h("td", {}, "—"), h("td", {}, "—"), h("td", { class: "muted" }, wait)));
    o.people.forEach((p, i) => rows.push(h("tr", {}, h("td", {}, o.role), h("td", {}, p.name), h("td", {}, String(p.score)), h("td", {}, starText(p.score)),
      h("td", { class: "muted" }, p.info + (i === 0 && wait ? "; " + wait : "")))));
  });
  return h("div", {}, h("h3", {}, "Остальной персонал"),
    h("table", { class: "tbl" }, headRow(["Должность", "Имя", "Балл", "Звёзды", "Качества"]), h("tbody", {}, rows)),
    h("div", { class: "muted" }, "Балл из 100: физиотерапевт — навык лечения; скаут — 45 % оценка навыков, 45 % оценка потенциала, 10 % решимость (наша формула)."));
}

function staffWaiting(s) {
  const list = (s && s.waiting) || [];
  if (!list.length) return null;
  return h("div", {}, h("h3", {}, "Ждём ответа"), h("ul", {}, list.map((w) => {
    const best = w.r.map((v, i) => [v, STAFF_F[i][0]]).sort((a, b) => b[0] - a[0]).slice(0, 3);
    return h("li", {}, w.name + " — просит $" + w.want + " в месяц; лучшее: " + best.map((b) => b[1] + " " + b[0]).join(", "));
  })));
}

function staffCalc() {
  const body = h("tbody", {});
  const draw = () => {
    body.replaceChildren(...STAFF_F.map(([name, f]) => {
      const raw = Object.entries(f).reduce((a, [k, w]) => a + w * CALC[k], 0);
      const v = Math.round(raw * (0.5 + 0.5 / CALC.n));
      return h("tr", {}, h("td", {}, name), h("td", { class: "muted" }, formulaText(f)), h("td", {}, String(v)), h("td", {}, starText(v)));
    }));
  };
  const field = (k, label, max) => {
    const i = h("input", { type: "number", min: "1", max: String(max), value: String(CALC[k]), id: "calc-" + k });
    i.addEventListener("input", () => {
      CALC[k] = Math.max(1, Math.min(max, parseInt(i.value, 10) || 1));
      draw();
    });
    return h("label", { for: "calc-" + k }, h("span", {}, label), i);
  };
  draw();
  return h("div", {}, h("h3", {}, "Формулы и калькулятор"),
    h("div", { class: "calc" }, STAFF_ATTR.map(([k, l]) => field(k, l, 20)), field("n", "Категорий на тренере", 9)),
    h("table", { class: "tbl" }, headRow(["Категория", "Формула", "Балл", "Звёзды"]), body),
    h("div", { class: "muted" }, "Звёзды: 5★ от 90, 4★ от 70, 3★ от 50, 2★ от 30. Нагрузка на тренера: одна категория — 100 % балла, "
      + "две — 75 %, три — 67 %, девять — 56 %."));
}

function renderStaff(s) {
  const title = "Сейчас" + (s && s.date ? " (" + s.date + ")" : "");
  put("staff", h("div", {}, h("h3", {}, title), staffWeak(s), staffNow(s), staffWaiting(s), staffOthers(s)), staffCalc());
}
