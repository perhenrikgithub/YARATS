"use strict";
/* YARATS scanning website.
     h, api          tiny DOM and fetch helpers
     renderSheet     one sheet: header, confirm card, flagged rows, overlay, all rows, score
     ScanScreen      the Scan page: photo -> result -> confirm / retake -> next
   Statuses, labels and badge styles come from the server (web/status.py). */

const $ = (sel, el = document) => el.querySelector(sel);

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false)
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return el;
}

async function api(url, opts = {}) {
  let res, data;
  try { res = await fetch(url, { credentials: "same-origin", ...opts }); }
  catch { return { ok: false, error: "offline", hint: "Can't reach the server. Is it still running, and is the phone on the same network?" }; }
  try { data = await res.json(); }
  catch { data = { ok: false, error: `server error ${res.status}`, hint: "The server had a problem with this photo. Try again." }; }
  if (res.status === 401) data.hint = "Open the link from the terminal again (it ends in ?t=…).";
  if (!res.ok && data.ok === undefined) data = { ok: false, error: data.detail || `error ${res.status}`, hint: String(data.detail || "") };
  return data;
}

const post = (url) => api(url, { method: "POST" });
const postJSON = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const isScanned = (s) => s.status !== "not_scanned";
const isOpen = (s, r) => isScanned(s) && r.final === null;      // a row waiting for the TA

/* ---------- one sheet ---------- */
function sheetHeader(s) {
  const open = s.status === "needs_ta" && s.pending.length ? ` · ${s.pending.length} open` : "";
  return h("div", { class: "card" },
    h("h2", {}, s.student.name),
    h("p", { class: "meta" }, `Team ${s.student.team} · ${s.student.student_no} · ${s.sheet_id_display}`),
    h("p", { class: "meta" }, h("span", { class: `badge ${s.status_badge}` }, s.status_label + open)));
}

// Every scan is confirmed by a TA; confirming deletes the sheet's photos.
function confirmCard(s, act) {
  const open = s.pending.length;
  return h("div", { class: "card alert" },
    h("b", {}, "Not confirmed yet"),
    h("p", { class: "meta" }, "Check the answers, then confirm. The photos of this sheet are deleted when you confirm."),
    h("div", { class: "actions" },
      h("button", { class: "btn primary", disabled: open ? true : null, onclick: () => act.confirm() },
        open ? "Answer the flagged rows first" : "Confirm")));
}

function choiceButtons(r, act) {
  return h("div", { class: "choices" },
    [...r.options].map((L) => h("button", { class: r.final === L ? "on" : null, onclick: () => act.answer(r.position, L) }, L)),
    h("button", { class: "blank" + (r.final === "blank" ? " on" : ""), onclick: () => act.answer(r.position, "blank") }, "Blank"));
}

function rowView(s, r, act, showCrops) {
  const open = isOpen(s, r);
  const state = open ? h("span", { class: "badge warn" }, r.reason_text || "Choose the intended answer")
    : r.final !== null ? h("span", {},
        h("span", { class: "mark" }, r.final === "blank" ? "Blank" : r.final),
        r.source !== "scan" ? h("span", { class: "tag" }, ` · set by ${r.source === "ta" ? "TA" : "hand"}`) : null)
    : h("span", { class: "tag" }, "—");
  return h("div", { class: "qrow" + (open ? " pending" : "") },
    h("div", { class: "qhead" }, h("b", {}, `Question ${r.position}`), state),
    (open || showCrops) && r.crop ? h("img", { class: "crop", src: r.crop, alt: `Row ${r.position} as photographed` }) : null,
    choiceButtons(r, act));
}

function flaggedCard(rows) {
  return h("div", { class: "card" },
    h("b", {}, rows.length === 1 ? "1 row needs you" : `${rows.length} rows need you`),
    h("p", { class: "meta" }, "Judge by intent: an X marks the new answer, and a letter may be written beside the row. "
      + "Every question should be answered, so a row that looks empty may hold a faint mark; tap Blank only if there is really nothing."),
    rows);
}

function overlayCard(s, compact) {
  return h("details", { class: "card", open: !compact ? true : null },
    h("summary", {}, "What the scanner saw"),
    h("p", { class: "meta" }, "Green = filled, orange = unsure, boxed rows went to review."),
    h("img", { class: "overlay", src: s.overlay, alt: "Scanned answer block" }));
}

function allRowsCard(s, rows, compact) {
  return h(compact ? "details" : "div", { class: "card" },
    compact ? h("summary", {}, "All answers") : h("b", {}, isScanned(s) ? "All answers" : "Answers"),
    rows);
}

