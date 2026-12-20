// Forget Me UI. No framework, no network calls except to this same server.
// Sender names and subjects come from the mail itself, so every value is put in
// the page with textContent (never innerHTML).

import { LETTER_TYPES, NAME_PLACEHOLDER, letterTypeFor, letterSubject, letterBody } from "./letters.js";
import { initGuide, guideText } from "./guide.js";

const TOKEN = takeToken();
const TOKEN_PATTERN = /^[A-Za-z0-9_-]{16,}$/;
const STATUSES = ["Delete", "Access request", "Keep", "Ignore"];
const state = {
  summary: null,
  companies: [],
  sort: { key: "account_signal_emails", dir: -1 },
  selectedKey: null,
  selected: new Set(),   // company keys ticked for a bulk decision
  drafts: [],            // one per company decided Delete, from /api/drafts
  step: 1,               // the step page shown, 1 to 7
};

const $ = (id) => document.getElementById(id);

// Read the token from the link we print at startup, then remove it from the address bar and history.
function takeToken() {
  const token = new URLSearchParams(location.search).get("t") || "";
  history.replaceState(null, "", location.pathname);
  return token;
}

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === "text") node.textContent = value;
    else if (name === "class") node.className = value;
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

async function api(path, { method = "GET", body, headers = {} } = {}) {
  let resp;
  try {
    resp = await fetch(path, {
      method,
      body,
      headers: { "X-Forgetme-Token": TOKEN, ...headers },
      cache: "no-store",
    });
  } catch (_) {
    // No answer at all: the app was stopped (Quit, idle, Ctrl+C or docker compose down).
    throw new Error("Forget Me is not running. Start it again; your decisions are saved.");
  }
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      message = (await resp.json()).error || message;
    } catch (_) { /* not JSON; keep the generic message */ }
    throw new Error(message);
  }
  return resp;
}

function showError(message) {
  $("error").textContent = message;
}

function setProgress(message) {
  $("progress").textContent = message;
}

// ---- upload -------------------------------------------------------------

async function pollProgress() {
  try {
    const progress = await (await api("/api/progress")).json();
    if (progress.state === "running") {
      setProgress(`${progress.messages.toLocaleString()} messages read…`);
    }
  } catch (_) { /* a missed poll is harmless */ }
}

// Show which file was chosen and where it is up to. The drop hint is left alone.
function showChosen(name, status) {
  $("chosen").textContent = `File chosen: ${name}${status ? " (" + status + ")" : ""}`;
}

// Only one analysis runs at a time, so a second file cannot overwrite the first one's status.
let busy = false;

// A zip is the Google export as downloaded, not the mail file. Check the name and the zip
// signature, since a dropped file can have any name.
async function looksLikeZip(file) {
  if (/\.zip$/i.test(file.name)) return true;
  const head = new Uint8Array(await file.slice(0, 4).arrayBuffer());
  return head[0] === 0x50 && head[1] === 0x4b && head[2] === 0x03 && head[3] === 0x04;
}

async function analyze(file) {
  if (busy) {
    showError("Wait for the current file to finish, then choose the next one.");
    return;
  }
  busy = true;
  showError("");
  showChosen(file.name, "reading");
  setProgress("Reading the export…");
  const timer = setInterval(pollProgress, 400);
  try {
    if (await looksLikeZip(file)) throw new Error(guideText("zipError"));
    await api("/api/analyze", {
      method: "POST",
      body: file,
      headers: { "Content-Type": "application/octet-stream" },
    });
    showChosen(file.name, "done");
    await loadCompanies();
    const s = state.summary;
    setProgress(`${Number(s.messages).toLocaleString()} emails read · ` +
      `${Number(s.companies).toLocaleString()} companies found · ` +
      `${Number(s.likely_accounts).toLocaleString()} look like accounts. Continue to review them.`);
  } catch (err) {
    setProgress("");
    showChosen(file.name, "failed");
    showError(err.message);
  } finally {
    clearInterval(timer);
    busy = false;
  }
}

function wireUpload() {
  const input = $("file-input");
  const drop = $("drop");
  input.addEventListener("change", () => {
    if (input.files[0]) analyze(input.files[0]);
    input.value = "";
  });
  drop.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
  });
  for (const type of ["dragenter", "dragover"]) {
    drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.add("over"); });
  }
  for (const type of ["dragleave", "drop"]) {
    drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.remove("over"); });
  }
  drop.addEventListener("drop", (e) => {
    const file = e.dataTransfer.files[0];
    if (file) analyze(file);
  });
}

// ---- data ----------------------------------------------------------------

async function loadCompanies() {
  const view = await (await api("/api/companies")).json();
  state.summary = view.summary;
  state.companies = view.companies;
  // Keep ticks only for companies that are still in the results.
  const known = new Set(state.companies.map((c) => c.key));
  state.selected = new Set([...state.selected].filter((key) => known.has(key)));
  if (hasResults()) {
    renderSummary();
    fillCategories();
    render();
    renderTrack();
    loadDrafts();
  }
  renderNav();
}

