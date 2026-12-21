"use strict";
/* ИИ-бабушка: интерфейс. Только textContent вместо innerHTML: тексты базы и вопросов не становятся HTML. */

const INTENTS = { recipes: "Кулинария", cleaning: "Уборка", storage: "Хранение", economy: "Экономия", other: "Другое" };
const SOURCES = { base: "Ответ по базе", unknown: "Не знаю", refusal_medical: "Отказ: медицина", refusal_danger: "Отказ: опасно" };
const STATUSES = {
  now: ["Можно сделать сейчас", "sage", "check"],
  substitute: ["С заменой", "mustard", "refresh"],
  buy: ["Нужно докупить", "danger", "box"],
};
const SECTIONS = { recipes: "Кулинарные хитрости", cleaning: "Уборка", storage: "Хранение", economy: "Экономия", other: "Другое" };
const ALLERGENS = { egg: "Яйцо", milk: "Молоко", gluten: "Глютен", peanut: "Арахис", nuts: "Орехи", fish: "Рыба", soy: "Соя" };
const EXAMPLES = ["Как убрать запах из холодильника?", "Чем заменить яйца в выпечке?", "Как хранить хлеб, чтобы не черствел?", "Что приготовить из яиц и молока?"];
const ICONS = {
  chat: "M21 11.5a8.4 8.4 0 0 1-9 8.4 8.5 8.5 0 0 1-3.8-.9L3 21l2-5.2A8.4 8.4 0 0 1 3.1 11.5 8.5 8.5 0 0 1 12 3a8.4 8.4 0 0 1 9 8.5z",
  box: "M21 8l-9-5-9 5v8l9 5 9-5V8z M3.3 7.5L12 12l8.7-4.5 M12 22V12",
  chef: "M7 2v9 M4 2v5a3 3 0 0 0 6 0V2 M7 11v11 M17 2c-2 2-3 4.5-3 7s1 3.5 3 3.5V22 M17 2v10.5",
  heart: "M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21.2l7.8-7.7 1-1.1a5.5 5.5 0 0 0 0-7.8z",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5l3 2",
  chart: "M18 20V10 M12 20V4 M6 20v-6",
  book: "M2 4h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z M22 4h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z",
  send: "M22 2L11 13 M22 2l-7 20-4-9-9-4 20-7z",
  trash: "M3 6h18 M8 6V4h8v2 M19 6l-1 14H6L5 6 M10 11v6 M14 11v6",
  download: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4 M7 10l5 5 5-5 M12 15V3",
  plus: "M12 5v14 M5 12h14",
  check: "M20 6L9 17l-5-5",
  x: "M18 6L6 18 M6 6l12 12",
  alert: "M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z M12 9v4 M12 17h.01",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z M9 12l2 2 4-4",
  star: "M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z",
  refresh: "M3 12a9 9 0 0 1 15-6.7L21 8 M21 3v5h-5 M21 12a9 9 0 0 1-15 6.7L3 16 M3 21v-5h5",
  search: "M11 3a8 8 0 1 0 0 16 8 8 0 0 0 0-16z M21 21l-4.3-4.3",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 16v-4 M12 8h.01",
  hand: "M18 11V6a2 2 0 0 0-4 0 M14 10V4a2 2 0 0 0-4 0v6 M10 10.5V6a2 2 0 0 0-4 0v8 M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.9-5.9-2.4L3.4 16a2 2 0 0 1 3.2-2.4L8 15",
};
const NAV = [
  ["chat", "Чат", "chat"], ["stock", "Мои запасы", "box"], ["recipes", "Рецепты", "chef"], ["favorites", "Избранное", "heart"],
  ["history", "История", "clock"], ["stats", "Статистика", "chart"], ["kb", "База знаний", "book"],
];

const state = { chat: [], favs: new Set(), sessionId: newId(), busy: false };
try { state.sessionId = localStorage.getItem("granny_session") || state.sessionId; localStorage.setItem("granny_session", state.sessionId); } catch (e) { /* без хранилища тоже работает */ }

function newId() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

