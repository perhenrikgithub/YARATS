"use strict";
/* YARATS: uploading scanned PDFs and reviewing flagged sheets.
     h, api           tiny DOM and fetch helpers
     initUploadForm   drop zone and file picker on the start page
     initUploads      the Reading scans page: polls until every upload is read
     initToggles      panels that open in place, confirm dialogs
     Review           one sheet: what the scanner saw on the left, the rows on the right;
                      keyboard: A-E answer, 0 blank, up/down move, Enter accept, left/right previous/skip */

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
  catch { return { ok: false, error: "offline", hint: "Can't reach the server. Is it still running?" }; }
  try { data = await res.json(); }
  catch { data = { ok: false, error: `server error ${res.status}`, hint: "The server had a problem. Try again." }; }
  if (res.status === 401) data.hint = "You are signed out. Reload the page.";
  if (!res.ok && data.ok === undefined) data = { ok: false, error: data.detail || `error ${res.status}`, hint: String(data.detail || "") };
  return data;
}

// Every POST carries the session's CSRF token (from <meta name="csrf"> in base.html).
const csrf = () => (document.querySelector('meta[name="csrf"]') || {}).content || "";
const post = (url) => api(url, { method: "POST", headers: { "X-CSRF-Token": csrf() } });
const postJSON = (url, body) => api(url, { method: "POST",
  headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() }, body: JSON.stringify(body) });

/* ---------- uploads ---------- */
function initUploadForm(form) {
  const input = $("#files", form), chosen = $("#chosen", form), send = $("#send", form), drop = $(".drop", form);
  const show = () => {
    const n = input.files.length;
    chosen.textContent = n ? [...input.files].map((f) => f.name).join(", ") : "";
    send.disabled = !n;
  };
  input.addEventListener("change", show);
  for (const ev of ["dragenter", "dragover"]) drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); });
  for (const ev of ["dragleave", "drop"]) drop.addEventListener(ev, () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    const pdfs = [...e.dataTransfer.files].filter((f) => /\.pdf$/i.test(f.name) || f.type === "application/pdf");
    if (!pdfs.length) { chosen.textContent = "Only PDF files can be uploaded."; return; }
    const dt = new DataTransfer();
    pdfs.forEach((f) => dt.items.add(f));
    input.files = dt.files;
    show();
  });
  form.addEventListener("submit", () => { send.disabled = true; send.textContent = "Uploading…"; });
}

function initUploads(el) {
  const ids = el.dataset.ids;
  const wasReading = [...el.querySelectorAll("[data-upload]")].some((c) => c.dataset.state === "reading");
  if (!wasReading) return;                        // already read: the page shows what each upload held
  const tick = async () => {
    const list = await api("/api/uploads" + (ids ? `?ids=${ids}` : ""));
    if (!Array.isArray(list)) return setTimeout(tick, 3000);
    for (const u of list) {
      const card = el.querySelector(`[data-upload="${u.id}"]`);
      if (!card || !$(".bar span", card)) continue;
      $(".bar span", card).style.width = `${u.pages ? (100 * u.done) / u.pages : 0}%`;
      $(".count", card).textContent = `${u.done} of ${u.pages} pages read`;
      $(".state", card).textContent = u.state === "reading" ? "reading…" : u.state;
    }
    if (list.some((u) => u.state === "reading")) return setTimeout(tick, 800);
    // Every sheet of one RAT and nothing set aside: straight to its sheets. Otherwise
    // (no sheets of this course, several RATs, pages set aside, a failure) show what was found.
    const rats = [...new Set(list.flatMap((u) => u.rats))];
    const clean = list.length && list.every((u) => u.state === "done" && !u.set_aside);
    if (clean && rats.length === 1) location.href = `/rats/${rats[0]}`;
    else location.reload();
  };
  tick();
}

/* A page the browser shows again from its back-forward cache is reloaded, so it is
   never out of date (the server also sends pages with Cache-Control: no-store). */
window.addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });

/* ---------- the scores table: sort by student, team or total ----------
   th[data-sort=key] holds a button; each row has data-<key>. A click sorts by that
   column ascending, a second click descending. Empty values (no total yet) go last. */
function initSort(table) {
  const body = table.tBodies[0];
  const heads = [...table.querySelectorAll("th[data-sort]")];
  const value = (row, key) => row.dataset[key] || "";
  const compare = (key) => (a, b) => {
    const x = value(a, key), y = value(b, key);
    if (!x || !y) return (!x) - (!y);                          // empty last
    if (key === "total") return parseFloat(x) - parseFloat(y);
    return x.localeCompare(y, "nb", { numeric: true });
  };
  for (const th of heads) {
    th.querySelector("button").addEventListener("click", () => {
      const key = th.dataset.sort;
      const dir = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
      const rows = [...body.rows].sort(compare(key));
      if (dir === "descending") {                              // reverse, but keep the empty ones last
        const full = rows.filter((r) => value(r, key)), empty = rows.filter((r) => !value(r, key));
        rows.splice(0, rows.length, ...full.reverse(), ...empty);
      }
      body.append(...rows);
      for (const h of heads) h.removeAttribute("aria-sort");
      th.setAttribute("aria-sort", dir);
    });
  }
}

