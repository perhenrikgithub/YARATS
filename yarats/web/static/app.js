"use strict";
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

const postJSON = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

/* ---------- one sheet: header, flagged rows, all rows ---------- */
function renderSheet(el, s, opts = {}) {
  const compact = !!opts.compact;
  const redraw = (ns) => { if (ns.ok === false) { alert(ns.hint || ns.error); return; } renderSheet(el, ns, opts); opts.onChange && opts.onChange(ns); };
  const setAnswer = async (pos, value) => redraw(await postJSON(`/api/sheet/${s.sheet_id}/answer`, { position: pos, value }));

  const scanned = s.status !== "not_scanned";
  const status = s.status === "done" ? h("span", { class: "badge ok" }, "Done")
               : s.status === "needs_ta" ? h("span", { class: "badge warn" }, `Needs TA · ${s.pending.length} open`)
               : s.status === "to_confirm" ? h("span", { class: "badge info" }, "Ready to confirm")
               : h("span", { class: "badge muted" }, "Not scanned");
  // The score is for the lecturer (and Canvas), not the TA: it sits in small print at the bottom.
  const header = h("div", { class: "card" },
    h("h2", {}, s.student.name),
    h("p", { class: "meta" }, `Team ${s.student.team} · ${s.student.student_no} · ${s.sheet_id_display}`),
    h("p", { class: "meta" }, status));

  const parts = [header];

  // Every scan is confirmed by a TA; confirming deletes the sheet's photos.
  // On the scan screen (compact) the confirm buttons sit below the sheet instead.
  if (s.needs_confirm && !compact) {
    const open = s.pending.length;
    parts.push(h("div", { class: "card alert" },
      h("b", {}, "Not confirmed yet"),
      h("p", { class: "meta" }, "Check the answers, then confirm. The photos of this sheet are deleted when you confirm."),
      h("div", { class: "actions" },
        h("button", { class: "btn primary", disabled: open ? true : null,
                      onclick: async () => redraw(await api(`/api/sheet/${s.sheet_id}/confirm`, { method: "POST" })) },
          open ? "Answer the flagged rows first" : "Confirm"))));
  }

  const choiceButtons = (r) => h("div", { class: "choices" },
    [...r.options].map((L) => h("button", { class: r.final === L ? "on" : null, onclick: () => setAnswer(r.position, L) }, L)),
    h("button", { class: "blank" + (r.final === "blank" ? " on" : ""), onclick: () => setAnswer(r.position, "blank") }, "Blank"));

  const rowEl = (r) => {
    const pending = scanned && r.final === null;
    const answered = r.final !== null;
    return h("div", { class: "qrow" + (pending ? " pending" : "") },
      h("div", { class: "qhead" },
        h("b", {}, `Question ${r.position}`),
        pending ? h("span", { class: "badge warn" }, r.reason_text || "Choose the intended answer")
        : answered ? h("span", {},
            h("span", { class: "mark" }, r.final === "blank" ? "Blank" : r.final),
            r.source !== "scan" ? h("span", { class: "tag" }, ` · set by ${r.source === "ta" ? "TA" : "hand"}`) : null)
        : h("span", { class: "tag" }, "—")),
      (pending || opts.showCrops) && r.crop ? h("img", { class: "crop", src: r.crop, alt: `Row ${r.position} as photographed` }) : null,
      choiceButtons(r));
  };

  const pendingRows = s.rows.filter((r) => scanned && r.final === null);
  if (pendingRows.length) {
    parts.push(h("div", { class: "card" },
      h("b", {}, pendingRows.length === 1 ? "1 row needs you" : `${pendingRows.length} rows need you`),
      h("p", { class: "meta" }, "Judge by intent: an X marks the new answer, and a letter may be written beside the row. "
        + "Every question should be answered, so a row that looks empty may hold a faint mark; tap Blank only if there is really nothing."),
      pendingRows.map(rowEl)));
  }

  if (s.overlay) {
    parts.push(h("details", { class: "card", open: !compact ? true : null },
      h("summary", {}, "What the scanner saw"),
      h("p", { class: "meta" }, "Green = filled, orange = unsure, boxed rows went to review."),
      h("img", { class: "overlay", src: s.overlay, alt: "Scanned answer block" })));
  }

  const others = s.rows.filter((r) => !(scanned && r.final === null));
  const allRows = h(compact ? "details" : "div", { class: "card" },
    compact ? h("summary", {}, "All answers") : h("b", {}, scanned ? "All answers" : "Answers"),
    others.map(rowEl));
  parts.push(allRows);
  if (scanned && !compact)
    parts.push(h("p", { class: "fine" }, `iRAT score ${s.points}/${s.max_points}`
      + (s.pending.length ? ` (${s.pending.length} open)` : "")));

  el.replaceChildren(...parts);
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

function initScan() {
  const input = $("#photo"), status = $("#status"), out = $("#result"), progress = $("#progress");
  let photo = null;
  let waitFor = null;        // a confirm/discard sent as the camera opened; the next upload waits for it
  let allScanned = false;    // every sheet of this RAT has been scanned: nothing "next" to scan
  let sending = false;       // a new photo is on its way (the camera wasn't cancelled)

  const busy = (text) => { status.className = "status busy"; status.textContent = text; };
  const idle = (text = "") => { status.className = "status"; status.textContent = text; };
  const retake = () => input.click();

  const showProgress = (p) => {
    if (!p || p.expected === undefined) return;
    allScanned = p.missing === 0;
    progress.textContent = `${p.scanned} of ${p.expected} scanned` + (p.needs_ta ? ` · ${p.needs_ta} need a TA` : "")
        + (p.to_confirm ? ` · ${p.to_confirm} to confirm` : "");
  };
  async function refreshProgress() { showProgress(await api("/api/progress")); }

  async function send(extra = {}) {
    busy("Reading the sheet…");
    if (waitFor) { await waitFor; waitFor = null; }
    const fd = new FormData();
    fd.append("photo", photo, "sheet.jpg");
    for (const [k, v] of Object.entries(extra)) fd.append(k, v);
    const s = await api("/api/scan", { method: "POST", body: fd });
    idle();
    if (s.ok) {
      if (navigator.vibrate) navigator.vibrate(s.pending.length ? [40, 60, 40] : 40);
      const box = h("div"), actions = h("div");
      const post = async (sid, what) => {
        const ns = await api(`/api/sheet/${sid}/${what}`, { method: "POST" });
        if (ns.ok === false) { idle(ns.hint || ns.error); return null; }
        showProgress(ns.progress);
        return ns;
      };
      // A <label for="photo"> opens the camera directly, so the tap stays a user gesture
      // on iPhone; the confirm/discard request runs alongside and the upload waits for it.
      // If the camera is cancelled, the screen still follows what was done.
      const camera = (text, cls, what, st) => h("label", { class: cls, for: "photo",
        onclick: what ? () => { waitFor = post(st.sheet_id, what).then((ns) => { if (ns && !sending) after(what, ns); return ns; }); } : null }, text);
      const after = (what, ns) => {
        if (what === "confirm") { show(ns); return; }
        out.replaceChildren(h("div", { class: "card" }, h("b", {}, "Photo discarded"),
          h("p", { class: "meta" }, `${ns.student.name}'s sheet is not scanned now. Take a new photo of it.`)));
        idle();
      };
      const retake = (st) => camera("Retake photo", "btn wide", "discard", st);
      const setActions = (st, note = "") => {
        if (!st.needs_confirm) {
          actions.replaceChildren(allScanned
            ? h("a", { class: "btn primary wide", href: "/" }, "All sheets scanned · see sheets")
            : camera("Scan next sheet", "btn primary wide"));
          idle(note || (allScanned ? "Confirmed. That was the last sheet." : "Confirmed. Ready for the next sheet."));
        } else if (st.pending.length) {
          actions.replaceChildren(h("button", { class: "btn wide", disabled: true }, "Answer the flagged rows to confirm"), retake(st));
          idle(note + (st.pending.length === 1 ? "1 row needs you." : `${st.pending.length} rows need you.`));
        } else {
          const confirmBtn = h("button", { class: allScanned ? "btn primary wide" : "btn wide",
            onclick: async () => { const ns = await post(st.sheet_id, "confirm"); if (ns) show(ns); } }, "Confirm");
          actions.replaceChildren(
            ...(allScanned ? [] : [camera("Confirm and scan next", "btn primary wide", "confirm", st)]),
            confirmBtn, retake(st));
          idle(note + "Check the answers, then confirm. The photo is deleted when you confirm.");
        }
      };
      const show = (st, note) => {
        renderSheet(box, st, { compact: true, onChange: (ns) => { refreshProgress(); setActions(ns); } });
        setActions(st, note);
      };
      showProgress(s.progress);
      show(s, s.replaced ? "Replaced with the new photo. " : "");
      out.replaceChildren(box, actions);
    } else if (s.duplicate) {
      out.replaceChildren(h("div", { class: "card alert" },
        h("b", {}, "Already scanned"), h("p", {}, s.hint),
        h("div", { class: "actions" },
          h("button", { class: "btn primary", onclick: () => send({ ...extra, replace: "true" }) }, "Replace"),
          h("a", { class: "btn", href: `/sheet/${s.sheet_id}` }, "Open sheet"),
          h("button", { class: "btn", onclick: retake }, "Scan another"))));
    } else {
      const idBox = s.ask_sheet_id ? h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); send({ sheet_id: e.target.sid.value }); } },
        h("input", { name: "sid", placeholder: "Sheet ID, e.g. 7K3F-9QX2-M", autocapitalize: "characters", autocomplete: "off", spellcheck: "false" }),
        h("button", { class: "btn primary", type: "submit" }, "Use ID")) : null;
      out.replaceChildren(h("div", { class: "card error" },
        h("b", {}, "Couldn't read this photo"), h("p", {}, s.hint || s.error),
        idBox,
        h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: retake }, "Retake photo"))));
    }
  }

  input.addEventListener("change", async () => {
    const file = input.files && input.files[0];
    input.value = "";
    if (!file) return;
    sending = true;
    out.replaceChildren();
    busy("Preparing the photo…");
    photo = await shrinkPhoto(file);
    try { await send(); } finally { sending = false; }
  });
}
