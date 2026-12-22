const $ = (id) => document.getElementById(id);
const state = { documents: [], current: null, page: 1, source: null, chats: new Map(), poll: 0 };

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(`/api/documents${path}`, options);
  } catch {
    throw new Error("השרת לא מגיב. כדאי לבדוק שהוא פועל.");
  }
  const body = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "משהו השתבש. אפשר לנסות שוב.");
  return body;
}

let toastTimer;
function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 7000);
}

// dir="auto" goes by the first letter, which is wrong for Hebrew text that opens with an English term.
const direction = (text) => (/[\u0590-\u05ff]/.test(text) ? "rtl" : "ltr");
const title = (doc) => doc.name.replace(/\.pdf$/i, "");
const show = (section) => ["welcome", "indexing", "chat"].forEach((id) => ($(id).hidden = id !== section));

// Library

async function refresh() {
  const { documents, missing_keys: missing } = await api("");
  state.documents = documents;
  if (missing.length) toast(`חסרים מפתחות בקובץ ‎.env: ${missing.join(", ")}`);
  renderLibrary();
}

function renderLibrary() {
  $("documents").replaceChildren(...state.documents.map((doc) => {
    const open = el("button", { className: "doc", type: "button", onclick: () => select(doc) },
      el("strong", { textContent: title(doc) }),
      el("small", { textContent: doc.status === "ready" ? `${doc.pages} עמודים` : "בעיבוד" }));
    open.setAttribute("aria-current", doc.id === state.current?.id);
    const remove = el("button", { className: "remove", type: "button", textContent: "×", onclick: () => removeDocument(doc, remove) });
    remove.setAttribute("aria-label", `מחיקת ${title(doc)}`);
    return el("li", {}, open, ...(doc.status === "ready" ? [remove] : []));
  }));
}

async function removeDocument(doc, button) {
  if (!confirm(`למחוק את "${title(doc)}"?`)) return;
  button.disabled = true;
  try {
    await api(`/${doc.id}`, { method: "DELETE" });
    state.chats.delete(doc.id);
    if (state.current?.id === doc.id) home();
    await refresh();
  } catch (error) {
    button.disabled = false;
    toast(error.message);
  }
}

function home() {
  state.current = null;
  $("viewer").hidden = true;
  show("welcome");
  renderLibrary();
}

function select(doc) {
  clearTimeout(state.poll);
  state.current = doc;
  renderLibrary();
  if (doc.status === "ready") openChat(doc);
  else watch(doc.id);
}

// Upload and indexing

async function upload(file) {
  const body = new FormData();
  body.append("file", file);
  await start(() => api("", { method: "POST", body }));
}

async function start(request) {
  try {
    const doc = await request();
    await refresh();
    select(state.documents.find((item) => item.id === doc.id) ?? doc);
  } catch (error) {
    toast(error.message);
  }
}

const STAGES = ["read", "split", "embed", "store", "done"];
const STEPS = [
  ["read", "קריאת העמודים", (d) => d.pages || ""],
  ["split", "חלוקה לקטעים", (d) => d.chunks || ""],
  ["embed", "המרת הקטעים לווקטורים", (d) => (d.chunks ? `${d.embedded} / ${d.chunks}` : "")],
  ["store", "שמירה במאגר הווקטורים", () => ""],
];

function renderSteps(doc) {
  $("indexing-name").textContent = title(doc);
  const now = STAGES.indexOf(doc.stage);
  if ($("steps").children.length !== STEPS.length) {
    $("steps").replaceChildren(...STEPS.map(([, label]) => el("li", {}, el("span", { textContent: label }), el("b"))));
  }
  STEPS.forEach(([stage, , value], i) => {
    const row = $("steps").children[i];
    const step = STAGES.indexOf(stage);
    row.className = step < now ? "done" : step === now ? "active" : "";
    row.lastChild.textContent = value(doc);
  });
}

async function watch(id) {
  $("viewer").hidden = true;
  show("indexing");
  try {
    const doc = await api(`/${id}`);
    if (state.current?.id !== id) return;
    renderSteps(doc);
    if (doc.status === "working") {
      state.poll = setTimeout(() => watch(id), 350);
    } else if (doc.status === "ready") {
      await refresh();
      state.poll = setTimeout(() => state.current?.id === id && select(doc), 700);
    } else {
      toast(doc.error);
      home();
      await refresh();
    }
  } catch (error) {
    toast(error.message);
    home();
  }
}

// Conversation

function openChat(doc) {
  show("chat");
  $("chat-name").textContent = title(doc);
  $("chat-info").textContent = `${doc.pages} עמודים, ${doc.chunks} קטעים`;
  if (!state.chats.has(doc.id)) {
    const starter = el("div", { className: "starter" }, el("p", { textContent: "על מה תרצו לשאול?" }),
      ...(doc.questions ?? []).map((text) => el("button", { type: "button", textContent: text, onclick: () => ask(text) })));
    state.chats.set(doc.id, [starter]);
  }
  $("messages").replaceChildren(...state.chats.get(doc.id));
  $("messages").scrollTop = $("messages").scrollHeight;
  showPage(1);
  if (matchMedia("(max-width: 1080px)").matches) $("viewer").hidden = true;
  else $("question").focus();
}

