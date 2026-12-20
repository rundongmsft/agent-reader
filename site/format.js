export const byId = id => document.getElementById(id);

const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => entities[char]);
}

export function icon(name) {
  return `<i class="icon i-${name}" aria-hidden="true"></i>`;
}

export function external(url, html, cls = "", title = "") {
  if (!/^https?:\/\/[^\s]/i.test(url)) return html;
  return `<a href="${escape(url)}" class="${cls}" title="${escape(title)}"
             target="_blank" rel="noopener noreferrer">${html}</a>`;
}

export function number(value) {
  return value.toLocaleString("zh-CN");
}

export function sourceName(id, name) {
  if (!["openai", "anthropic", "microsoft", "google", "qwen"].includes(id)) {
    return `<span class="source-name conference">${icon("book-open-text")}${escape(name)}</span>`;
  }
  const label = id === "microsoft" ? 'Microsoft<span class="org-type"> Research</span>' : escape(name);
  return `<span class="source-name" title="${escape(name)}"><img alt="" src="assets/${id}.png"><span>${label}</span></span>`;
}

export function dateText(date, long = false) {
  if (!date) return "";
  const [year, month, day] = date.split("-").map(Number);
  if (!day) return `${year}年${month}月`;
  const prefix = long || year !== new Date().getFullYear() ? year + "年" : "";
  return `${prefix}${month}月${day}日`;
}

export function heat(item, detailed = false) {
  if (item.paper) {
    if (item.citations == null) {
      return `<span class="heat missing" title="暂无匹配的 OpenAlex 记录">${detailed ? "OpenAlex 暂无引用数据" : "被引 —"}</span>`;
    }
    const version = item.preprint ? "预印本被引" : "被引";
    const label = `${detailed ? "OpenAlex · " : ""}${version} ${number(item.citations)} 次`;
    return external(`https://openalex.org/${item.work}`, label + icon("arrow-up-right"),
      "heat citations", `OpenAlex 引用次数 · ${item.updated}`);
  }
  if (!item.hn) {
    return `<span class="heat missing" title="暂无匹配的 Hacker News 讨论">${detailed ? "Hacker News 暂无讨论数据" : "HN —"}</span>`;
  }
  const { id, points, comments, updated } = item.hn;
  const label = `<b>${detailed ? "Hacker News" : "HN"}</b> ${number(points)} 分 · ${number(comments)} 评论`;
  return external(`https://news.ycombinator.com/item?id=${id}`, label, "heat discussion",
    `Hacker News 最高分讨论帖 · ${updated}`);
}

const colors = {
  "架构与编排": "violet",
  "记忆与上下文": "orange",
  "工具与协议": "cyan",
  "编程智能体": "blue",
  "评测与安全": "rose",
  "模型与训练": "gold",
  "应用实践": "green",
  "智能体与协作": "violet",
  "记忆与检索": "orange",
  "推理与规划": "blue",
  "多模态与具身": "cyan",
  "效率与部署": "teal",
  "训练与对齐": "green",
  "模型与应用": "violet",
};

export const tracks = {
  Oral: "口头报告", Spotlight: "Spotlight", Poster: "海报", Long: "长文", Short: "短文", Main: "主会",
};

export function topicDot(name) {
  return `<i class="topic-dot ${colors[name]}"></i>`;
}

export function topicButton(name) {
  return `<button class="topic-label ${colors[name]}" data-topic="${escape(name)}"
          title="在当前列表中按主题筛选">${escape(name)}</button>`;
}

export function favoriteIcon(active) {
  return active ? '<span class="bookmark-filled"></span>' : icon("bookmark");
}

let noticeTimer;
export function notify(text) {
  clearTimeout(noticeTimer);
  byId("toast").textContent = text;
  byId("toast").hidden = false;
  noticeTimer = setTimeout(() => byId("toast").hidden = true, 2400);
}