/* ---------- Помощники ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("class", "ico"); svg.setAttribute("aria-hidden", "true");
  for (const d of (ICONS[name] || "").split(" M")) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d.startsWith("M") ? d : "M" + d);
    svg.append(path);
  }
  return svg;
}
function toast(text, isError) {
  const el = h("div", { class: "toast" + (isError ? " error" : ""), role: isError ? "alert" : "status" }, text);
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), isError ? 6000 : 2800);
}
async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  } catch (e) {
    throw new Error("Сервер недоступен. Проверьте, что программа запущена, и обновите страницу.");
  }
  if (response.status === 204) return null;
  let data = null;
  try { data = await response.json(); } catch (e) { /* не JSON */ }
  if (!response.ok) {
    let message = "Что-то пошло не так.";
    if (data && typeof data.detail === "string") message = data.detail;
    else if (response.status === 422) message = "Проверьте введённые данные.";
    throw new Error(message);
  }
  return data;
}
function confirmDialog(title, text, okLabel) {
  return new Promise((resolve) => {
    const dlg = document.getElementById("dialog");
    const close = (value) => { dlg.close(); resolve(value); };
    dlg.replaceChildren(h("div", { class: "dlg" },
      h("h3", { text: title }), h("p", { class: "muted", text }),
      h("div", { class: "row" },
        h("button", { class: "btn danger", onclick: () => close(true) }, okLabel),
        h("button", { class: "btn", onclick: () => close(false) }, "Отмена"))));
    dlg.onclose = () => resolve(false);
    dlg.showModal();
  });
}
function loading() { return h("div", { class: "spinner", role: "status", "aria-label": "Загрузка" }); }
function errorBox(error) { return h("div", { class: "err", role: "alert" }, error.message || String(error)); }
function empty(iconName, title, text) {
  return h("div", { class: "empty card" }, icon(iconName), h("h3", { text: title }), h("p", { text }));
}
function formatDate(ts) { return (ts || "").replace("T", " ").slice(0, 16); }
function lowerFirst(text) { return text.length > 1 && text[1] === text[1].toUpperCase() && /\p{L}/u.test(text[1]) ? text : text.charAt(0).toLowerCase() + text.slice(1); }

/* ---------- Избранное ---------- */
async function loadFavs() {
  try { state.favs = new Set((await api("/api/favorites")).map((f) => f.item_type + ":" + f.item_id)); } catch (e) { /* покажем на экране */ }
}
function favButton(kind, id, small) {
  const key = kind + ":" + id;
  const btn = h("button", { class: "btn fav" + (small ? " small" : ""), type: "button", "aria-pressed": String(state.favs.has(key)) },
    icon("star"), h("span", { text: state.favs.has(key) ? "В избранном" : "В избранное" }));
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      if (state.favs.has(key)) {
        await api(`/api/favorites?item_type=${kind}&item_id=${encodeURIComponent(id)}`, { method: "DELETE" });
        state.favs.delete(key);
        toast("Убрано из избранного");
      } else {
        await api("/api/favorites", { method: "POST", body: JSON.stringify({ item_type: kind, item_id: id }) });
        state.favs.add(key);
        toast("Добавлено в избранное");
      }
      btn.setAttribute("aria-pressed", String(state.favs.has(key)));
      btn.lastChild.textContent = state.favs.has(key) ? "В избранном" : "В избранное";
    } catch (e) { toast(e.message, true); }
    btn.disabled = false;
  });
  return btn;
}

/* ---------- Карточка в окне ---------- */
async function openCard(kind, id) {
  const dlg = document.getElementById("dialog");
  dlg.replaceChildren(h("div", { class: "dlg" }, loading()));
  dlg.onclose = null;
  dlg.showModal();
  try {
    const card = await api(kind === "recipe" ? `/api/recipes/${encodeURIComponent(id)}` : `/api/tips/${encodeURIComponent(id)}`);
    const close = h("button", { class: "btn small", type: "button", "aria-label": "Закрыть", onclick: () => dlg.close() }, icon("x"));
    const body = [];
    if (card.warning) body.push(h("div", { class: "warn" }, icon("alert"), h("span", { text: card.warning })));
    if (kind === "recipe") {
      body.push(h("p", { class: "muted", text: `Время: ${card.time_min} мин · порций: ${card.servings} · стоимость: ${{ low: "низкая", medium: "средняя", high: "высокая" }[card.cost_level]}` }));
      body.push(h("div", { class: "chips" }, card.ingredients.map((i) => h("span", { class: "chip" + (i.optional ? "" : " on") }, `${i.name}${i.amount ? ` — ${i.amount} ${i.unit || ""}` : ""}${i.optional ? " (по желанию)" : ""}`))));
    } else {
      body.push(h("p", { text: card.body }));
    }
    body.push(h("ol", { class: "steps" }, card.steps.map((s) => h("li", {}, h("span", { text: s })))));
    if (card.wait_min) body.push(h("p", { class: "muted", text: `Подождите ${card.wait_min} мин.` }));
    if (card.tags) body.push(h("div", { class: "chips" }, card.tags.map((t) => h("span", { class: "chip", text: "#" + t }))));
    const src = card.source;
    body.push(h("p", { class: "hint" }, "Источник: ", src ? `${src.id}, ${src.title}` : card.source_id, " · карточка ", h("b", { text: card.id })));
    dlg.replaceChildren(h("div", { class: "dlg" },
      h("div", { class: "dlg-head" }, h("h3", { text: card.title }), close), body, h("div", { class: "row" }, favButton(kind, card.id))));
  } catch (e) {
    dlg.replaceChildren(h("div", { class: "dlg" }, errorBox(e), h("button", { class: "btn", onclick: () => dlg.close() }, "Закрыть")));
  }
}
function cardBadge(card) {
  const kind = card.kind === "recipe" ? "recipe" : "tip";
  return h("button", { class: "chip badge-card", type: "button", title: card.title, onclick: () => openCard(kind, card.id) }, "#" + card.id);
}
function statusChip(status) {
  const info = STATUSES[status];
  return info ? h("span", { class: "chip " + info[1] }, icon(info[2]), info[0]) : null;
}