/* ---------- small things: show/hide panels, confirm dialogs ----------
   [data-toggle=id]     shows or hides the element with that id (aria-expanded follows)
   [data-dialog=id]     opens that <dialog>; a [data-close] button in it closes it
   details.iconpick     the icon picker (see the course form on the home page)
   form[data-confirm]   asks before submitting */
function initToggles(root) {
  for (const b of root.querySelectorAll("[data-toggle]")) {
    b.addEventListener("click", () => {
      const panel = document.getElementById(b.dataset.toggle);
      panel.hidden = !panel.hidden;
      for (const t of root.querySelectorAll(`[data-toggle="${b.dataset.toggle}"]`))
        t.setAttribute("aria-expanded", String(!panel.hidden));
      if (!panel.hidden) { const first = panel.querySelector("input:not([type=hidden])"); if (first) first.focus(); }
    });
  }
  for (const b of root.querySelectorAll("[data-dialog]")) {
    const dialog = document.getElementById(b.dataset.dialog);
    b.addEventListener("click", () => dialog.showModal());
    for (const c of dialog.querySelectorAll("[data-close]")) c.addEventListener("click", () => dialog.close());
  }
  // Icon picker: a small button that opens the choices; picking one shows it on the button and closes them.
  for (const pick of root.querySelectorAll("details.iconpick")) {
    pick.addEventListener("change", (e) => {
      $("[data-icon-shown]", pick).className = `fa-solid fa-${e.target.value}`;
      pick.open = false;
    });
    document.addEventListener("click", (e) => { if (pick.open && !pick.contains(e.target)) pick.open = false; });
  }
  for (const f of root.querySelectorAll("form[data-confirm]"))
    f.addEventListener("submit", (e) => { if (!confirm(f.dataset.confirm)) e.preventDefault(); });
}

/* ---------- review ---------- */
class Review {
  constructor(el) {
    this.el = el;
    this.sid = el.dataset.sid;
    this.rat = el.dataset.rat;
    this.inQueue = el.dataset.flagged === "1";      // a flagged sheet: accepting moves on to the next one
    this.left = Number(el.dataset.left || 0);       // flagged sheets not finished (when the page loaded)
    this.cur = null;            // position of the row the keyboard acts on
    this.view = "block";        // left side: "block" (what the scanner saw) or "page"
    document.addEventListener("keydown", (e) => this.key(e));
    this.load();
  }

  async load() {
    const s = await api(`/api/sheet/${this.sid}`);
    if (s.ok === false) { this.el.replaceChildren(h("div", { class: "card error" }, s.hint || s.error)); return; }
    this.show(s);
  }

  // Rows the TA has to look at: those the scanner flagged (also once answered), or
  // every row of a sheet entered by hand.
  flagged(s) { return s.rows.filter((r) => r.auto === "review" || r.auto === null); }
  open(s) { return s.rows.filter((r) => r.final === null); }

