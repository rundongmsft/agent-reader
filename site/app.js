import { byId, dateText, notify, number } from "./format.js";
import { cards, catalog, collection, details, loadText, mark, onMarksChanged, preference, prefs, startLibrary } from "./library.js";
import { drawList, filterItems, fitTags, message, navigation, views } from "./listing.js";
import { readerTools, renderArticle, updateProgress } from "./reader.js";

const title = "前沿 Agent 文库";
const narrow = matchMedia("(max-width: 810px)");
const query = byId("query");
const library = byId("library");
const scroll = byId("reading-scroll");
let filters = initial("blogs");
let items = [];
let visible = [];
let article = null;
let sequence = [];
let task = 0;
let searchTimer;
let scrollTimer;
let ready = false;

function initial(view) {
  return { view, source: "", topic: "", tag: "", query: "", year: "", order: "latest", unread: false, page: 1 };
}

function listPath() {
  const defaults = initial(filters.view);
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== defaults[key]) params.set(key, value);
  }
  const suffix = params.toString();
  return "#" + filters.view + (suffix ? "?" + suffix : "");
}

function parseList(path) {
  const [view, search] = path.split("?");
  const state = initial(Object.hasOwn(views, view) ? view : "blogs");
  const params = new URLSearchParams(search);
  const sources = { ...catalog.blogs.sources, ...catalog.papers.sources };
  if (Object.hasOwn(sources, params.get("source"))) state.source = params.get("source");
  const topics = [...catalog.blogs.topics, ...catalog.papers.topics];
  if (topics.includes(params.get("topic"))) state.topic = params.get("topic");
  for (const key of ["query", "order", "tag"]) {
    if (params.has(key)) state[key] = params.get(key).slice(0, 200);
  }
  if (/^\d{4}$/.test(params.get("year"))) state.year = params.get("year");
  state.page = Math.max(1, parseInt(params.get("page"), 10) || 1);
  state.unread = params.get("unread") === "true";
  return state;
}

function savePosition() {
  clearTimeout(scrollTimer);
  if (article) mark(cards.get(article.uid), "position", updateProgress());
}

function leaveReader() {
  if (article) savePosition();
  article = null;
  byId("reader").hidden = true;
  library.hidden = false;
  byId("article-body").replaceChildren();
  byId("outline").replaceChildren();
}

function loading(text) {
  byId("total").textContent = "";
  message(text, "loader-circle spinning");
}

function failed(error, ticket) {
  if (ticket !== task) return;
  console.error(error);
  leaveReader();
  document.title = title;
  message("读取失败，请检查网络后重试", "cloud-off",
    '<button class="plain" data-retry>重新加载</button><button class="plain" data-view="blogs">返回首页</button>');
}

function show(items, top, preview = false) {
  byId("sort").disabled = false;
  document.querySelector(".toolbar").hidden = false;
  const result = filterItems(items, filters);
  visible = result.visible;
  drawList(items, result, filters, preview);
  library.scrollTop = top;
  history.replaceState({ top }, "", listPath());
}

function firstPage() {
  const { view, order, page, query, source, topic, tag, unread, year } = filters;
  if (view !== "papers" || catalog.papers.items || page !== 1 || query || source || topic || tag || unread || year) return null;
  return Object.hasOwn(catalog.papers.first || {}, order) ? catalog.papers.first[order] : null;
}

async function expandPapers(preview, ticket, order) {
  try {
    const all = await collection("papers");
    if (task !== ticket && sequence !== preview) return;
    const sorted = filterItems(all, { ...initial("papers"), order }).visible;
    if (task === ticket) {
      items = all;
      visible = sorted;
    }
    // Opening a paper while the index is downloading must preserve the reading order.
    if (sequence === preview) {
      sequence = sorted;
      if (article) readerButtons(cards.get(article.uid));
    }
  } catch {
    if (ticket === task) notify("完整论文索引暂时无法加载，筛选时将重试");
  }
}

async function draw(top = 0) {
  const ticket = ++task;
  leaveReader();
  const first = firstPage();
  if (first) {
    items = first;
    show(first, top, true);
    expandPapers(visible, ticket, filters.order);
    return;
  }
  if (filters.view !== "blogs" && !catalog.papers.items) {
    navigation([], filters);
    byId("heading").textContent = views[filters.view][0];
    byId("filters").hidden = true;
    byId("sort").disabled = true;
    document.querySelector(".toolbar").hidden = true;
    query.placeholder = filters.view === "papers" ? "搜索中英文标题、作者或标签" : "搜索收藏的博客和论文";
    byId("clear-query").hidden = !query.value;
    loading("正在打开论文索引");
  }
  try {
    const contents = await collection(filters.view);
    if (ticket !== task) return;
    items = contents;
    show(contents, top);
    if (!filters.query || !contents.some(item => !item.paper && !item.text)) return;
    if (!visible.length) loading("正在搜索正文");
    try {
      await loadText();
      if (ticket === task) show(contents, library.scrollTop);
    } catch (error) {
      if (ticket !== task) return;
      show(contents, library.scrollTop);
      notify("部分正文暂时无法载入，已搜索标题和标签");
    }
  } catch (error) {
    failed(error, ticket);
  }
}