function renderSummary() {
  const s = state.summary;
  const tiles = [
    [s.messages, "messages read"],
    [s.sent_messages, "sent messages (for request checks)"],
    [s.companies, "companies found"],
    [s.likely_accounts, "likely accounts"],
    [s.dormant, `dormant (no mail since ${s.dormant_before})`],
  ];
  $("summary").replaceChildren(...tiles.map(([value, label]) =>
    el("div", { class: "tile" }, [
      el("strong", { text: Number(value).toLocaleString() }),
      el("span", { text: label }),
    ])));
}

function fillCategories() {
  const select = $("f-category");
  const current = select.value;
  const categories = [...new Set(state.companies.map((c) => c.gmail_category).filter(Boolean))].sort();
  select.replaceChildren(
    el("option", { value: "", text: "All" }),
    ...categories.map((c) => el("option", { value: c, text: c })),
  );
  select.value = categories.includes(current) ? current : "";
}

// ---- table ---------------------------------------------------------------

// Status first, with an icon and colour per decision. The text label stays, so the
// meaning does not rely on colour alone.
const STATUS_STYLE = {
  "Delete": { icon: "✖", cls: "st-delete" },
  "Access request": { icon: "✉", cls: "st-access" },
  "Keep": { icon: "✔", cls: "st-keep" },
  "Ignore": { icon: "–", cls: "st-ignore" },
};

// The decision is a dropdown right in the row, so it can be set without opening the panel.
// Its clicks stop here, so changing it does not open the details.
function cellStatus(c) {
  const style = STATUS_STYLE[c.status];
  const select = el("select", { class: `status-select ${style ? style.cls : "st-none"}`,
    "aria-label": `Decision for ${c.domain}` });
  const options = [["", "○ Not decided"], ...Object.keys(STATUS_STYLE).map((s) =>
    [s, `${STATUS_STYLE[s].icon} ${s}`])];
  for (const [value, label] of options) select.append(el("option", { value, text: label }));
  select.value = c.status || "";
  select.addEventListener("click", (e) => e.stopPropagation());
  select.addEventListener("change", () => saveStatus(c.key, select.value));
  return select;
}