/* ---------- Чат ---------- */
function parseAnswer(text) {
  const out = { warnings: [], paragraphs: [], steps: [], subs: [], needs: [], based: "" };
  for (const line of text.split("\n")) {
    if (line.startsWith("Внимание: ")) out.warnings.push(line.slice(10));
    else if (/^\d+\.\s/.test(line)) out.steps.push(line.replace(/^\d+\.\s/, ""));
    else if (line.startsWith("Вместо ")) out.subs.push(line);
    else if (/^(Понадобится|Нужно докупить|Не хватает): /.test(line)) out.needs.push(line);
    else if (line.startsWith("Основано на карточках")) out.based = line;
    else if (line.trim()) out.paragraphs.push(line);
  }
  return out;
}
function answerNode(data) {
  const box = h("article", { class: "card answer" + (data.source.startsWith("refusal") ? " refusal" : "") });
  const parsed = parseAnswer(data.text);
  if (data.source.startsWith("refusal")) {
    box.append(h("div", { class: "big" }, icon("shield"), data.source === "refusal_medical" ? "Это вопрос к врачу" : "Так делать опасно"));
    for (const p of parsed.paragraphs) box.append(h("p", { text: p }));
  } else if (data.source === "unknown") {
    const clarify = data.explain && data.explain.clarify;
    box.append(h("div", { class: "big muted" }, icon("hand"), clarify ? "Уточните вопрос" : "Этого я не знаю"));
    box.append(h("p", { text: data.text }));
    if (data.suggestions && data.suggestions.length) {
      box.append(h("p", { class: "hint", text: "Попробуйте спросить, например:" }));
      box.append(h("div", { class: "chips" }, data.suggestions.map((s) => h("button", { class: "chip on", type: "button", onclick: () => ask(s) }, s))));
    }
  } else {
    for (const w of parsed.warnings) box.append(h("div", { class: "warn", role: "note" }, icon("alert"), h("span", {}, h("b", { text: "Внимание: " }), w)));
    if (parsed.paragraphs[0]) box.append(h("h3", { text: parsed.paragraphs[0].split(". ")[0].replace(/\.$/, "") }));
    const rest = parsed.paragraphs[0] ? [parsed.paragraphs[0].split(". ").slice(1).join(". "), ...parsed.paragraphs.slice(1)] : [];
    for (const p of rest) if (p) box.append(h("p", { text: p }));
    const status = statusChip(data.status);
    if (status) box.append(h("div", { class: "badges" }, status));
    for (const s of parsed.subs) box.append(h("div", { class: "note" }, icon("refresh"), h("span", { text: s })));
    for (const n of parsed.needs) box.append(h("p", { class: "muted", text: n }));
    if (parsed.steps.length) box.append(h("ol", { class: "steps" }, parsed.steps.map((s) => h("li", {}, h("span", { text: s })))));
    if (data.cards.length) {
      const main = data.cards[0];
      box.append(h("div", { class: "badges" }, h("span", { class: "hint", text: "Основано на карточках:" }), data.cards.map(cardBadge), favButton(main.kind === "recipe" ? "recipe" : "tip", main.id, true)));
    }
  }
  const reasons = (data.explain && data.explain.reasons) || [];
  if (reasons.length) {
    const cands = (data.explain.candidates || []).map((c) => `${c.id}${c.title ? " «" + c.title + "»" : ""}: ${c.score}`).join("; ");
    box.append(h("details", { class: "why" }, h("summary", { text: "Почему такой ответ?" }),
      h("ul", {}, reasons.map((r) => h("li", { text: r })), cands ? h("li", { text: "Кандидаты и баллы: " + cands }) : null,
        h("li", { text: "Источник ответа: " + (SOURCES[data.source] || data.source) }))));
  }
  return box;
}
function renderChat(view) {
  const log = h("div", { class: "chat", "aria-live": "polite" });
  const input = h("input", { type: "text", id: "question", placeholder: "Например: как убрать накипь в чайнике?", maxlength: "500", autocomplete: "off", "aria-label": "Ваш вопрос" });
  const send = h("button", { class: "btn primary", type: "submit" }, icon("send"), h("span", { text: "Спросить" }));
  const form = h("form", { class: "composer", id: "chat-form" }, input, send);
  const draw = () => {
    log.replaceChildren();
    if (!state.chat.length) {
      log.append(h("div", { class: "hello" }, h("h2", { text: "Чем помочь по дому?" }),
        h("p", { class: "muted", text: "Спросите про уборку, хранение продуктов, готовку или экономию. Отвечаю только по проверенной базе советов." }),
        h("div", { class: "chips" }, EXAMPLES.map((e) => h("button", { class: "chip", type: "button", onclick: () => ask(e) }, e)))));
    }
    for (const m of state.chat) log.append(m.role === "user" ? h("div", { class: "bubble-user", text: m.text }) : m.node);
    if (state.busy) log.append(h("div", { class: "card typing", role: "status", "aria-label": "Бабушка думает" }, h("i"), h("i"), h("i")));
  };
  chatRedraw = draw;
  form.addEventListener("submit", (e) => { e.preventDefault(); const q = input.value.trim(); if (q) { input.value = ""; ask(q); } });
  view.append(
    h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "Чат" }), h("p", { text: "Задайте вопрос своими словами." })),
      h("button", { class: "btn small", type: "button", onclick: resetDialog }, icon("refresh"), "Новый диалог")),
    log, form);
  draw();
  window.scrollTo(0, document.body.scrollHeight);
  setTimeout(() => input.focus(), 50);
}
let chatRedraw = () => {};
async function ask(question) {
  if (state.busy) return;
  if (location.hash !== "#/chat") location.hash = "#/chat";
  state.chat.push({ role: "user", text: question });
  state.busy = true; chatRedraw();
  try {
    const data = await api("/api/ask", { method: "POST", body: JSON.stringify({ question, session_id: state.sessionId }) });
    state.chat.push({ role: "bot", node: answerNode(data) });
  } catch (e) {
    state.chat.push({ role: "bot", node: h("div", { class: "err", role: "alert", text: "Не получилось ответить. " + e.message }) });
  }
  state.busy = false; chatRedraw();
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  const input = document.getElementById("question"); if (input) input.focus();
}
async function resetDialog() {
  try { await api("/api/session/reset", { method: "POST", body: JSON.stringify({ session_id: state.sessionId }) }); } catch (e) { toast(e.message, true); return; }
  state.chat = []; chatRedraw(); toast("Начат новый диалог");
}