// The score is for the lecturer (and Canvas), not the TA: small print at the bottom.
const scoreLine = (s) => h("p", { class: "fine" },
  `iRAT score ${s.points}/${s.max_points}` + (s.pending.length ? ` (${s.pending.length} open)` : ""));

/* opts: compact (scan screen: confirm buttons sit below instead), showCrops,
   onChange(newState) after an answer or confirm */
function renderSheet(el, s, opts = {}) {
  const compact = !!opts.compact;
  const redraw = (ns) => {
    if (ns.ok === false) { alert(ns.hint || ns.error); return; }
    renderSheet(el, ns, opts);
    if (opts.onChange) opts.onChange(ns);
  };
  const act = {
    answer: async (pos, value) => redraw(await postJSON(`/api/sheet/${s.sheet_id}/answer`, { position: pos, value })),
    confirm: async () => redraw(await post(`/api/sheet/${s.sheet_id}/confirm`)),
  };
  const view = (r) => rowView(s, r, act, opts.showCrops);
  const open = s.rows.filter((r) => isOpen(s, r));
  el.replaceChildren(...[
    sheetHeader(s),
    s.needs_confirm && !compact ? confirmCard(s, act) : null,
    open.length ? flaggedCard(open.map(view)) : null,
    s.overlay ? overlayCard(s, compact) : null,
    allRowsCard(s, s.rows.filter((r) => !isOpen(s, r)).map(view), compact),
    isScanned(s) && !compact ? scoreLine(s) : null,
  ].filter(Boolean));
}

async function initSheet(el) {
  const s = await api(`/api/sheet/${el.dataset.sid}`);
  if (s.ok === false) { el.replaceChildren(h("div", { class: "card error" }, s.hint || s.error)); return; }
  renderSheet(el, s, { showCrops: false });
}

/* ---------- scanning ---------- */
async function shrinkPhoto(file, maxSide = 2400) {
  // Drawing through an <img> applies the camera's EXIF rotation and decodes HEIC on iPhone.
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * scale);
    c.height = Math.round(img.naturalHeight * scale);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.9));
  } catch {
    return file;     // let the server try the original
  } finally {
    URL.revokeObjectURL(url);
  }
}

/* The Scan page. What is on screen:
     idle       nothing yet (or the result of a cancelled camera, see after())
     reading    a photo is being prepared and sent
     result     a scanned sheet with its actions (actions())
     duplicate  the sheet was scanned before: Replace / Open / Scan another
     error      the photo couldn't be read: Retake, or type the sheet id
   Buttons that open the camera are <label for="photo">, so the tap stays a user
   gesture on iPhone. Their confirm/discard request runs while the camera is open;
   the next upload waits for it (this.inFlight). */
class ScanScreen {
  constructor() {
    this.input = $("#photo"); this.status = $("#status"); this.out = $("#result"); this.progressEl = $("#progress");
    this.photo = null;          // the prepared photo of the current attempt
    this.inFlight = null;       // confirm/discard sent as the camera opened
    this.sending = false;       // a new photo is on its way (the camera wasn't cancelled)
    this.allScanned = false;    // every sheet has been scanned: nothing "next" to scan
    this.input.addEventListener("change", () => this.onPhoto());
  }

  busy(text) { this.status.className = "status busy"; this.status.textContent = text; }
  idle(text = "") { this.status.className = "status"; this.status.textContent = text; }
  openCamera() { this.input.click(); }

  showProgress(p) {
    if (!p || p.expected === undefined) return;
    this.allScanned = p.missing === 0;
    this.progressEl.textContent = `${p.scanned} of ${p.expected} scanned`
      + (p.needs_ta ? ` · ${p.needs_ta} flagged` : "") + (p.to_confirm ? ` · ${p.to_confirm} to confirm` : "");
  }
  async refreshProgress() { this.showProgress(await api("/api/progress")); }

  async onPhoto() {
    const file = this.input.files && this.input.files[0];
    this.input.value = "";
    if (!file) return;
    this.sending = true;
    this.out.replaceChildren();
    this.busy("Preparing the photo…");
    this.photo = await shrinkPhoto(file);
    try { await this.send(); } finally { this.sending = false; }
  }

  async send(extra = {}) {                                       // reading
    this.busy("Reading the sheet…");
    if (this.inFlight) { await this.inFlight; this.inFlight = null; }
    const fd = new FormData();
    fd.append("photo", this.photo, "sheet.jpg");
    for (const [k, v] of Object.entries(extra)) fd.append(k, v);
    const s = await api("/api/scan", { method: "POST", body: fd });
    this.idle();
    if (s.ok) {
      if (navigator.vibrate) navigator.vibrate(s.pending.length ? [40, 60, 40] : 40);
      this.showProgress(s.progress);
      this.showResult(s, s.replaced ? "Replaced with the new photo. " : "");
    } else if (s.duplicate) this.showDuplicate(s, extra);
    else this.showError(s);
  }