// Save one decision from the table, then re-read the companies so the follow-up columns
// and drafts agree with it.
async function saveStatus(key, status) {
  try {
    await api(`/api/triage/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ status }),
      headers: { "Content-Type": "application/json" },
    });
    showError("");
  } catch (err) {
    showError(err.message);
  }
  await loadCompanies().catch((err) => showError(err.message));
}

// The first column ticks companies for a bulk decision. Its header ticks every shown company.
const COLUMNS = [
  { key: "select", label: "", select: true, cell: (c) => cellSelect(c) },
  { key: "status", label: "Status", cell: (c) => cellStatus(c) },
  { key: "domain", label: "Domain", cell: (c) => cellDomain(c) },
  { key: "sender_name", label: "Sender", cell: (c) => text(c.sender_name, "ellipsis") },
  { key: "emails", label: "Emails", num: true, cell: (c) => text(c.emails) },
  { key: "first_seen", label: "First seen", cell: (c) => text(c.first_seen) },
  { key: "last_seen", label: "Last seen", cell: (c) => text(c.last_seen) },
  { key: "account_signal_emails", label: "Account signals", num: true, cell: (c) => cellAccount(c) },
  { key: "dormant", label: "Dormant", cell: (c) => (c.dormant === "yes" ? el("span", { class: "badge warn", text: "dormant" }) : "") },
  { key: "gmail_category", label: "Category", cell: (c) => text(c.gmail_category) },
  { key: "deadline", label: "Deadline", cell: (c) => text(c.deadline) },
  { key: "after_request", label: "Mail since request", num: true, cell: (c) => text(c.after_request) },
];

// A tick box for one company. Ticking must not open the details panel, so its click stops here.
function cellSelect(c) {
  const box = el("input", { type: "checkbox", "aria-label": `Select ${c.domain}` });
  box.checked = state.selected.has(c.key);
  box.addEventListener("click", (e) => e.stopPropagation());
  box.addEventListener("change", () => {
    if (box.checked) state.selected.add(c.key);
    else state.selected.delete(c.key);
    render();
  });
  return box;
}

// Tick or untick every company in the current view. Partly ticked shows as indeterminate.
function headerSelect(rows) {
  const box = el("input", { type: "checkbox", "aria-label": "Select all shown companies" });
  const picked = rows.filter((c) => state.selected.has(c.key)).length;
  box.checked = rows.length > 0 && picked === rows.length;
  box.indeterminate = picked > 0 && picked < rows.length;
  box.addEventListener("change", () => {
    for (const c of rows) {
      if (box.checked) state.selected.add(c.key);
      else state.selected.delete(c.key);
    }
    render();
  });
  return box;
}

function text(value, className) {
  return el("span", { class: className || "", text: value == null ? "" : String(value) });
}

// The domain is a real button, so it shows that the row opens something and can be
// reached with Tab. Its click bubbles up to the row, which opens the details panel.
function cellDomain(c) {
  const link = el("button", { type: "button", class: "row-link", text: c.domain,
    "aria-label": `Open details for ${c.domain}` });
  const children = [link];
  if (c.via_esp === "yes") children.push(document.createTextNode(" "), el("span", { class: "badge", text: "via email service" }));
  return el("span", {}, children);
}

function cellAccount(c) {
  if (c.likely_account !== "yes") return "";
  return el("span", { class: "badge warn", text: `yes · ${c.account_signal_emails}` });
}

function sortValue(c, key) {
  const v = c[key];
  return v == null ? "" : v;
}

function visibleCompanies() {
  const q = $("search").value.trim().toLowerCase();
  const status = $("f-status").value;
  const category = $("f-category").value;
  const filtered = state.companies.filter((c) => {
    if (q) {
      const hay = [c.domain, c.sender_name, c.sender_addresses, c.sent_to_address, c.notes]
        .join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if ($("f-likely").checked && c.likely_account !== "yes") return false;
    if ($("f-dormant").checked && c.dormant !== "yes") return false;
    if ($("f-esp").checked && c.via_esp !== "yes") return false;
    if (category && c.gmail_category !== category) return false;
    if (status === "none" && c.status) return false;
    if (status && status !== "none" && c.status !== status) return false;
    return true;
  });

  const { key, dir } = state.sort;
  const col = COLUMNS.find((x) => x.key === key);
  filtered.sort((a, b) => {
    const va = sortValue(a, key);
    const vb = sortValue(b, key);
    // Empty values always sort last, whichever direction is chosen.
    if (va === "" && vb !== "") return 1;
    if (vb === "" && va !== "") return -1;
    if (col && col.num) return (Number(va) - Number(vb)) * dir;
    return String(va).localeCompare(String(vb)) * dir;
  });
  return filtered;
}

function renderHeader() {
  const row = $("head");
  const shown = visibleCompanies();
  row.replaceChildren(...COLUMNS.map((col) => {
    if (col.select) {
      const th = el("th", { class: "check", scope: "col" });
      th.append(headerSelect(shown));
      return th;
    }
    const active = state.sort.key === col.key;
    const th = el("th", { class: col.num ? "num" : "", scope: "col",
      "aria-sort": active ? (state.sort.dir > 0 ? "ascending" : "descending") : "none" });
    const button = el("button", { type: "button", text: col.label + (active ? (state.sort.dir > 0 ? " ▲" : " ▼") : "") });
    button.addEventListener("click", () => {
      if (state.sort.key === col.key) state.sort.dir *= -1;
      else state.sort = { key: col.key, dir: col.num ? -1 : 1 };
      render();
    });
    th.append(button);
    return th;
  }));
}

function renderRows(rows) {
  const body = $("rows");
  body.replaceChildren(...rows.map((c) => {
    // The domain button is the keyboard way in, so the row itself is not a tab stop.
    const tr = el("tr", { "data-key": c.key });
    if (c.key === state.selectedKey) tr.classList.add("selected");
    if (c.status === "Delete") tr.classList.add("row-delete");
    for (const col of COLUMNS) {
      const cls = col.select ? "check" : col.key === "status" ? "decision" : col.num ? "num" : "";
      tr.append(el("td", { class: cls }, [col.cell(c)]));
    }
    // Only company fields open the panel. The tick box and the decision dropdown do not.
    tr.addEventListener("click", (e) => {
      if (e.target.closest("td.check, td.decision")) return;
      openDetail(c.key);
    });
    return tr;
  }));
}

function render() {
  renderHeader();
  const rows = visibleCompanies();
  renderRows(rows);
  $("count").textContent = `${rows.length.toLocaleString()} of ${state.companies.length.toLocaleString()} companies shown`;
  renderBulk();
}

// The bulk bar shows only while something is ticked.
function renderBulk() {
  const n = state.selected.size;
  $("bulk").hidden = n === 0;
  $("bulk-count").textContent = `${n.toLocaleString()} selected`;
}

// Set one decision for every ticked company in one request. Then re-read the companies so
// the follow-up columns and drafts agree with the new decision.
async function applyBulk() {
  const keys = [...state.selected];
  if (keys.length === 0) return;
  const status = $("bulk-status").value;
  $("bulk-note").textContent = "Saving…";
  try {
    await api("/api/triage", {
      method: "PUT",
      body: JSON.stringify({ keys, status }),
      headers: { "Content-Type": "application/json" },
    });
    state.selected.clear();
    showError("");
    $("bulk-note").textContent = `${keys.length} set to ${status || "Not decided"}`;
    await loadCompanies();
  } catch (err) {
    $("bulk-note").textContent = "";
    showError(err.message);
  }
}

// ---- detail and triage ----------------------------------------------------

function companyByKey(key) {
  return state.companies.find((c) => c.key === key);
}

function openDetail(key) {
  const c = companyByKey(key);
  if (!c) return;
  state.selectedKey = key;
  $("detail").hidden = false;
  document.body.classList.add("detail-open");
  $("detail-title").textContent = c.domain;

  const facts = [
    ["Sender name", c.sender_name],
    ["Sender addresses", c.sender_addresses],
    ["Sent to (your addresses)", c.sent_to_address],
    ["Emails", c.emails],
    ["First seen", c.first_seen],
    ["Last seen", c.last_seen],
    ["Account signals", c.account_signal_emails ? `${c.account_signal_emails} emails` : ""],
    ["Dormant", c.dormant === "yes" ? "yes" : "no"],
    ["Gmail category", c.gmail_category],
    ["Via email service", c.via_esp === "yes" ? "yes (real sender not found)" : "no"],
  ];
  // Checks against the request date. Empty until a request date is saved below.
  if (c.request_sent) {
    facts.push(["Request check", c.sent_check]);
    facts.push(["Since the request", c.follow_up]);
  }
  if (c.example_subjects) facts.push(["Example subjects", c.example_subjects]);
  $("detail-facts").replaceChildren(...facts.flatMap(([label, value]) => [
    el("dt", { text: label }),
    el("dd", { text: value == null || value === "" ? "–" : String(value) }),
  ]));

  const form = $("triage-form");
  form.elements.status.value = c.status || "";
  form.elements.request_sent.value = c.request_sent || "";
  form.elements.notes.value = c.notes || "";
  $("deadline").textContent = c.deadline || "not set";
  $("save-status").textContent = "";
  $("letter-type").value = letterTypeFor(c.status);
  fillLetter();
  renderRows(visibleCompanies());
  // The table gets narrower when the panel opens; keep the chosen row in view.
  const row = $("rows").querySelector(`tr[data-key="${CSS.escape(key)}"]`);
  if (row) row.scrollIntoView({ block: "nearest" });
  form.elements.status.focus();
}

function closeDetail() {
  $("detail").hidden = true;
  document.body.classList.remove("detail-open");
  state.selectedKey = null;
  renderRows(visibleCompanies());
}

async function saveTriage(event) {
  event.preventDefault();
  const key = state.selectedKey;
  if (!key) return;
  const form = event.currentTarget;
  const body = {
    status: form.elements.status.value,
    request_sent: form.elements.request_sent.value,
    notes: form.elements.notes.value,
  };
  $("save-status").textContent = "Saving…";
  try {
    const resp = await api(`/api/triage/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
    });
    const record = await resp.json();
    const c = companyByKey(key);
    Object.assign(c, { status: record.status, notes: record.notes,
      request_sent: record.request_sent, deadline: record.deadline });
    $("deadline").textContent = record.deadline || "not set";
    // Close the panel as soon as the save succeeds, so the table is back in view.
    render();
    closeDetail();
    // The request checks depend on the date just saved, so read them again.
    loadCompanies().catch(() => { /* the table keeps what it had */ });
  } catch (err) {
    $("save-status").textContent = "";
    showError(err.message);
  }
}