/* ---------- Мои запасы ---------- */
async function renderStock(view) {
  let kind = "product";
  let query = "";
  let owned = new Set();
  const list = h("div", { class: "check-list" });
  const counter = h("span", { class: "chip sage" });
  const search = h("input", { type: "search", id: "stock-q", placeholder: "Поиск по справочнику", "aria-label": "Поиск по справочнику" });
  const tabs = h("div", { class: "tabs", role: "tablist" });
  const drawTabs = () => {
    tabs.replaceChildren(...[["product", "Продукты"], ["agent", "Средства для уборки"]].map(([k, label]) =>
      h("button", { type: "button", role: "tab", "aria-selected": String(kind === k), onclick: () => { kind = k; drawTabs(); load(); } }, label)));
  };
  async function load() {
    list.replaceChildren(loading());
    try {
      const [items, inventory] = await Promise.all([api(`/api/catalog?type=${kind}&q=${encodeURIComponent(query)}`), api("/api/inventory")]);
      owned = new Set(inventory.map((i) => i.item_type + ":" + i.item_id));
      counter.textContent = `Отмечено: ${inventory.length}`;
      list.replaceChildren(...(items.length ? items.map((item) => stockRow(item)) : [h("p", { class: "muted", text: "Ничего не найдено." })]));
    } catch (e) { list.replaceChildren(errorBox(e)); }
  }
  function stockRow(item) {
    const key = kind + ":" + item.id;
    const box = h("input", { type: "checkbox", checked: owned.has(key) });
    const row = h("label", { class: "check" + (owned.has(key) ? " on" : "") }, box, h("span", {}, item.name));
    box.addEventListener("change", async () => {
      try {
        if (box.checked) await api("/api/inventory", { method: "POST", body: JSON.stringify({ item_type: kind, item_id: item.id }) });
        else await api(`/api/inventory?item_type=${kind}&item_id=${encodeURIComponent(item.id)}`, { method: "DELETE" });
        row.classList.toggle("on", box.checked);
        owned[box.checked ? "add" : "delete"](key);
        counter.textContent = `Отмечено: ${owned.size}`;
      } catch (e) { box.checked = !box.checked; toast(e.message, true); }
    });
    return row;
  }
  search.addEventListener("input", () => { query = search.value; clearTimeout(search._t); search._t = setTimeout(load, 200); });
  const clear = h("button", { class: "btn small danger", type: "button", onclick: async () => {
    if (!(await confirmDialog("Очистить запасы?", "Все отметки «есть дома» будут сняты.", "Очистить"))) return;
    try { await api("/api/inventory", { method: "DELETE" }); toast("Запасы очищены"); load(); } catch (e) { toast(e.message, true); }
  } }, icon("trash"), "Очистить всё");
  view.append(
    h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "Мои запасы" }), h("p", { text: "Отметьте, что есть дома: советы и рецепты подстроятся." })), h("div", { class: "row" }, counter, clear)),
    h("div", { class: "stack" }, h("div", { class: "row" }, tabs), h("label", { class: "field" }, "Поиск", search), list));
  drawTabs(); load();
}