  /* ---- result ---- */
  showResult(st, note = "") {
    this.box = h("div"); this.actionsEl = h("div");
    this.out.replaceChildren(this.box, this.actionsEl);
    this.redrawResult(st, note);
  }
  redrawResult(st, note = "") {
    renderSheet(this.box, st, { compact: true, onChange: (ns) => { this.refreshProgress(); this.setActions(ns); } });
    this.setActions(st, note);
  }

  async request(sid, what) {                                     // what: "confirm" or "discard"
    const ns = await post(`/api/sheet/${sid}/${what}`);
    if (ns.ok === false) { this.idle(ns.hint || ns.error); return null; }
    this.showProgress(ns.progress);
    return ns;
  }

  // A button that opens the camera; with `what`, it also confirms or discards `st`.
  cameraButton(text, cls, what, st) {
    const onclick = what ? () => {
      this.inFlight = this.request(st.sheet_id, what).then((ns) => {
        if (ns && !this.sending) this.after(what, ns);           // the camera was cancelled
        return ns;
      });
    } : null;
    return h("label", { class: cls, for: "photo", onclick }, text);
  }

  // The screen follows a confirm/discard whose camera was cancelled.
  after(what, ns) {
    if (what === "confirm") { this.redrawResult(ns); return; }
    this.out.replaceChildren(h("div", { class: "card" }, h("b", {}, "Photo discarded"),
      h("p", { class: "meta" }, `${ns.student.name}'s sheet is not scanned now. Take a new photo of it.`)));
    this.idle();
  }

  setActions(st, note = "") {
    const retake = this.cameraButton("Retake photo", "btn wide", "discard", st);
    if (!st.needs_confirm) {                                     // confirmed
      this.actionsEl.replaceChildren(this.allScanned
        ? h("a", { class: "btn primary wide", href: "/sheets" }, "All sheets scanned · see sheets")
        : this.cameraButton("Scan next sheet", "btn primary wide"));
      this.idle(note || (this.allScanned ? "Confirmed. That was the last sheet." : "Confirmed. Ready for the next sheet."));
    } else if (st.pending.length) {                              // flagged rows left
      this.actionsEl.replaceChildren(h("button", { class: "btn wide", disabled: true }, "Answer the flagged rows to confirm"), retake);
      this.idle(note + (st.pending.length === 1 ? "1 row needs you." : `${st.pending.length} rows need you.`));
    } else {                                                     // ready to confirm
      const confirm = h("button", { class: this.allScanned ? "btn primary wide" : "btn wide",
        onclick: async () => { const ns = await this.request(st.sheet_id, "confirm"); if (ns) this.redrawResult(ns); } }, "Confirm");
      this.actionsEl.replaceChildren(...[
        this.allScanned ? null : this.cameraButton("Confirm and scan next", "btn primary wide", "confirm", st),
        confirm, retake].filter(Boolean));
      this.idle(note + "Check the answers, then confirm. The photo is deleted when you confirm.");
    }
  }

  /* ---- duplicate / error ---- */
  showDuplicate(s, extra) {
    this.out.replaceChildren(h("div", { class: "card alert" },
      h("b", {}, "Already scanned"), h("p", {}, s.hint),
      h("div", { class: "actions" },
        h("button", { class: "btn primary", onclick: () => this.send({ ...extra, replace: "true" }) }, "Replace"),
        h("a", { class: "btn", href: `/sheet/${s.sheet_id}` }, "Open sheet"),
        h("button", { class: "btn", onclick: () => this.openCamera() }, "Scan another"))));
  }

  showError(s) {
    const idBox = s.ask_sheet_id ? h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); this.send({ sheet_id: e.target.sid.value }); } },
      h("input", { name: "sid", placeholder: "Sheet ID, e.g. 7K3F-9QX2-M", autocapitalize: "characters", autocomplete: "off", spellcheck: "false" }),
      h("button", { class: "btn primary", type: "submit" }, "Use ID")) : null;
    this.out.replaceChildren(h("div", { class: "card error" },
      h("b", {}, "Couldn't read this photo"), h("p", {}, s.hint || s.error),
      idBox,
      h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: () => this.openCamera() }, "Retake photo"))));
  }
}

function initScan() { return new ScanScreen(); }