// ---- request letter ----------------------------------------------------------

// Today's date on this computer, as YYYY-MM-DD.
function localToday() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function fillLetterTypes() {
  $("letter-type").replaceChildren(...Object.entries(LETTER_TYPES).map(([value, label]) =>
    el("option", { value, text: label })));
}

// Rebuild the subject and letter for the open company. This replaces any edits.
function fillLetter() {
  const c = companyByKey(state.selectedKey);
  if (!c) return;
  const type = $("letter-type").value;
  $("letter-subject").value = letterSubject(type);
  // The letter names the address you typed in step 1, not one from the mail.
  let body = letterBody(type, { ...c, sent_to_address: savedYourEmail() }, localToday());
  // Same signature as the drafts in step 6: the name typed in step 1, if any.
  const name = savedValue(DRAFT_NAME_KEY).trim();
  if (name) body = body.split(NAME_PLACEHOLDER).join(name);
  $("letter-body").value = body;
  $("copy-status").textContent = "";
}

// Copy the field's current text, edits included. The clipboard API works on
// 127.0.0.1 after a click. If it is missing or refused, select the text so the
// user can press Ctrl+C or Cmd+C. The result shows in statusId, next to the button pressed.
async function copyField(id, label, statusId = "copy-status") {
  const field = $(id);
  try {
    await navigator.clipboard.writeText(field.value);
    $(statusId).textContent = `${label} copied`;
  } catch (_) {
    field.focus();
    field.select();
    $(statusId).textContent = "Press Ctrl+C or Cmd+C to copy the selected text";
  }
}

// ---- find privacy emails -----------------------------------------------------
// The prompt the user copies into an AI that can search the web. It names the columns of
// the downloaded file (see backend/forgetme/export.py, AI_FIELDS). Keep the two in step.
const PRIVACY_PROMPT = `You are helping me find the privacy contact email address for each company in the attached CSV file.

The file has these columns: domain, sender_name, status, emails, privacy_email, source_url, confidence. Every row is a company I want to ask to delete my personal data. The last three columns are blank.

For each row:
1. Search the web for the company's own privacy policy, data protection, or GDPR page. Start from the domain in the row. Prefer the company's own website over other sites.
2. Find the email address the company gives for privacy or data protection requests. It is usually on the company's own domain, with a name such as privacy, datenschutz, dpo or data-protection.
3. Put that address in privacy_email. Use only an address you found on a page you checked. If you cannot find one, leave privacy_email empty. Never guess, and never build an address from a pattern.
4. Put the address of the page you took it from in source_url.
5. Set confidence to high (the company's privacy page states this address for privacy requests), medium (found, but it is not clear it is for privacy requests), or low (weak evidence). Leave it empty if no address was found.

Do not change the other columns. Keep the same column order and the same separator.

When you are done, create a CSV file with the completed rows and offer it as a downloadable file. Then reply with a short list of the domains where you could not find an address.`;

// ---- export ----------------------------------------------------------------

