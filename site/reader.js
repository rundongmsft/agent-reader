import { byId, dateText, escape, external, favoriteIcon, heat, icon, sourceName, topicButton, tracks } from "./format.js";

function linkedText(block) {
  let rest = block.text;
  let html = "";
  for (const [label, url] of block.links || []) {
    const index = rest.indexOf(label);
    if (index < 0) continue;
    html += escape(rest.slice(0, index));
    html += external(url, escape(label));
    rest = rest.slice(index + label.length);
  }
  return html + escape(rest);
}

function blockHtml(block, original, index, compare = false) {
  if (block.kind === "image") {
    if (!block.file) {
      return external(block.src, icon("external-link") + "查看原图", "image-link");
    }
    return `<img class="figure" src="images/${escape(block.file)}" alt="${escape(block.text)}" title="点击放大">`;
  }
  if (block.kind === "code") {
    return `<div class="code">
      <div><span>${escape(block.language || "Code")}</span><button class="plain" data-copy>${icon("copy")}复制</button></div>
      <pre><code>${escape(block.text)}</code></pre>
    </div>`;
  }
  if (block.kind === "table") {
    const rows = block.rows.map((row, i) => {
      const cells = row.map((text, j) => {
        const source = original?.rows?.[i]?.[j];
        const extra = compare && source && text && text !== source
          ? `<div class="english">${escape(source)}</div>` : "";
        return `<td>${escape(text || source)}${extra}</td>`;
      });
      return `<tr>${cells.join("")}</tr>`;
    });
    return `<div class="table-wrap"><table>${rows.join("")}</table></div>`;
  }
  const pending = !block.text && original;
  const text = linkedText(pending ? original : block);
  const tag = ["h2", "h3", "blockquote", "figcaption"].includes(block.kind) ? block.kind : "p";
  const classes = [block.kind === "li" ? "bullet" : "", pending ? "untranslated" : ""];
  const id = index != null ? ` id="block-${index}"` : "";
  return `<${tag}${id} class="${classes.join(" ")}">${text}</${tag}>`;
}

function bilingual(block, original, index) {
  const chinese = blockHtml(block, original, index, true);
  if (block.kind === "code" || block.kind === "image" || !block.text || block.text === original.text) {
    return chinese;
  }
  return `<div class="pair">${chinese}<div class="english">${blockHtml(original)}</div></div>`;
}

function articleText(doc, lang) {
  const original = doc.body;
  if (lang === "en" || doc.mode === "native") {
    return original.map((block, index) => blockHtml(block, null, index)).join("");
  }
  const aligned = original.length === doc.translated.length &&
    original.every((block, i) => block.kind === doc.translated[i].kind);
  if (lang === "both" && aligned) {
    return doc.translated.map((block, i) => bilingual(block, original[i], i)).join("");
  }
  const chinese = doc.translated.map((block, i) => blockHtml(block, original[i], i)).join("");
  // Localized editions may have a different number of sections from the English edition.
  if (lang === "both") {
    return chinese + `<hr><h2 id="original-heading">英文原文</h2>` + articleText(doc, "en").replaceAll('id="block-', 'id="en-');
  }
  return chinese;
}

function abstractText(doc, lang) {
  const zh = `<h2>中文摘要</h2><p>${escape(doc.translation)}</p>`;
  const en = `<h2 lang="en">Abstract</h2><p lang="en">${escape(doc.abstract)}</p>`;
  const origins = { conference: "会议论文集", paperlists: "Paper Copilot", openalex: "OpenAlex" };
  const attribution = `<div class="abstract-credit">摘要来源 · ${origins[doc.abstract_source]}${lang !== "en" ? "　中文由机器翻译" : ""}</div>`;
  return (lang === "zh" ? zh : lang === "en" ? en : zh + en) + attribution;
}