/* ---------- Подсказки для выбора продуктов ---------- */
function productPicker(label, onChange, initial) {
  const chosen = new Map(initial || []);
  const input = h("input", { type: "text", placeholder: "Начните вводить название", autocomplete: "off", "aria-label": label });
  const menu = h("ul", { hidden: true });
  const chips = h("div", { class: "chips" });
  const drawChips = () => {
    chips.replaceChildren(...[...chosen].map(([id, name]) => h("span", { class: "chip on" }, name,
      h("button", { class: "x", type: "button", "aria-label": "Убрать " + name, onclick: () => { chosen.delete(id); drawChips(); onChange([...chosen.keys()]); } }, icon("x")))));
  };
  input.addEventListener("input", async () => {
    clearTimeout(input._t);
    input._t = setTimeout(async () => {
      const q = input.value.trim();
      if (!q) { menu.hidden = true; return; }
      try {
        const items = (await api(`/api/catalog?type=product&q=${encodeURIComponent(q)}`)).filter((i) => !chosen.has(i.id)).slice(0, 8);
        menu.replaceChildren(...items.map((i) => h("li", {}, h("button", { type: "button", onclick: () => {
          chosen.set(i.id, i.name); input.value = ""; menu.hidden = true; drawChips(); onChange([...chosen.keys()]);
        } }, i.name))));
        menu.hidden = !items.length;
      } catch (e) { menu.hidden = true; }
    }, 150);
  });
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") menu.hidden = true; });
  drawChips();
  return h("div", { class: "field-wrap" }, h("label", { class: "field" }, label, h("div", { class: "suggest" }, input, menu)), chips);
}