// path is "/api/export" or "/api/export-ai"; filename is what the browser saves it as;
// delimiterId is the id of the separator dropdown to read.
async function downloadCsv(path, filename, delimiterId) {
  showError("");
  const delimiter = $(delimiterId).value;
  try {
    const resp = await api(`${path}?delimiter=${delimiter}`);
    const url = URL.createObjectURL(await resp.blob());
    const link = el("a", { href: url, download: filename });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    showError(err.message);
  }
}

// ---- draft emails ----------------------------------------------------------
// One draft per company decided Delete. The server builds the letter and the Gmail link;
// this page only shows them. The name is remembered in this browser, if it allows storage.

// Your name and email address are typed by you and never read from the mail export.
const DRAFT_NAME_KEY = "forgetme.draftName";
const YOUR_EMAIL_KEY = "forgetme.yourEmail";

function savedValue(key) {
  try { return localStorage.getItem(key) || ""; } catch (_) { return ""; }
}

// Save the signature name typed in step 1. An open letter is rebuilt so it carries the
// name; edits made to the letter text by hand are replaced.
function setSignatureName(value) {
  const name = value.trim();
  rememberValue(DRAFT_NAME_KEY, name);
  $("draft-name").value = name;
  fillLetter();
}

function rememberValue(key, value) {
  try { localStorage.setItem(key, value); } catch (_) { /* not remembered; nothing breaks */ }
}

function savedYourEmail() {
  return savedValue(YOUR_EMAIL_KEY);
}

// ---- steps -----------------------------------------------------------------
// One page per step, with the list of steps on the left. Steps 1 to 3 are always open.
// Steps 4 to 7 work on the companies found, so they open once a file has been read. The
// step shown is remembered in this browser, so a returning user lands where they left off.

const STEPS = [
  "About you",
  "Get your Gmail export",
  "Choose your file",
  "Review companies",
  "Find privacy addresses",
  "Send requests",
  "Track replies",
];
const STEP_KEY = "forgetme.step";

function hasResults() {
  return state.companies.length > 0 || Boolean(state.summary && state.summary.messages > 0);
}

function stepOpen(n) {
  return n >= 1 && n <= STEPS.length && (n <= 3 || hasResults());
}

// Whether a step is finished, and a short note on where it is up to, for the step list.
function stepProgress(n) {
  const drafts = state.drafts;
  const sent = drafts.filter((d) => d.request_sent).length;
  switch (n) {
    case 1: {
      const done = savedValue(DRAFT_NAME_KEY).trim() !== "";
      return { done, note: done ? "Done" : "Your name and email" };
    }
    case 2: return { done: hasResults(), note: hasResults() ? "Done" : "How to download it" };
    case 3: return hasResults()
      ? { done: true, note: `${Number(state.summary.companies).toLocaleString()} companies found` }
      : { done: false, note: "No file read yet" };
    case 4: {
      const decided = state.companies.filter((c) => c.status).length;
      const deletes = state.companies.filter((c) => c.status === "Delete").length;
      return { done: decided > 0, note: decided ? `${deletes} to delete · ${decided} decided` : "Nothing decided yet" };
    }
    case 5: {
      const withAddress = drafts.filter((d) => d.to).length;
      return { done: drafts.length > 0 && withAddress === drafts.length,
        note: drafts.length ? `${withAddress} of ${drafts.length} have an address` : "No companies to delete yet" };
    }
    case 6: return { done: drafts.length > 0 && sent === drafts.length,
      note: drafts.length ? `${sent} of ${drafts.length} sent` : "No companies to delete yet" };
    default: {
      const requests = state.companies.filter((c) => c.request_sent).length;
      return { done: false, note: requests ? `${requests} sent, waiting for replies` : "No requests sent yet" };
    }
  }
}

function renderNav() {
  $("step-list").replaceChildren(...STEPS.map((label, i) => {
    const n = i + 1;
    const open = stepOpen(n);
    const current = n === state.step;
    const { done, note } = stepProgress(n);
    const button = el("button", { type: "button", class: "step-link" });
    if (current) button.setAttribute("aria-current", "step");
    if (done && !current) button.classList.add("done");
    button.disabled = !open;
    // The tick is drawn by CSS on .done; the number stays for screen readers either way.
    button.append(
      el("span", { class: "step-num", text: String(n) }),
      el("span", { class: "step-text" }, [
        el("span", { class: "step-label", text: label }),
        el("span", { class: "step-note", text: open ? note : "Opens after step 3" }),
      ]),
    );
    button.addEventListener("click", () => showStep(n));
    return el("li", {}, [button]);
  }));
  $("step-count").textContent = `Step ${state.step} of ${STEPS.length}`;
  $("step-back").hidden = state.step === 1;
  $("step-next").hidden = state.step === STEPS.length;
  $("step-next").textContent = state.step === 2 ? "I have my file" : "Continue";
  $("step-next").disabled = !stepOpen(state.step + 1);
}