function tableOfContents() {
  const body = byId("article-body");
  const outline = byId("outline");
  let headings = [...body.querySelectorAll("h2[id], h3[id]")];
  if (headings.length > 20) headings = headings.filter(h => h.tagName === "H2");
  outline.hidden = headings.length < 2;
  if (outline.hidden) {
    outline.innerHTML = "";
    return;
  }
  const nested = headings.some(h => h.tagName === "H2");
  const chapter = h => `<button class="${nested && h.tagName === "H3" ? "sub" : ""}"
    title="${escape(h.textContent)}" data-target="${h.id}">${escape(h.textContent)}</button>`;
  outline.innerHTML = `<h3>${icon("list-tree")}文章目录</h3>${headings.map(chapter).join("")}`;
}

export function updateProgress() {
  const area = byId("reading-scroll");
  const fraction = area.scrollTop / Math.max(1, area.scrollHeight - area.clientHeight);
  byId("progress").style.transform = `scaleX(${Math.min(1, fraction)})`;
  const chapters = byId("outline").querySelectorAll("[data-target]");
  let active;
  for (const item of chapters) {
    if (byId(item.dataset.target)?.getBoundingClientRect().top < 160) active = item;
  }
  for (const item of chapters) item.classList.toggle("current", item === active);
  return fraction;
}

export function readerTools(card) {
  const bookmark = byId("save-article");
  bookmark.title = card.favorite ? "取消收藏" : "加入收藏";
  bookmark.setAttribute("aria-label", bookmark.title);
  bookmark.setAttribute("aria-pressed", String(card.favorite));
  bookmark.innerHTML = favoriteIcon(card.favorite);
  const seen = byId("toggle-seen");
  seen.title = card.seen ? "标为未读" : "标为已读";
  seen.setAttribute("aria-label", seen.title);
  seen.innerHTML = icon(card.seen ? "book-open-check" : "circle-dashed");
}

export function renderArticle(doc, card, lang, position) {
  const native = doc.mode === "native";
  const en = lang === "en" && !native;
  const version = {
    official: "官方译文",
    local: "中文译文",
    native: "中文原文",
  }[doc.mode];
  const label = doc.official_url ? external(doc.official_url, "官方中文" + icon("arrow-up-right")) : version;
  const tags = card.tags.map(tag => `<button class="text-tag" data-tag="${escape(tag)}"># ${escape(tag)}</button>`);
  const byline = doc.paper
    ? `<span>${tracks[doc.track] || "主会论文"}</span>`
    : `<span>${card.minutes} 分钟阅读</span><span>${label}</span>`;
  const pdfLabel = doc.pdf?.startsWith("https://arxiv.org/") ? "预印本 PDF" : "论文 PDF";
  const pdf = doc.paper ? external(doc.pdf, icon("file-down") + pdfLabel, "paper-pdf") : "";
  const name = en ? doc.title : doc.chinese;
  document.title = name + " · Agent 文库";
  byId("open-original").href = doc.url;
  byId("open-original").querySelector("span").textContent = doc.paper ? "会议页面" : "原文链接";
  byId("article-heading").innerHTML = `
    <div class="byline">
      ${sourceName(card.source, card.name)}
      <span>${dateText(card.date, true)}</span>${byline}
    </div>
    <h1>${escape(name)}</h1>
    ${!en && !native ? `<p class="original-title" lang="en">${escape(doc.title)}</p>` : ""}
    ${doc.paper ? `<p class="authors">${escape(doc.authors)}</p>` : ""}
    <div class="keywords">${topicButton(card.topic)}${tags.join("")}</div>
    <div class="references">${pdf}${heat(card, true)}</div>`;
  byId("language").hidden = native;
  byId("language").querySelectorAll("button").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.lang === lang));
  });
  readerTools(card);
  byId("article-body").innerHTML = doc.paper ? abstractText(doc, lang) : articleText(doc, lang);
  tableOfContents();
  const area = byId("reading-scroll");
  const restore = () => {
    area.scrollTop = position * Math.max(0, area.scrollHeight - area.clientHeight);
    updateProgress();
  };
  restore();
  const images = [...area.querySelectorAll(".figure")];
  if (images.length && position > 0) {
    const initial = area.scrollTop;
    Promise.allSettled(images.map(img => img.decode())).then(() => {
      if (area.scrollTop === initial && images[0].isConnected) restore();
    });
  }
}