  show(s) {
    this.s = s;
    const flagged = this.flagged(s);
    if (this.cur === null || !s.rows.some((r) => r.position === this.cur)) {
      const first = this.open(s)[0] || flagged[0] || s.rows[0];
      this.cur = first ? first.position : null;
    }
    this.el.replaceChildren(h("div", { class: "review" }, this.picture(s), this.side(s)));
    const cur = this.el.querySelector(".rrow.cur");
    if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: "nearest" });
  }

  picture(s) {
    const src = this.view === "page" || !s.overlay ? s.image : s.overlay;
    const tab = (v, label, ok) => h("button", { class: "tab" + (this.view === v ? " on" : ""), disabled: ok ? null : true,
      onclick: () => { this.view = v; this.show(this.s); } }, label);
    return h("div", { class: "picture" },
      h("div", { class: "tabs2" }, tab("block", "What the scanner saw", !!s.overlay), tab("page", "Whole page", !!s.image)),
      src ? h("a", { href: src, target: "_blank" }, h("img", { src, alt: "Scanned sheet" }))
        : h("p", { class: "meta" }, "No image of this sheet: enter the answers from the paper."),
      this.view === "block" && s.overlay ? h("p", { class: "fine" }, "Green = filled, orange = unsure, boxed rows are flagged.") : null);
  }

  side(s) {
    const open = this.open(s);
    const others = this.left - (this.inQueue && s.status !== "done" ? 1 : 0);   // flagged sheets after this one
    const label = !this.inQueue ? "Back to the sheets"
      : s.status === "done" ? (others > 0 ? "Next sheet" : "Back to the sheets")
      : others > 0 ? "Accept and next sheet" : "Accept";
    return h("div", { class: "side" },
      h("div", { class: "head" },
        h("div", {}, h("h2", {}, s.student.name), h("p", { class: "meta" }, `Team ${s.student.team} · ${s.sheet_id_display}`)),
        h("span", { class: `badge ${s.status_badge}` }, s.status_label)),
      s.blank ? h("p", { class: "note" }, "Blank sheet: no mark found anywhere, so it scores 0. Change a row if you see a mark.") : null,
      h("div", { class: "rrows" }, s.rows.map((r) => this.row(s, r))),
      h("div", { class: "accept" },
        h("button", { class: "btn primary", id: "accept", disabled: open.length ? true : null, onclick: () => this.accept() },
          open.length ? `Answer ${open.length === 1 ? "the open row" : `${open.length} open rows`} first` : label),
        h("p", { class: "keys" }, "Keys: A to E answer · 0 blank · ↑ ↓ move · Enter accept · ← previous · → skip")));
  }

  row(s, r) {
    const flagged = r.auto === "review";
    const cls = "rrow" + (flagged ? " flagged" : "") + (r.final === null ? " open" : "") + (r.position === this.cur ? " cur" : "");
    const answer = r.final === null ? "?" : r.final === "blank" ? "Blank" : r.final;
    return h("div", { class: cls, onclick: () => { this.cur = r.position; this.show(this.s); } },
      h("div", { class: "rhead" },
        h("b", {}, r.position),
        h("span", { class: "ans" }, answer),
        flagged ? h("span", { class: "reason" }, r.reason_text || "Check this row") : null,
        r.source === "ta" || r.source === "manual" ? h("span", { class: "tag" }, "set by TA") : null,
        r.counts === false ? h("span", { class: "tag" }, "doesn't count") : null),
      flagged && r.crop ? h("img", { class: "crop", src: r.crop, alt: `Row ${r.position} as scanned` }) : null,
      h("div", { class: "choices" },
        [...r.options].map((L) => h("button", { class: r.final === L ? "on" : null,
          onclick: (e) => { e.stopPropagation(); this.answer(r.position, L); } }, L)),
        h("button", { class: "blank" + (r.final === "blank" ? " on" : ""),
          onclick: (e) => { e.stopPropagation(); this.answer(r.position, "blank"); } }, "Blank")));
  }

  async answer(position, value) {
    const ns = await postJSON(`/api/sheet/${this.sid}/answer`, { position, value });
    if (ns.ok === false) { alert(ns.hint || ns.error); return; }
    const next = this.open(ns).find((r) => r.position > position) || this.open(ns)[0];
    this.cur = next ? next.position : position;
    this.show(ns);
  }

  async accept() {
    if (this.open(this.s).length) return;
    if (this.s.needs_accept) {
      const ns = await post(`/api/sheet/${this.sid}/accept`);
      if (ns.ok === false) { alert(ns.hint || ns.error); return; }
    }
    this.go(this.inQueue ? `/rats/${this.rat}/review?after=${this.sid}` : `/rats/${this.rat}`);
  }

  go(url) { location.href = url; }

  move(step) {
    const list = this.flagged(this.s).length ? this.flagged(this.s) : this.s.rows;
    const i = list.findIndex((r) => r.position === this.cur);
    const next = list[Math.min(list.length - 1, Math.max(0, (i < 0 ? 0 : i + step)))];
    if (next) { this.cur = next.position; this.show(this.s); }
  }

  key(e) {
    if (!this.s || e.metaKey || e.ctrlKey || e.altKey) return;
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    const k = e.key;
    const row = this.s.rows.find((r) => r.position === this.cur);
    if (/^[a-eA-E]$/.test(k) && row && row.options.includes(k.toUpperCase())) this.answer(row.position, k.toUpperCase());
    else if (k === "0" && row) this.answer(row.position, "blank");
    else if (k === "ArrowDown") this.move(1);
    else if (k === "ArrowUp") this.move(-1);
    else if (k === "Enter") this.accept();
    else if (k === "ArrowLeft" && document.getElementById("prev")) this.go(document.getElementById("prev").href);
    else if (k === "ArrowRight" && document.getElementById("skip")) this.go(document.getElementById("skip").href);
    else return;
    e.preventDefault();
  }
}

function initReview(el) { return new Review(el); }

/* the hamburger button that opens the top menu on narrow screens */
(() => {
  const top = $(".top"), btn = $(".menubtn");
  if (!top || !btn) return;
  const set = open => { top.classList.toggle("open", open); btn.setAttribute("aria-expanded", open); };
  btn.addEventListener("click", () => set(!top.classList.contains("open")));
  document.addEventListener("keydown", e => { if (e.key === "Escape") set(false); });
  document.addEventListener("click", e => { if (!top.contains(e.target)) set(false); });
})();