// remember is false only for the first paint, so it does not overwrite the step from the
// last visit before startStep has read it.
function showStep(n, { focus = true, remember = true } = {}) {
  if (!stepOpen(n)) return;
  // The details panel belongs to the company table in step 4. Left open on another step,
  // its form would keep an old request date, and saving it would undo Mark as sent.
  if (n !== 4 && !$("detail").hidden) closeDetail();
  state.step = n;
  for (let i = 1; i <= STEPS.length; i += 1) $(`step-${i}`).hidden = i !== n;
  if (remember) rememberValue(STEP_KEY, String(n));
  // A message about the last step is cleared when the user moves on. On start-up it stays,
  // so the warning about a link without its token is not wiped.
  if (focus) showError("");
  renderNav();
  if (n === 5 || n === 6) loadDrafts();
  if (n === 7) renderTrack();
  if (focus) {
    window.scrollTo(0, 0);
    $(`step-${n}-title`).focus();
  }
}

// Where to start: the step from the last visit if it is still open, else the review once
// a file has been read, else the beginning.
function startStep() {
  const saved = Number(savedValue(STEP_KEY));
  if (stepOpen(saved)) return saved;
  return hasResults() ? 4 : 1;
}

// ---- draft emails ----------------------------------------------------------

async function loadDrafts() {
  const name = $("draft-name").value.trim();
  try {
    const email = $("draft-email").value.trim();
    const query = new URLSearchParams({ name, email });
    const view = await (await api(`/api/drafts?${query}`)).json();
    state.drafts = view.drafts;
    renderDrafts(view.drafts);
    renderNav();
  } catch (err) {
    showError(err.message);
  }
}

// Step 5 shows the address for each draft; step 6 shows the email and whether it was sent.
function renderDrafts(drafts) {
  const none = drafts.length === 0;
  $("address-empty").hidden = !none;
  $("draft-empty").hidden = !none;
  $("address-table-wrap").hidden = none;
  $("draft-table-wrap").hidden = none;
  const withAddress = drafts.filter((d) => d.to).length;
  $("address-progress").textContent = none ? "" : `${withAddress} of ${drafts.length} have an address`;
  const sent = drafts.filter((d) => d.request_sent).length;
  const ready = drafts.filter((d) => !d.request_sent && d.gmail_url).length;
  $("draft-progress").textContent = none ? "" : `${sent} of ${drafts.length} sent · ${ready} ready to open in Gmail`;
  // Rebuilding the address rows would drop what is being typed, so skip that while one has focus.
  if (!$("address-rows").contains(document.activeElement)) {
    $("address-rows").replaceChildren(...drafts.map(addressRow));
  }
  $("draft-rows").replaceChildren(...drafts.map(draftRow));
}

function warningList(d) {
  return d.warnings.length ? [el("ul", { class: "warn" }, d.warnings.map((w) => el("li", { text: w })))] : [];
}

function companyCell(d) {
  return el("td", {}, [el("strong", { text: d.company || d.domain }), el("br"), text(d.domain)]);
}

function addressRow(d) {
  const address = el("input", { type: "email", value: d.to || "", placeholder: "privacy@company.example",
    "aria-label": `Privacy address for ${d.domain}` });
  address.addEventListener("change", () => saveSendTo(d.key, address.value));
  return el("tr", {}, [companyCell(d), el("td", {}, [address, ...warningList(d)])]);
}

// ---- track replies ----------------------------------------------------------
// Every company with a request date, whatever the request. The checks come from the server.

function renderTrack() {
  const sent = state.companies.filter((c) => c.request_sent)
    .sort((a, b) => String(a.deadline || "").localeCompare(String(b.deadline || "")));
  $("track-empty").hidden = sent.length > 0;
  $("track-table-wrap").hidden = sent.length === 0;
  $("track-rows").replaceChildren(...sent.map((c) => el("tr", {}, [
    el("td", {}, [el("strong", { text: c.sender_name || c.domain }), el("br"), text(c.domain)]),
    el("td", {}, [text(c.status || "Not decided")]),
    el("td", {}, [text(c.request_sent)]),
    el("td", {}, [text(c.deadline || "–")]),
    el("td", {}, [text(c.sent_check || "–")]),
    el("td", {}, [text(c.follow_up || "–")]),
  ])));
}

// The app cannot see Gmail, so it never knows whether Send was pressed there. After a
// letter is opened or copied, the row offers Mark as sent; the user confirms it. Rows
// opened in this visit are remembered here only, never saved.
const openedDrafts = new Set();

