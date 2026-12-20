import { byId, dateText, escape, favoriteIcon, heat, icon, number, sourceName, topicButton, topicDot, tracks } from "./format.js";
import { catalog, favoriteCount, prefs } from "./library.js";

export const views = {
  blogs: ["前沿博客", "newspaper"],
  papers: ["顶会论文", "book-open-text"],
  favorites: ["我的收藏", "bookmark"],
};
const sorts = {
  blogs: { latest: "最新发布", points: "HN 积分最高", comments: "评论最多", oldest: "最早发布", short: "用时最短", long: "用时最长" },
  papers: { latest: "最新会议", citations: "引用最多", oldest: "最早会议" },
  favorites: { latest: "日期最新", oldest: "日期最早" },
};
const papersFirst = ["智能体", "大模型", "多智能体", "推理", "口头报告", "Spotlight"];
const pageSize = 24;

function compare(a, b, order) {
  const citationDiff = (b.citations ?? -1) - (a.citations ?? -1);
  if (order === "citations" && citationDiff) return citationDiff;
  if (order === "points" || order === "comments") {
    const diff = (b.hn?.[order] ?? -1) - (a.hn?.[order] ?? -1);
    if (diff) return diff;
  }
  if (order === "short" && a.minutes !== b.minutes) return a.minutes - b.minutes;
  if (order === "long" && a.minutes !== b.minutes) return b.minutes - a.minutes;
  const byDate = b.date.localeCompare(a.date);
  if (byDate) return order === "oldest" ? -byDate : byDate;
  if (a.paper && b.paper) {
    const rank = { Oral: 0, Spotlight: 1 };
    return (rank[a.track] ?? 2) - (rank[b.track] ?? 2) || citationDiff;
  }
  return (b.hn?.points ?? -1) - (a.hn?.points ?? -1) || a.source.localeCompare(b.source);
}

export function filterItems(items, filters) {
  const { source, topic, year, unread, query, tag, view, order } = filters;
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const base = items.filter(item =>
    (!source || item.source === source) && (!topic || item.topic === topic) &&
    (!year || item.date.startsWith(year)) && (!unread || !item.seen) &&
    words.every(word => item.search.includes(word) || item.text?.includes(word))
  );
  const visible = base.filter(item => !tag || item.tags.includes(tag));
  if (!Object.hasOwn(sorts[view], order)) filters.order = "latest";
  visible.sort((a, b) => compare(a, b, filters.order));
  return { base, visible };
}

function navButton(type, key, label, count, active) {
  return `<button class="nav-item" data-${type}="${escape(key)}" aria-pressed="${active}">
    ${label}<span class="count">${number(count)}</span>
  </button>`;
}

export function navigation(items, { view, source, topic }) {
  const counts = { blogs: catalog.blogs.count, papers: catalog.papers.count, favorites: favoriteCount() };
  const date = view === "papers" ? catalog.papers.updated : catalog.blogs.updated;
  byId("sync-info").querySelector("span").textContent = "数据更新 " + dateText(date);
  byId("views").innerHTML = Object.entries(views).map(([key, [label, mark]]) =>
    navButton("view", key, icon(mark) + label, counts[key], view === key)
  ).join("");
  document.querySelectorAll(".mobile-bar [data-view]").forEach(button =>
    button.setAttribute("aria-pressed", String(button.dataset.view === view))
  );
  byId("source-label").textContent = { blogs: "博客来源", papers: "收录会议", favorites: "收藏来源" }[view];
  const countsFromIndex = view === "papers" && catalog.papers.sourceCounts;
  const publishers = new Map(Object.entries(countsFromIndex || {}));
  const topics = new Map(Object.entries(countsFromIndex ? catalog.papers.topicCounts : {}));
  if (!countsFromIndex) {
    for (const item of items) {
      publishers.set(item.source, (publishers.get(item.source) || 0) + 1);
      topics.set(item.topic, (topics.get(item.topic) || 0) + 1);
    }
  }
  const sources = { ...catalog.blogs.sources, ...catalog.papers.sources };
  const groups = view === "favorites" ? [...new Set([...catalog.blogs.topics, ...catalog.papers.topics])] : catalog[view].topics;
  byId("sources").innerHTML = Object.entries(sources).filter(([key]) => publishers.has(key)).map(([key, name]) =>
    navButton("source", key, sourceName(key, name), publishers.get(key), source === key)
  ).join("");
  byId("topics").innerHTML = groups.filter(name => topics.has(name)).map(name =>
    navButton("topic", name, topicDot(name) + escape(name), topics.get(name), topic === name)
  ).join("");
  byId("topic-group").hidden = !topics.size;
  byId("publisher-group").hidden = !publishers.size;
}