/* ---------- Рецепты ---------- */
function renderRecipes(view) {
  const params = { useInventory: true, products: [], exclude: [], allergens: new Set(), maxTime: "", maxCost: "" };
  const out = h("div", { class: "stack" });
  const useInv = h("input", { type: "checkbox", checked: true, id: "use-inv" });
  useInv.addEventListener("change", () => { params.useInventory = useInv.checked; run(); });
  const time = h("select", { "aria-label": "Время" }, [["", "Любое"], ["15", "до 15 минут"], ["30", "до 30 минут"], ["60", "до часа"]].map(([v, t]) => h("option", { value: v, text: t })));
  const cost = h("select", { "aria-label": "Стоимость" }, [["", "Любая"], ["low", "низкая"], ["medium", "до средней"], ["high", "любая, вплоть до высокой"]].map(([v, t]) => h("option", { value: v, text: t })));
  time.addEventListener("change", () => { params.maxTime = time.value; run(); });
  cost.addEventListener("change", () => { params.maxCost = cost.value; run(); });
  const allergenChips = h("div", { class: "chips" }, Object.entries(ALLERGENS).map(([code, name]) => {
    const chip = h("button", { class: "chip", type: "button", "aria-pressed": "false" }, "Без: " + name.toLowerCase());
    chip.addEventListener("click", () => {
      params.allergens[params.allergens.has(code) ? "delete" : "add"](code);
      chip.classList.toggle("on", params.allergens.has(code)); chip.setAttribute("aria-pressed", String(params.allergens.has(code))); run();
    });
    return chip;
  }));
  async function run() {
    out.replaceChildren(loading());
    const q = new URLSearchParams({ use_inventory: String(params.useInventory), products: params.products.join(","), exclude: params.exclude.join(","), allergens: [...params.allergens].join(",") });
    if (params.maxTime) q.set("max_time", params.maxTime);
    if (params.maxCost) q.set("max_cost", params.maxCost);
    try {
      const data = await api("/api/recipes/suggest?" + q);
      if (!data.results.length) {
        out.replaceChildren(empty("chef", "Пока нечего предложить", data.have.length ? "Из этих продуктов подходящих рецептов нет. Добавьте ещё продукты или смягчите фильтры." : "Отметьте продукты в «Моих запасах» или добавьте их выше."));
        return;
      }
      out.replaceChildren(h("div", { class: "grid" }, data.results.map(recipeCard)));
    } catch (e) { out.replaceChildren(errorBox(e)); }
  }
  view.append(
    h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "Рецепты" }), h("p", { text: "Что приготовить из того, что есть." }))),
    h("section", { class: "card stack", "aria-label": "Фильтры" },
      h("label", { class: "check" }, useInv, h("span", { text: "Учитывать «Мои запасы»" })),
      productPicker("Ещё есть (продукты)", (ids) => { params.products = ids; run(); }),
      productPicker("Не использовать (исключения)", (ids) => { params.exclude = ids; run(); }),
      h("div", { class: "field" }, "Аллергии и ограничения", allergenChips),
      h("div", { class: "filters" }, h("label", { class: "field" }, "Время", time), h("label", { class: "field" }, "Стоимость", cost))),
    out);
  run();
}
function recipeCard(r) {
  const percent = Math.round(r.coverage * 100);
  const steps = h("ol", { class: "steps", hidden: true }, r.steps.map((s) => h("li", {}, h("span", { text: s }))));
  const toggle = h("button", { class: "btn small", type: "button", "aria-expanded": "false" }, "Показать шаги");
  toggle.addEventListener("click", () => { steps.hidden = !steps.hidden; toggle.setAttribute("aria-expanded", String(!steps.hidden)); toggle.textContent = steps.hidden ? "Показать шаги" : "Скрыть шаги"; });
  return h("article", { class: "card item" },
    h("div", { class: "row" }, h("h3", { class: "grow", text: r.title }), statusChip(r.status)),
    h("p", { class: "muted", text: `${r.time_min} мин · порций: ${r.servings}` }),
    h("div", {}, h("div", { class: "row" }, h("small", { class: "muted", text: `Есть ${percent}% продуктов` })), h("div", { class: "bar", role: "progressbar", "aria-valuenow": String(percent), "aria-valuemin": "0", "aria-valuemax": "100" }, h("span", { style: `width:${percent}%` }))),
    r.missing.length ? h("div", { class: "chips" }, h("span", { class: "hint", text: "Не хватает:" }), r.missing.map((m) => h("span", { class: "chip danger", text: m.name }))) : null,
    r.substitutions.map((s) => h("div", { class: "note" }, icon("refresh"), h("span", { text: `Вместо ${lowerFirst(s.from_name)} используем ${lowerFirst(s.to_name)} (#${s.id})` }))),
    r.warning ? h("div", { class: "warn soft" }, icon("alert"), h("span", { text: r.warning })) : null,
    steps,
    h("div", { class: "row" }, toggle, favButton("recipe", r.id, true), h("span", { class: "chip badge-card", text: "#" + r.id })));
}