function renderAnswer(result) {
  if (!result.found) {
    return el("div", { className: "missing" },
      el("strong", { textContent: "אין לזה תשובה במסמך." }),
      el("span", { textContent: "אפשר לנסח את השאלה אחרת, או לשאול על נושא אחר." }));
  }
  const root = el("div");
  const activate = (source) => {
    document.querySelectorAll(".on").forEach((node) => node.classList.remove("on"));
    root.querySelectorAll(`[data-source="${source.number}"]`).forEach((node) => node.classList.add("on"));
    showPage(source.page, source);
  };
  const chip = (source) => {
    const node = el("button", { type: "button", className: "cite", textContent: source.number, onclick: () => activate(source) });
    node.dataset.source = source.number;
    node.setAttribute("aria-label", `מקור ${source.number}, עמוד ${source.page}`);
    return node;
  };
  const answer = el("div", { className: "answer" },
    ...result.points.map((point) => el("p", { dir: direction(point.text) }, point.text, chip(result.sources[point.source - 1]))));
  const cards = result.sources.map((source) => {
    const text = el("span", { className: "text", dir: direction(source.text) });
    // Start near the first quote, so the evidence is visible in the short preview.
    let position = source.quotes.length && source.quotes[0][0] > 90 ? source.quotes[0][0] : 0;
    if (position) text.append("… ");
    for (const [from, to] of source.quotes) {
      text.append(source.text.slice(position, from), el("mark", { textContent: source.text.slice(Math.max(from, position), to) }));
      position = Math.max(position, to);
    }
    text.append(source.text.slice(position));
    const card = el("button", { type: "button", className: "source", onclick: () => activate(source) },
      el("span", { className: "cite", textContent: source.number }),
      el("small", {}, el("span", { textContent: `עמוד ${source.page}` }), el("span", { textContent: `התאמה ${Math.round(source.score * 100)}%` })),
      text);
    card.dataset.source = source.number;
    return card;
  });
  root.append(answer, el("div", { className: "sources" }, ...cards));
  return root;
}

async function ask(text) {
  const question = text.trim();
  const doc = state.current;
  const submit = $("form").querySelector("button");
  if (question.length < 2 || !doc || submit.disabled) return;
  const chat = state.chats.get(doc.id);
  if (chat[0]?.className === "starter") chat.shift().remove();
  const heading = el("h3", { className: "ask", dir: direction(question), textContent: question });
  const waiting = el("p", { className: "waiting", textContent: "מחפש במסמך" });
  chat.push(heading, waiting);
  $("messages").append(heading, waiting);
  heading.scrollIntoView({ block: "start" });
  $("question").value = "";
  $("question").dir = "rtl";
  submit.disabled = true;
  let reply;
  try {
    reply = renderAnswer(await api(`/${doc.id}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }));
  } catch (error) {
    reply = el("div", { className: "missing" }, el("strong", { textContent: "לא התקבלה תשובה." }), el("span", { textContent: error.message }));
  }
  chat[chat.indexOf(waiting)] = reply;
  waiting.replaceWith(reply);
  submit.disabled = false;
  if (state.current?.id === doc.id) {
    heading.scrollIntoView({ block: "start" });
    if (!matchMedia("(max-width: 1080px)").matches) reply.querySelector(".source")?.click();
  }
}

// Page viewer

async function showPage(number, source = null) {
  const doc = state.current;
  if (!doc) return;
  state.page = number;
  $("viewer").hidden = false;
  $("page-label").textContent = `עמוד ${number} מתוך ${doc.pages}`;
  $("previous").disabled = number <= 1;
  $("next").disabled = number >= doc.pages;
  const image = $("page-image");
  const token = (state.source = Symbol());
  document.querySelectorAll(".box").forEach((box) => box.remove());
  image.src = `/api/documents/${doc.id}/pages/${number}.png`;
  image.alt = `עמוד ${number}`;
  try {
    await image.decode();
  } catch {
    return;
  }
  if (state.source !== token) return;
  $("sheet").style.setProperty("--ratio", image.naturalWidth / image.naturalHeight);
  if (!source) return void ($("sheet-scroll").scrollTop = 0);
  const draw = (box, className, i) => {
    const node = el("div", { className });
    Object.assign(node.style, { left: `${box.x}%`, top: `${box.y - 0.25}%`, width: `${box.w}%`, height: `${box.h + 0.5}%`, animationDelay: `${i * 0.12}s` });
    $("sheet").append(node);
    return node;
  };
  source.boxes.forEach((box) => draw(box, "box", 0));
  const quotes = source.quote_boxes.map((box, i) => draw(box, "box quote", i));
  const target = quotes[0] ?? document.querySelector(".box");
  if (target) $("sheet-scroll").scrollTop = target.offsetTop - $("sheet-scroll").clientHeight * 0.35;
}

// Events

$("add").onclick = $("choose").onclick = () => $("file").click();
$("file").onchange = () => {
  if ($("file").files[0]) upload($("file").files[0]);
  $("file").value = "";
};
$("sample").onclick = () => start(() => api("/sample", { method: "POST" }));
$("form").onsubmit = (event) => {
  event.preventDefault();
  ask($("question").value);
};
$("question").oninput = () => ($("question").dir = $("question").value ? direction($("question").value) : "rtl");
$("previous").onclick = () => showPage(state.page - 1);
$("next").onclick = () => showPage(state.page + 1);
$("close").onclick = () => ($("viewer").hidden = true);
addEventListener("dragover", (event) => {
  event.preventDefault();
  document.body.classList.add("dragging");
});
addEventListener("dragleave", (event) => event.relatedTarget || document.body.classList.remove("dragging"));
addEventListener("drop", (event) => {
  event.preventDefault();
  document.body.classList.remove("dragging");
  if (event.dataTransfer.files[0]) upload(event.dataTransfer.files[0]);
});

refresh()
  .then(() => (state.documents.length ? select(state.documents[0]) : home()))
  .catch((error) => {
    home();
    toast(error.message);
  });