let choices = [];
let activeTag = "";

export function fitTags() {
  const quick = byId("quick-tags");
  const more = byId("more-tags");
  const options = activeTag ? [activeTag, ...choices.filter(name => name !== activeTag)] : choices;
  quick.innerHTML = `<button data-tag="" aria-pressed="${!activeTag}">全部标签</button>`;
  more.hidden = false;
  for (const label of options.slice(0, 7)) {
    const chip = document.createElement("button");
    chip.dataset.tag = label;
    chip.textContent = label;
    chip.setAttribute("aria-pressed", String(label === activeTag));
    quick.append(chip);
    if (quick.scrollWidth > quick.clientWidth + 1) {
      chip.remove();
      break;
    }
  }
  more.hidden = quick.childElementCount === options.length + 1;
  if (activeTag && quick.childElementCount === 1) {
    quick.firstElementChild.textContent = activeTag + " ×";
    quick.firstElementChild.setAttribute("aria-pressed", "true");
  }
}

function tagMenu(items, { view, tag }, preview) {
  const counts = new Map(Object.entries(preview ? catalog.papers.tagCounts : {}));
  if (!preview) {
    for (const item of items) {
      for (const name of item.tags) counts.set(name, (counts.get(name) || 0) + 1);
    }
  }
  const sorted = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a));
  const preferred = view === "papers" ? papersFirst.filter(name => counts.has(name)) : [];
  choices = [...new Set([...preferred, ...sorted])];
  activeTag = tag;
  fitTags();
  byId("tag-menu").innerHTML = choices.map(name =>
    `<button data-tag="${escape(name)}" aria-pressed="${tag === name}">${escape(name)}
      <span>${number(counts.get(name))}</span></button>`
  ).join("");
}

function menu(name, choices, value) {
  byId(name).querySelector("span").textContent = choices[value];
  const options = Object.entries(choices);
  if (name === "year") options.reverse();
  byId(name + "-menu").innerHTML = options.map(([id, label]) =>
    `<button data-${name}="${id}" aria-pressed="${value === id}">${label}${value === id ? icon("check") : ""}</button>`
  ).join("");
}

function toolbar(items, base, filters, preview) {
  const { view, year, order, unread } = filters;
  byId("unread").checked = unread;
  byId("query").placeholder = view === "papers" ? "搜索中英文标题、作者或标签" : "搜索标题、标签或正文";
  if (view === "favorites") byId("query").placeholder = "搜索收藏的博客和论文";
  byId("clear-query").hidden = !byId("query").value;
  menu("sort", sorts[view], order);
  const years = view === "papers" ? catalog.papers.years : [...new Set(items.map(item => item.date.slice(0, 4)))].sort().reverse();
  byId("year-host").hidden = years.length < 2 && !year;
  const options = { "": "全部年份" };
  for (const key of years) options[key] = key + " 年";
  if (year) options[year] = year + " 年";
  menu("year", options, year);
  document.querySelectorAll("[data-layout]").forEach(button =>
    button.setAttribute("aria-pressed", String(button.dataset.layout === prefs[view]))
  );
  tagMenu(base, filters, preview);
}