function setView(view, push) {
  clearTimeout(searchTimer);
  filters = initial(view);
  query.value = "";
  if (push) history.pushState({}, "", listPath());
  byId("navigation").scrollTop = 0;
}

function select(type, value, sidebar) {
  clearTimeout(searchTimer);
  if (type === "view" || sidebar) {
    // The sidebar shows global counts. Every sidebar choice starts a fresh search.
    const view = type === "view" ? value : filters.view;
    const push = view !== filters.view && !article;
    const active = sidebar && type !== "view" && filters[type] === value;
    setView(view, push);
    if (type !== "view" && !active) filters[type] = value;
  } else {
    filters.query = query.value.trim();
    filters.page = 1;
    if (type === "tag" || type === "topic") {
      filters[type] = filters[type] === value ? "" : value;
    } else {
      filters[type] = value;
    }
  }
  draw();
}

function readerButtons(card) {
  const index = sequence.indexOf(card);
  byId("previous").disabled = index <= 0;
  byId("next").disabled = index < 0 || index >= sequence.length - 1;
}

function displayArticle(position) {
  const card = cards.get(article.uid);
  readerButtons(card);
  byId("reader").hidden = false;
  library.hidden = true;
  renderArticle(article, card, prefs.lang, position);
}

async function openArticle(id, paper, fromList) {
  const ticket = ++task;
  clearTimeout(searchTimer);
  if (fromList) {
    if (!article) sequence = visible;
    const route = (paper ? "#paper/" : "#blog/") + id;
    if (article) {
      history.replaceState(history.state, "", route);
    } else {
      history.replaceState({ top: library.scrollTop }, "", listPath());
      history.pushState({ listed: true }, "", route);
    }
  }
  leaveReader();
  loading(paper ? "正在打开论文摘要" : "正在打开文章");
  try {
    if (!cards.has(id)) await collection(paper ? "papers" : "blogs");
    if (ticket !== task) return;
    const item = cards.get(id);
    if (!item || item.paper !== paper) {
      message("没有找到这篇内容", "search-x", `<button class="plain" data-view="${paper ? "papers" : "blogs"}">返回文库</button>`);
      return;
    }
    if (!sequence.includes(item)) {
      filters = initial(paper ? "papers" : "blogs");
      const preview = paper && !catalog.papers.items && Object.entries(catalog.papers.first || {})
        .find(([, papers]) => papers.includes(item));
      if (preview) {
        filters.order = preview[0];
        items = sequence = preview[1];
        expandPapers(sequence, ticket, filters.order);
      } else {
        items = await collection(filters.view);
        if (ticket !== task) return;
        sequence = filterItems(items, filters).visible;
      }
    }
    const doc = await details(item);
    if (ticket !== task) return;
    article = doc;
    mark(item, "seen", true);
    navigation(items, filters);
    displayArticle(item.position);
    scroll.focus({ preventScroll: true });
  } catch (error) {
    failed(error, ticket);
  }
}

function navigate() {
  clearTimeout(searchTimer);
  closeMenus();
  drawer(false);
  const path = location.hash.slice(1);
  const match = /^(blog|paper)\/([0-9a-f]{20})$/.exec(path);
  if (match) {
    openArticle(match[2], match[1] === "paper", false);
  } else {
    filters = parseList(path);
    query.value = filters.query;
    draw(history.state?.top || 0);
  }
}

function back() {
  if (history.state?.listed) history.back();
  else draw();
}

function move(delta) {
  if (!article) return;
  const item = sequence[sequence.indexOf(cards.get(article.uid)) + delta];
  if (item) openArticle(item.uid, item.paper, true);
}

function refreshMarks() {
  if (article) {
    readerTools(cards.get(article.uid));
    const group = filters.view === "favorites" ? [...cards.values()].filter(c => c.favorite) : items;
    navigation(group, filters);
  } else {
    draw(library.scrollTop);
  }
}

function toggle(id, field) {
  const item = cards.get(id);
  const value = !item[field];
  mark(item, field, value);
  refreshMarks();
  if (field === "favorite") notify(value ? "已加入收藏" : "已取消收藏");
  else notify(value ? "已标为已读" : "已标为未读");
}

function changeFont(delta = 0) {
  const position = article ? updateProgress() : 0;
  const size = Math.min(24, Math.max(14, prefs.font + delta));
  if (delta) preference("font", size);
  byId("reader").style.setProperty("--reading-size", size + "px");
  byId("font-value").textContent = size + " px";
  if (article) scroll.scrollTop = position * (scroll.scrollHeight - scroll.clientHeight);
}

function about() {
  const blogs = catalog.blogs;
  const papers = catalog.papers;
  const matched = blogs.items.filter(c => c.hn).length;
  byId("blog-stats").textContent =
    `收录 ${number(blogs.count)} 篇，其中 ${number(matched)} 篇匹配到公开讨论。最近更新于 ${dateText(blogs.updated, true)}。`;
  byId("paper-stats").textContent =
    `收录 ${papers.years.slice().reverse().join("、")} 年 ${Object.keys(papers.sources).length} 个会议的 ${number(papers.count)} 篇论文。${dateText(papers.updated, true)} 匹配到 ${number(papers.cited)} 条引用记录。`;
  byId("about").showModal();
}