async function setRequestSent(key, day) {
  showError("");
  try {
    await api(`/api/triage/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ request_sent: day }),
      headers: { "Content-Type": "application/json" },
    });
  } catch (err) {
    showError(err.message);
  }
  loadDrafts();
  loadCompanies().catch(() => { /* the details panel keeps its old date */ });
}

function sentCell(d) {
  const undo = el("button", { type: "button", class: "secondary", text: "Mark as not sent",
    "aria-label": `Mark the request to ${d.domain} as not sent` });
  undo.addEventListener("click", () => {
    // Mark as sent can only save today, so a cleared earlier date cannot be put back here.
    const lost = d.deadline ? ` and its reply deadline ${d.deadline}` : "";
    if (window.confirm(`Clear the request date ${d.request_sent}${lost} for ${d.domain}?`)) {
      setRequestSent(d.key, "");
    }
  });
  const children = [el("strong", { text: `Sent ${d.request_sent}` })];
  if (d.deadline) children.push(el("br"), text(`Reply due by ${d.deadline}`));
  // What a Gmail export shows in Sent mail; upload a newer one to confirm the request.
  if (d.sent_check) children.push(el("br"), text(d.sent_check, "muted"));
  children.push(el("br"), undo);
  return children;
}

function unsentCell(d) {
  let action;
  if (d.gmail_url) {
    action = el("a", { class: "button", href: d.gmail_url, target: "_blank",
      rel: "noopener noreferrer", text: "Open in Gmail" });
  } else {
    action = el("button", { type: "button", class: "secondary", text: "Copy letter" });
    action.addEventListener("click", () => copyLetter(d.body));
  }
  const children = [action];
  const mark = el("button", { type: "button", text: "Mark as sent",
    "aria-label": `Mark the request to ${d.domain} as sent today` });
  mark.addEventListener("click", () => setRequestSent(d.key, localToday()));
  const question = el("span", { class: "sent-question" },
    [text("Sent it in Gmail? "), mark]);
  question.hidden = !openedDrafts.has(d.key);
  const opened = () => {
    openedDrafts.add(d.key);
    question.hidden = false;
  };
  action.addEventListener("click", opened);
  action.addEventListener("auxclick", (e) => { if (e.button === 1) opened(); });   // middle click: new tab
  children.push(el("br"), question);
  return children;
}

// Step 6: the address is shown here, and changed in step 5.
function draftRow(d) {
  const to = d.to ? text(d.to) : text("No address yet. Add it in step 5.", "muted");
  return el("tr", { class: d.request_sent ? "sent" : "" }, [
    companyCell(d),
    el("td", {}, [to, ...warningList(d)]),
    el("td", {}, d.request_sent ? sentCell(d) : unsentCell(d)),
  ]);
}

async function saveSendTo(key, value) {
  try {
    await api(`/api/triage/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ send_to: value.trim() }),
      headers: { "Content-Type": "application/json" },
    });
  } catch (err) {
    showError(err.message);
  }
  loadDrafts();   // also puts back the saved address if the new one was refused
  loadCompanies().catch(() => { /* the request check keeps its old text */ });
}

async function copyLetter(body) {
  try {
    await navigator.clipboard.writeText(body);
    showError("");
  } catch (_) {
    showError("Could not copy the letter. Try again, or copy it from the company's details in step 4.");
  }
}

// ---- import the AI's file ----------------------------------------------------
// The AI's answer is untrusted. The server reads it and returns a preview
// (backend/forgetme/imports.py); nothing is saved until the user ticks rows and presses
// Save. Every value from the file is shown as text, never as HTML or a link.

const MAX_IMPORT_BYTES = 1024 * 1024;   // the same limit as imports.py

async function importAiFile(file) {
  showError("");
  $("import-status").textContent = "";
  hideImportPreview();
  if (file.size > MAX_IMPORT_BYTES) {
    showError("The file is larger than 1024 KB. Import the file the AI made from the downloaded list.");
    return;
  }
  try {
    const resp = await api("/api/import-ai", {
      method: "POST", body: file, headers: { "Content-Type": "text/csv" },
    });
    showImportPreview(await resp.json());
  } catch (err) {
    showError(err.message);
  }
}

function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

function showImportPreview(preview) {
  $("import-rows").replaceChildren(...preview.rows.map(importRow));
  $("import-table-wrap").hidden = preview.rows.length === 0;

  const parts = [plural(preview.rows.length, "address to review", "addresses to review")];
  if (preview.unchanged) parts.push(`${preview.unchanged} already saved`);
  if (preview.no_address.length) parts.push(`${preview.no_address.length} with no address found`);
  if (preview.skipped.length) parts.push(`${preview.skipped.length} skipped`);
  $("import-summary").textContent = parts.join(" · ");

  const notes = preview.skipped.map((s) =>
    el("li", { text: `Line ${s.line}${s.domain ? ` (${s.domain})` : ""}: ${s.reason}` }));
  if (preview.no_address.length) {
    notes.push(el("li", { text: `No address found by the AI: ${preview.no_address.join(", ")}` }));
  }
  $("import-skipped").replaceChildren(...notes);
  $("import-skipped-box").hidden = notes.length === 0;

  $("import-preview").hidden = false;
  updateImportSave();
}

function importRow(r) {
  const box = el("input", { type: "checkbox", "aria-label": `Use ${r.address} for ${r.domain}` });
  box.checked = r.action === "add";   // a different saved address is replaced only if ticked
  box.dataset.key = r.key;
  box.dataset.address = r.address;
  box.dataset.current = r.current;   // the server refuses the save if this changed
  box.addEventListener("change", updateImportSave);

  const fileCell = [text(r.address)];
  if (r.action === "replace") fileCell.push(document.createTextNode(" "), el("span", { class: "badge warn", text: "differs" }));

  return el("tr", {}, [
    el("td", {}, [box]),
    el("td", {}, [el("strong", { text: r.company || r.domain }), el("br"), text(r.domain)]),
    el("td", {}, [r.current ? text(r.current) : text("none", "muted")]),
    el("td", {}, fileCell),
  ]);
}

function tickedImports() {
  return [...$("import-rows").querySelectorAll("input[type=checkbox]")].filter((b) => b.checked);
}

function updateImportSave() {
  const n = tickedImports().length;
  $("import-save").disabled = n === 0;
  $("import-save").textContent = n ? `Save ${plural(n, "ticked address", "ticked addresses")}` : "Save ticked addresses";
}