function renderCard(item, layout) {
  const name = item.chinese || item.title;
  const buttonTitle = item.favorite ? "取消收藏" : "加入收藏";
  const image = item.cover
    ? `<img loading="lazy" decoding="async" src="covers/${escape(item.cover)}" alt="">`
    : `<div class="no-cover ${item.source}"><img src="assets/${item.source}.png" alt="">${escape(item.name)}</div>`;
  const labels = item.tags.filter(tag => tag !== tracks[item.track] && tag !== "智能体")
    .slice(0, layout === "list" ? 3 : 1).map(tag =>
      `<button class="tag" data-tag="${escape(tag)}">${escape(tag)}</button>`).join("");
  const track = tracks[item.track];
  const type = item.paper ? "paper" : "blog";
  const extra = item.paper
    ? `<p class="english-title" lang="en">${escape(item.title)}</p><p class="authors" title="${escape(item.authors)}">${escape(item.authors)}</p>`
    : layout === "list" ? `<p class="excerpt">${escape(item.excerpt)}</p>` : "";
  return `<article class="card ${type} ${item.seen ? "seen" : ""}" data-card="${item.uid}">
    ${item.paper ? "" : `<div class="cover">${image}</div>`}
    <div class="card-info">
      <div class="metadata">
        ${sourceName(item.source, item.name)}
        <span class="date">${dateText(item.date)}</span>
        ${track ? `<span class="track ${item.track}">${track}</span>` : ""}
        ${item.paper ? "" : `<span class="duration">${icon("clock-3")}${item.minutes} 分钟</span>`}
        ${item.seen ? `<span class="read-check" title="已读">${icon("check-check")}</span>` : ""}
        <button class="icon-button save" data-save="${item.uid}" aria-pressed="${item.favorite}"
                title="${buttonTitle}" aria-label="${buttonTitle}">${favoriteIcon(item.favorite)}</button>
      </div>
      <h2><a href="#${type}/${item.uid}" title="${escape(name)}" data-open="${item.uid}">${escape(name)}</a></h2>
      ${extra}
      <div class="card-bottom">
        <div class="labels">${topicButton(item.topic)}${labels}</div>
        ${heat(item)}
      </div>
    </div>
  </article>`;
}

function pagination(page, total) {
  byId("pager").hidden = total <= 1;
  if (total <= 1) return;
  const output = [`<button data-page="${page - 1}" aria-label="上一页" ${page === 1 ? "disabled" : ""}>${icon("chevron-left")}</button>`];
  const pages = new Set([1, page - 1, page, page + 1, total]);
  let previous = 0;
  for (const index of [...pages].filter(n => n >= 1 && n <= total).sort((a, b) => a - b)) {
    if (index > previous + 1) output.push("<span>…</span>");
    output.push(`<button data-page="${index}" ${index === page ? 'aria-current="page"' : ""}>${index}</button>`);
    previous = index;
  }
  output.push(`<button data-page="${page + 1}" aria-label="下一页" ${page === total ? "disabled" : ""}>${icon("chevron-right")}</button>`);
  byId("pager").innerHTML = output.join("");
}

export function message(title, mark, action = "") {
  byId("cards").replaceChildren();
  byId("pager").hidden = true;
  byId("empty").hidden = false;
  byId("empty").innerHTML = `${icon(mark)}<h2>${escape(title)}</h2>${action}`;
}

export function drawList(items, result, filters, preview = false) {
  const { base, visible } = result;
  const total = preview ? catalog.papers.count : visible.length;
  const { view, source, topic } = filters;
  const sources = { ...catalog.blogs.sources, ...catalog.papers.sources };
  const heading = view === "favorites" ? views[view][0] : sources[source] || topic || views[view][0];
  byId("heading").textContent = heading;
  byId("total").textContent = number(total) + " 篇";
  document.title = heading + " · Agent 文库";
  const extra = [sources[source], topic].filter(x => x && x !== heading);
  byId("filters").hidden = !extra.length;
  byId("filters").innerHTML = extra.map(label => `<button class="plain" data-remove="${label === topic ? "topic" : "source"}">
    ${escape(label)}${icon("x")}</button>`).join("");
  navigation(items, filters);
  toolbar(items, base, filters, preview);
  byId("empty").hidden = true;
  const totalPages = Math.ceil(total / pageSize);
  filters.page = Math.max(1, Math.min(filters.page, totalPages));
  if (!visible.length) {
    if (view === "favorites" && !items.length) {
      message("还没有收藏", "bookmark", '<button class="plain" data-view="blogs">浏览前沿博客</button>');
    } else {
      const title = view === "papers" ? "没有匹配的论文" : "没有匹配的文章";
      message(title, "search-x", `<button class="plain" data-view="${view}">清除筛选</button>`);
    }
    return;
  }
  const offset = (filters.page - 1) * pageSize;
  byId("cards").className = "cards " + prefs[view];
  byId("cards").innerHTML = visible.slice(offset, offset + pageSize).map(item => renderCard(item, prefs[view])).join("");
  pagination(filters.page, totalPages);
}