/* ---------- Избранное ---------- */
async function renderFavorites(view) {
  const out = h("div", { class: "stack" }, loading());
  view.append(h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "Избранное" }), h("p", { text: "Советы и рецепты, к которым хочется вернуться." }))), out);
  async function load() {
    try {
      const items = await api("/api/favorites");
      state.favs = new Set(items.map((f) => f.item_type + ":" + f.item_id));
      if (!items.length) { out.replaceChildren(empty("heart", "Пока пусто", "Нажмите «В избранное» под ответом или рецептом.")); return; }
      out.replaceChildren(...items.map((f) => {
        const note = h("textarea", { "aria-label": "Заметка", maxlength: "300", placeholder: "Заметка (например, «для дачи»)" });
        note.value = f.note || "";
        note.addEventListener("change", async () => {
          try { await api("/api/favorites", { method: "POST", body: JSON.stringify({ item_type: f.item_type, item_id: f.item_id, note: note.value }) }); toast("Заметка сохранена"); } catch (e) { toast(e.message, true); }
        });
        return h("article", { class: "card item" },
          h("div", { class: "row" }, h("h3", { class: "grow", text: f.title }), h("span", { class: "chip " + (f.item_type === "recipe" ? "mustard" : "sage"), text: f.item_type === "recipe" ? "Рецепт" : SECTIONS[f.section] || "Совет" })),
          note,
          h("div", { class: "row" },
            h("button", { class: "btn small", type: "button", onclick: () => openCard(f.item_type, f.item_id) }, "Открыть"),
            h("button", { class: "btn small danger", type: "button", onclick: async () => {
              try { await api(`/api/favorites?item_type=${f.item_type}&item_id=${encodeURIComponent(f.item_id)}`, { method: "DELETE" }); toast("Удалено"); load(); } catch (e) { toast(e.message, true); }
            } }, icon("trash"), "Удалить")));
      }));
    } catch (e) { out.replaceChildren(errorBox(e)); }
  }
  load();
}

/* ---------- История ---------- */
function renderHistory(view) {
  const intent = h("select", { "aria-label": "Намерение" }, [["", "Все темы"], ...Object.entries(INTENTS)].map(([v, t]) => h("option", { value: v, text: t })));
  const from = h("input", { type: "date", "aria-label": "С даты" });
  const to = h("input", { type: "date", "aria-label": "По дату" });
  const out = h("div", { class: "hist" });
  const load = async () => {
    out.replaceChildren(loading());
    const q = new URLSearchParams();
    if (intent.value) q.set("intent", intent.value);
    if (from.value) q.set("date_from", from.value);
    if (to.value) q.set("date_to", to.value);
    try {
      const rows = await api("/api/history?" + q);
      if (!rows.length) { out.replaceChildren(empty("clock", "История пуста", "Здесь появятся ваши вопросы.")); return; }
      out.replaceChildren(...rows.map((r) => h("div", { class: "card hist-row" },
        h("span", { class: "muted", text: formatDate(r.ts) }),
        h("span", { class: "q", text: r.question }),
        h("span", { class: "chips" }, h("span", { class: "chip", text: INTENTS[r.intent] || "—" }), h("span", { class: "chip " + (r.source === "base" ? "sage" : r.source === "unknown" ? "mustard" : "danger"), text: SOURCES[r.source] || r.source })),
        r.question.startsWith("[") ? h("span") : h("button", { class: "btn small", type: "button", onclick: () => ask(r.question) }, icon("refresh"), "Повторить"))));
    } catch (e) { out.replaceChildren(errorBox(e)); }
  };
  [intent, from, to].forEach((el) => el.addEventListener("change", load));
  const clear = h("button", { class: "btn small danger", type: "button", onclick: async () => {
    if (!(await confirmDialog("Очистить историю?", "Все сохранённые вопросы будут удалены. Это нельзя отменить.", "Очистить"))) return;
    try { await api("/api/history", { method: "DELETE" }); toast("История очищена"); load(); } catch (e) { toast(e.message, true); }
  } }, icon("trash"), "Очистить историю");
  view.append(
    h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "История" }), h("p", { text: "Все ваши вопросы. Повторите любой одним нажатием." })),
      h("div", { class: "row" }, h("a", { class: "btn small", href: "/api/reports/session.csv", download: "session.csv" }, icon("download"), "Скачать CSV"), clear)),
    h("section", { class: "card filters", "aria-label": "Фильтры" }, h("label", { class: "field" }, "Тема", intent), h("label", { class: "field" }, "С даты", from), h("label", { class: "field" }, "По дату", to)),
    out);
  load();
}

/* ---------- Статистика ---------- */
async function renderStats(view) {
  const out = h("div", { class: "stack" }, loading());
  view.append(h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "Статистика" }), h("p", { text: "Как бабушка отвечает на вопросы." }))), out);
  try {
    const s = await api("/api/stats");
    const tile = (value, label) => h("div", { class: "card tile" }, h("b", { text: value }), h("span", { text: label }));
    const top = s.top_intents.map((i) => `${i.label} (${i.count})`).join(", ") || "нет данных";
    const stamp = Date.now();
    out.replaceChildren(
      h("div", { class: "tiles" }, tile(s.total_questions, "всего вопросов"), tile(Math.round(s.unknown_share * 100) + "%", "ответов «не знаю»"), tile(s.fallback_count, "сработал запасной разбор"), tile(s.refusals, "отказов")),
      h("p", { class: "muted", text: "Топ-3 темы: " + top }),
      h("div", { class: "charts" }, s.charts.map((src, i) => h("figure", { class: "card", style: "margin:0" }, h("img", { src: src + "?t=" + stamp, alt: ["Карточки базы по разделам", "Вопросы по намерениям", "Самые частые слова в вопросах"][i] })))));
  } catch (e) { out.replaceChildren(errorBox(e)); }
}