function hideImportPreview() {
  $("import-preview").hidden = true;
  $("import-rows").replaceChildren();
}

async function saveImport() {
  showError("");
  const addresses = {};
  const expected = {};
  for (const box of tickedImports()) {
    addresses[box.dataset.key] = box.dataset.address;
    expected[box.dataset.key] = box.dataset.current;
  }
  try {
    const resp = await api("/api/send-to", {
      method: "PUT",
      body: JSON.stringify({ addresses, expected }),
      headers: { "Content-Type": "application/json" },
    });
    const { updated } = await resp.json();
    hideImportPreview();
    $("import-status").textContent = `Saved ${plural(updated, "address", "addresses")}. Check each one before you send.`;
  } catch (err) {
    showError(err.message);
  }
  loadDrafts();
  loadCompanies().catch(() => { /* the request check keeps its old text */ });
}

// ---- wiring ------------------------------------------------------------------

function wireControls() {
  for (const id of ["search", "f-likely", "f-dormant", "f-esp", "f-category", "f-status"]) {
    $(id).addEventListener(id === "search" ? "input" : "change", render);
  }
  $("export-csv").addEventListener("click", () => downloadCsv("/api/export", "companies.csv", "export-delimiter"));
  $("privacy-prompt").value = PRIVACY_PROMPT;
  $("copy-prompt").addEventListener("click", () => copyField("privacy-prompt", "Prompt", "prompt-status"));
  $("find-privacy-emails").addEventListener("click", () =>
    downloadCsv("/api/export-ai", "privacy-email-search.csv", "privacy-delimiter"));
  $("import-ai").addEventListener("click", () => $("import-ai-file").click());
  $("import-ai-file").addEventListener("change", () => {
    const file = $("import-ai-file").files[0];
    $("import-ai-file").value = "";   // so the same file can be chosen again
    if (file) importAiFile(file);
  });
  $("import-save").addEventListener("click", saveImport);
  $("import-cancel").addEventListener("click", () => {
    hideImportPreview();
    $("import-status").textContent = "Import cancelled. Nothing was saved.";
  });
  $("step-back").addEventListener("click", () => showStep(state.step - 1));
  $("step-next").addEventListener("click", () => showStep(state.step + 1));
  $("draft-name").value = savedValue(DRAFT_NAME_KEY);
  $("draft-name").addEventListener("change", () => {
    setSignatureName($("draft-name").value);
    renderNav();
    if (hasResults()) loadDrafts();
  });
  $("draft-email").value = savedYourEmail();
  $("draft-email").addEventListener("change", () => {
    rememberValue(YOUR_EMAIL_KEY, $("draft-email").value.trim());
    fillLetter();
    if (hasResults()) loadDrafts();
  });
  $("bulk-apply").addEventListener("click", applyBulk);
  $("bulk-clear").addEventListener("click", () => {
    state.selected.clear();
    $("bulk-note").textContent = "";
    render();
  });
  $("detail-close").addEventListener("click", closeDetail);
  $("triage-form").addEventListener("submit", saveTriage);
  fillLetterTypes();
  $("letter-type").addEventListener("change", fillLetter);
  $("triage-form").elements.status.addEventListener("change", (e) => {
    $("letter-type").value = letterTypeFor(e.target.value);
    fillLetter();
  });
  $("copy-subject").addEventListener("click", () => copyField("letter-subject", "Subject"));
  $("copy-letter").addEventListener("click", () => copyField("letter-body", "Letter"));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("detail").hidden) closeDetail();
  });
}

// The desktop app has no terminal: the page offers Quit, and tells the app every
// heartbeat_seconds that it is still open, so the app can stop by itself once the tab is closed.
async function initDesktop() {
  let info;
  try {
    info = await (await api("/api/app")).json();
  } catch (_) {
    return;   // the token is missing, or the app is not running; other messages cover that
  }
  if (info.version) $("app-version").textContent = `Version ${info.version}`;
  if (!info.desktop) return;
  $("quit").hidden = false;
  $("quit").addEventListener("click", quitApp);
  setInterval(() => { api("/api/progress").catch(() => {}); }, info.heartbeat_seconds * 1000);
}

async function quitApp() {
  showError("");
  try {
    await api("/api/quit", { method: "POST" });
  } catch (err) {
    showError(err.message);
    return;
  }
  document.body.replaceChildren(el("main", { class: "stopped" }, [
    el("h1", { text: "Forget Me has stopped" }),
    el("p", { text: "Your decisions are saved. You can close this tab. To go on later, open Forget Me again." }),
  ]));
}

if (!TOKEN_PATTERN.test(TOKEN)) {
  // A token copied with extra characters cannot be sent in an HTTP header, so say so here.
  showError("This link is missing its access token. If you opened the Forget Me app, close this " +
            "tab and open the app again. If you started it in a terminal, copy the full link " +
            "from the terminal, which ends in a long string of letters and numbers, and open it again.");
}
wireUpload();
wireControls();
initGuide();
initDesktop();
showStep(1, { focus: false, remember: false });
// Results from an earlier upload in this run open steps 4 to 7; then go back to where the
// user left off.
loadCompanies()
  .catch(() => { /* no results yet, or the token is missing */ })
  .then(() => showStep(startStep(), { focus: false }));