function drawer(open) {
  const modal = open && narrow.matches;
  const sidebar = byId("sidebar");
  const wasOpen = sidebar.classList.contains("open");
  sidebar.classList.toggle("open", modal);
  sidebar.inert = narrow.matches && !modal;
  library.inert = modal;
  byId("shade").hidden = !modal;
  byId("open-sidebar").setAttribute("aria-expanded", String(modal));
  if (modal) byId("close-sidebar").focus();
  else if (wasOpen && narrow.matches) byId("open-sidebar").focus();
}

function closeMenus(except) {
  for (const button of document.querySelectorAll("[data-menu]")) {
    const menu = byId(button.dataset.menu);
    if (menu === except) continue;
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }
}

document.addEventListener("click", async event => {
  const target = event.target;
  const button = target.closest("button, a");
  const data = button?.dataset || {};
  if (button?.classList.contains("close") || target.tagName === "DIALOG" || target.closest("#lightbox")) {
    target.closest("dialog").close();
    return;
  }
  if ("retry" in data) return ready ? navigate() : start();
  if (!ready) return;
  if (data.menu) {
    const menu = byId(data.menu);
    closeMenus(menu);
    menu.hidden = !menu.hidden;
    button.setAttribute("aria-expanded", String(!menu.hidden));
    return;
  }
  if (!data.font) closeMenus();
  if (button?.id === "open-sidebar") return drawer(true);
  if (button?.id === "close-sidebar" || target.id === "shade") return drawer(false);
  if ("about" in data || button?.id === "sync-info") return about();
  if (data.target) return byId(data.target).scrollIntoView({ behavior: "smooth" });
  if (data.save) return toggle(data.save, "favorite");
  if (data.remove) return select(data.remove, "");
  for (const type of ["view", "source", "topic", "tag", "sort", "year"]) {
    if (!(type in data)) continue;
    event.preventDefault();
    drawer(false);
    return select(type === "sort" ? "order" : type, data[type], byId("navigation").contains(button));
  }
  if (data.page) return select("page", Number(data.page));
  if (data.layout) {
    preference(filters.view, data.layout);
    return draw();
  }
  if (data.font) return changeFont(Number(data.font));
  if (data.lang && article) {
    preference("lang", data.lang);
    return displayArticle(updateProgress());
  }
  if ("copy" in data) {
    try {
      await navigator.clipboard.writeText(button.closest(".code").querySelector("code").textContent);
      notify("代码已复制");
    } catch {
      notify("请选中代码后手动复制");
    }
    return;
  }
  if (target.classList.contains("figure")) {
    byId("lightbox").querySelector("img").src = target.src;
    byId("lightbox").showModal();
    return;
  }
  const row = target.closest("[data-card]");
  if (row && (!button || data.open) && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
    event.preventDefault();
    openArticle(row.dataset.card, cards.get(row.dataset.card).paper, true);
  }
});

document.addEventListener("keydown", event => {
  if (!ready || document.querySelector("dialog[open]") || event.isComposing) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    drawer(false);
    if (article) draw();
    library.scrollTop = 0;
    query.focus();
    query.select();
  }
  if (event.key === "Escape") {
    if (document.querySelector(".popover:not([hidden])")) closeMenus();
    else if (!byId("shade").hidden) drawer(false);
    else if (article) back();
    else if (query.value) byId("clear-query").click();
  }
  if (!article || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "ArrowLeft") move(-1);
  if (event.key === "ArrowRight") move(1);
});

query.oninput = event => {
  clearTimeout(searchTimer);
  byId("clear-query").hidden = !query.value;
  if (!event.isComposing) searchTimer = setTimeout(() => select("query", query.value.trim()), 180);
};
byId("clear-query").onclick = () => {
  query.value = "";
  select("query", "");
  query.focus();
};
byId("unread").onchange = event => select("unread", event.target.checked);
byId("back").onclick = back;
byId("previous").onclick = () => move(-1);
byId("next").onclick = () => move(1);
byId("save-article").onclick = () => toggle(article.uid, "favorite");
byId("toggle-seen").onclick = () => toggle(article.uid, "seen");
scroll.onscroll = () => {
  if (!article) return;
  updateProgress();
  clearTimeout(scrollTimer);
  scrollTimer = setTimeout(savePosition, 400);
};
window.addEventListener("pagehide", savePosition);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) savePosition();
});
window.addEventListener("popstate", () => {
  if (ready) navigate();
});
narrow.addEventListener("change", () => drawer(false));
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  if (ready && !article) resizeTimer = setTimeout(fitTags, 100);
});

async function start() {
  try {
    loading("正在打开文库");
    await startLibrary();
    ready = true;
    query.disabled = false;
    changeFont();
    onMarksChanged(refreshMarks);
    navigation(catalog.blogs.items, filters);
    navigate();
  } catch (error) {
    failed(error, task);
  }
}

start();