/* ---------- База знаний ---------- */
function renderKb(view) {
  let mode = "tips"; let section = ""; let q = "";
  const out = h("div", { class: "grid" });
  const tabs = h("div", { class: "tabs", role: "tablist" });
  const secBox = h("div", { class: "chips" });
  const search = h("input", { type: "search", placeholder: "Поиск по базе", "aria-label": "Поиск по базе" });
  const drawControls = () => {
    tabs.replaceChildren(...[["tips", "Советы"], ["recipes", "Рецепты"]].map(([k, t]) => h("button", { type: "button", role: "tab", "aria-selected": String(mode === k), onclick: () => { mode = k; drawControls(); load(); } }, t)));
    secBox.replaceChildren(...(mode === "tips" ? [["", "Все разделы"], ...Object.entries(SECTIONS)] : []).map(([k, t]) => h("button", { type: "button", class: "chip" + (section === k ? " on" : ""), onclick: () => { section = k; drawControls(); load(); } }, t)));
  };
  async function load() {
    out.replaceChildren(loading());
    try {
      const url = mode === "tips" ? `/api/tips?q=${encodeURIComponent(q)}${section ? "&section=" + section : ""}` : `/api/recipes?q=${encodeURIComponent(q)}`;
      const items = await api(url);
      if (!items.length) { out.replaceChildren(empty("search", "Ничего не найдено", "Попробуйте другое слово.")); return; }
      out.replaceChildren(...items.map((c) => h("article", { class: "card item" },
        h("h3", { text: c.title }),
        h("div", { class: "chips" }, mode === "tips" ? [h("span", { class: "chip sage", text: SECTIONS[c.section] }), ...c.tags.map((t) => h("span", { class: "chip", text: "#" + t }))] : [h("span", { class: "chip mustard", text: `${c.time_min} мин` }), h("span", { class: "chip", text: c.category })]),
        h("div", { class: "row" }, h("span", { class: "chip badge-card", text: "#" + c.id }), h("span", { class: "hint", text: "источник " + c.source_id }), h("button", { class: "btn small", type: "button", onclick: () => openCard(mode === "tips" ? "tip" : "recipe", c.id) }, "Открыть")))));
    } catch (e) { out.replaceChildren(errorBox(e)); }
  }
  search.addEventListener("input", () => { q = search.value; clearTimeout(search._t); search._t = setTimeout(load, 200); });
  view.append(
    h("div", { class: "screen-head" }, h("div", {}, h("h2", { text: "База знаний" }), h("p", { text: "Все проверенные карточки. Только для чтения." }))),
    h("div", { class: "stack" }, h("div", { class: "row" }, tabs), secBox, h("label", { class: "field" }, "Поиск", search), out));
  drawControls(); load();
}

/* ---------- Маршруты ---------- */
const ROUTES = { chat: renderChat, stock: renderStock, recipes: renderRecipes, favorites: renderFavorites, history: renderHistory, stats: renderStats, kb: renderKb };
function drawNav(current) {
  document.getElementById("nav").replaceChildren(...NAV.map(([id, label, ico]) =>
    h("a", { href: "#/" + id, "aria-current": id === current ? "page" : null }, icon(ico), h("span", { text: label }))));
}
function route() {
  const id = (location.hash.replace(/^#\//, "") || "chat").split("?")[0];
  const key = ROUTES[id] ? id : "chat";
  drawNav(key);
  const view = document.getElementById("view");
  view.replaceChildren();
  ROUTES[key](view);
  if (key !== "chat") window.scrollTo(0, 0);
  document.title = "ИИ-бабушка — " + NAV.find((n) => n[0] === key)[1];
}
async function boot() {
  window.addEventListener("hashchange", route);
  route();
  try {
    const health = await api("/api/health");
    const badge = document.getElementById("mode");
    if (health.mode === "demo") { badge.textContent = "Демо-данные"; badge.hidden = false; badge.title = "Основная база знаний ещё не загружена: это только пример."; }
    else if (!health.db_loaded) { badge.textContent = "База не загружена"; badge.hidden = false; }
  } catch (e) { toast(e.message, true); }
  loadFavs();
}
boot();
