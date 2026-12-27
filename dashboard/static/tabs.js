// Вкладки (пользователь 16.12). Карточка относится к вкладке через data-tab.
(function () {
  const TABS = [["club", "Клуб"], ["position", "Позиция"], ["me", "Менеджер"], ["improve", "Улучшения"], ["match", "Последний матч"], ["schedule", "Расписание"], ["training", "Тренеры"], ["transfers", "Трансферы"], ["squad", "Состав"], ["formulas", "Формулы"], ["world", "Рейтинги"], ["log", "Журнал"], ["project", "Проект"]];
  const bar = document.getElementById("tabs");
  const names = TABS.map((t) => t[0]);
  // Таблица, которой тесно, складывается в строки: вправо листать не нужно.
  function fit() {
    document.querySelectorAll(".app table").forEach((t) => {
      if (!t.offsetParent || t.parentElement.closest("table") || t.classList.contains("keep")) return;      // keep — всегда таблица, листаем вбок
      t.classList.remove("stack");
      const box = t.parentElement;
      if (t.scrollWidth <= box.clientWidth + 1 && t.getBoundingClientRect().right <= document.documentElement.clientWidth) return;
      const heads = [...t.querySelectorAll(":scope > thead th")].map((x) => x.textContent.trim());
      t.querySelectorAll(":scope > tbody > tr").forEach((r) => {
        if (r.children.length !== heads.length) return;
        [...r.children].forEach((c, i) => {
          if (i && heads[i]) c.dataset.label = heads[i];
          c.classList.toggle("empty-cell", i > 0 && !c.textContent.trim() && !c.children.length);
        });
      });
      t.classList.add("stack");
    });
  }
  let timer = 0;
  const later = () => { clearTimeout(timer); timer = setTimeout(fit, 120); };
  new MutationObserver(later).observe(document.querySelector(".app"), { childList: true, subtree: true });
  window.addEventListener("resize", later);
  function show(id, scroll) {
    if (!names.includes(id)) id = names[0];
    document.querySelectorAll("[data-tab]").forEach((el) => { el.hidden = el.dataset.tab !== id; });
    bar.querySelectorAll("a").forEach((a) => {
      const on = a.dataset.go === id;
      if (on) { a.setAttribute("aria-current", "page"); } else a.removeAttribute("aria-current");
    });
    try { localStorage.setItem("tab", id); } catch (e) { /* без запоминания */ }
    if (scroll) window.scrollTo(0, 0);
    fit();
  }
  TABS.forEach(([id, title]) => {
    const a = document.createElement("a");
    a.href = "#" + id; a.dataset.go = id; a.textContent = title;
    bar.append(a);
  });
  let last = null;
  try { last = localStorage.getItem("tab"); } catch (e) { /* первая вкладка */ }
  window.addEventListener("hashchange", () => show(location.hash.slice(1), true));
  show(location.hash.slice(1) || last);
})();
