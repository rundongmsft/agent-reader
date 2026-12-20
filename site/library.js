import { notify } from "./format.js";

const prefix = "agent-reader:v1:";
const marks = new Map();
const requests = new Map();
let storageWarning = false;

export const prefs = { blogs: "grid", papers: "list", favorites: "list", font: 17, lang: "zh" };
export const catalog = {};
export const cards = new Map();

function storageError() {
  if (storageWarning) return;
  storageWarning = true;
  notify("浏览器存储不可用，本次阅读记录仅在当前页面有效");
}

function save(key, data) {
  try {
    if (data) localStorage.setItem(prefix + key, JSON.stringify(data));
    else localStorage.removeItem(prefix + key);
  } catch {
    storageError();
  }
}

function parse(value) {
  try {
    return JSON.parse(value) || {};
  } catch {
    return {};
  }
}

function restore() {
  try {
    const options = parse(localStorage.getItem(prefix + "prefs"));
    for (const name of ["blogs", "papers", "favorites"]) {
      if (["grid", "list"].includes(options[name])) prefs[name] = options[name];
    }
    if (Number.isInteger(options.font) && options.font >= 14 && options.font <= 24) prefs.font = options.font;
    if (["zh", "both", "en"].includes(options.lang)) prefs.lang = options.lang;
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(prefix)) continue;
      const id = key.slice(prefix.length);
      if (/^[a-f0-9]{20}$/.test(id)) marks.set(id, parse(localStorage.getItem(key)));
    }
  } catch {
    storageError();
  }
}

export function preference(key, value) {
  prefs[key] = value;
  save("prefs", prefs);
}

export function favoriteCount() {
  let count = 0;
  for (const state of marks.values()) if (state.favorite) count++;
  return count;
}

function applyMark(item) {
  const mark = marks.get(item.uid);
  item.seen = !!mark?.seen;
  item.favorite = !!mark?.favorite;
  item.position = Math.max(0, Math.min(1, Number(mark?.position) || 0));
}

export function mark(item, field, value) {
  if (item[field] === value) return;
  item[field] = value;
  const { seen, favorite, position } = item;
  const next = seen || favorite || position ? { seen, favorite, position } : null;
  if (next) marks.set(item.uid, next);
  else marks.delete(item.uid);
  save(item.uid, next);
}

export function onMarksChanged(callback) {
  window.addEventListener("storage", event => {
    if (event.key === null) {
      marks.clear();
      cards.forEach(applyMark);
    } else {
      if (!event.key.startsWith(prefix)) return;
      const id = event.key.slice(prefix.length);
      if (!/^[a-f0-9]{20}$/.test(id)) return;
      if (event.newValue === null) marks.delete(id);
      else marks.set(id, parse(event.newValue));
      if (cards.has(id)) applyMark(cards.get(id));
    }
    callback();
  });
}

function read(file, priority = "auto") {
  if (requests.has(file)) return requests.get(file);
  const index = !file.includes("/");
  const group = file.startsWith("posts/") ? catalog.blogs : catalog.papers;
  const suffix = index ? "" : `?v=${group.updated}-${group.count}`;
  const request = fetch("data/" + file + suffix, { cache: index ? "no-cache" : "default", priority }).then(response => {
    if (!response.ok) throw new Error(`${file} · ${response.status}`);
    return response.json();
  }).catch(error => {
    requests.delete(file);
    throw error;
  });
  requests.set(file, request);
  return request;
}

function index(items, paper) {
  const library = paper ? catalog.papers : catalog.blogs;
  return items.map(item => {
    // A first-page item may already have been saved or opened while the full index loaded.
    if (cards.has(item.uid)) return cards.get(item.uid);
    item.paper = paper;
    item.updated = library.updated;
    item.name = library.sources[item.source];
    item.search = [item.title, item.chinese, item.authors, item.name, item.date, item.track,
                   item.topic, ...item.tags, item.excerpt].join("\n").toLowerCase();
    applyMark(item);
    cards.set(item.uid, item);
    return item;
  });
}

export async function startLibrary() {
  restore();
  const [blogs, papers] = await Promise.all([read("blogs.json"), read("papers.json")]);
  catalog.blogs = blogs;
  catalog.papers = papers;
  blogs.items = index(blogs.items, false);
  blogs.count = blogs.items.length;
  for (const order of Object.keys(papers.first || {})) {
    papers.first[order] = index(papers.first[order], true);
  }
}

let paperLoad;
async function loadPapers() {
  if (!paperLoad) {
    const years = catalog.papers.years;
    paperLoad = Promise.all(years.map(year => read("papers/" + year + ".json", "low"))).then(parts => {
      catalog.papers.items = index(parts.flat(), true);
    }).catch(error => {
      paperLoad = null;
      throw error;
    });
  }
  return paperLoad;
}

export async function collection(view) {
  if (view === "blogs") return catalog.blogs.items;
  if (view === "papers" || [...marks].some(([uid, m]) => m.favorite && !cards.has(uid))) {
    await loadPapers();
  }
  if (view === "favorites") return [...cards.values()].filter(item => item.favorite);
  return catalog.papers.items;
}

export async function details(item) {
  const preview = item.paper && catalog.papers.firstDetails?.[item.uid];
  if (preview) return { ...item, ...preview };
  const file = item.paper ? "abstracts/" + item.uid.slice(0, 2) : "posts/" + item.uid[0];
  const group = await read(file + ".json", "high");
  const detail = group[item.uid];
  if (!detail) throw new Error("Missing detail " + item.uid);
  // Bound memory on long reading sessions. The browser can still cache the files.
  if (item.paper) {
    const files = [...requests.keys()].filter(path => path.startsWith("abstracts/"));
    if (files.length > 12) requests.delete(files[0]);
  }
  return { ...item, ...detail };
}

// Only fetch blog bodies when the user opens a post or searches beyond the titles.
let fullText;
export function loadText() {
  if (!fullText) {
    const groups = new Set(catalog.blogs.items.map(item => item.uid[0]));
    fullText = Promise.all([...groups].map(async prefix => {
      const posts = await read("posts/" + prefix + ".json", "low");
      for (const [uid, doc] of Object.entries(posts)) {
        const item = cards.get(uid);
        if (!item) continue;
        item.text = [...doc.body, ...doc.translated].map(block =>
          block.kind === "table" ? block.rows.flat().join(" ") : block.text
        ).join("\n").toLowerCase();
      }
    })).catch(error => {
      fullText = null;
      throw error;
    });
  }
  return fullText;
}
