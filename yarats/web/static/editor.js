"use strict";
/* YARATS: the RAT editor (docs/rat-editor-plan.md). Uses h, $, api and csrf from desk.js,
   and KaTeX (with mhchem) for the preview when it is loaded.

     renderMathIn(el) the same for read-only text: elements marked data-tex
     renderText(src)  question text -> HTML: $…$ and $$…$$ with KaTeX, **bold**, *italic*,
                      `code` outside math, as yarats/latex_text.py prints them on the sheet
     RatEditor        the form: details, questions with options and notes; saves a second
                      after the last change (PUT /api/rats/<id>) and shows the problems
                      the server finds plus formulas KaTeX can't read */

const MATH = /(?<!\\)\$\$([\s\S]+?)(?<!\\)\$\$|\\\[([\s\S]+?)\\\]|(?<!\\)\$([\s\S]+?)(?<!\\)\$|\\\(([\s\S]+?)\\\)/g;
const FORMAT = /`([^`]+)`|\*\*\*(?=\S)([\s\S]+?)(?<=\S)\*\*\*|\*\*(?=\S)([\s\S]+?)(?<=\S)\*\*|\*(?=[^\s*])([\s\S]+?)(?<=[^\s*])\*/g;
const LITERAL = [["\\$", "\u0000", "$"], ["\\*", "\u0001", "*"], ["\\`", "\u0002", "`"]];
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function formatText(s) {
  let out = "", pos = 0;
  for (const m of s.matchAll(FORMAT)) {
    out += esc(s.slice(pos, m.index));
    const [, code, both, bold, italic] = m;
    if (code !== undefined) out += `<code>${esc(code)}</code>`;
    else if (both !== undefined) out += `<b><i>${formatText(both)}</i></b>`;
    else if (bold !== undefined) out += `<b>${formatText(bold)}</b>`;
    else out += `<i>${formatText(italic)}</i>`;
    pos = m.index + m[0].length;
  }
  return out + esc(s.slice(pos));
}

function textHTML(s) {
  for (const [lit, mark] of LITERAL) s = s.split(lit).join(mark);
  let html = formatText(s);
  for (const [, mark, out] of LITERAL) html = html.split(mark).join(out);
  return html.replace(/\n/g, "<br>");
}

/** {html, errors}: the text as the sheet shows it; errors are formulas KaTeX can't read. */
function renderText(src) {
  let html = "", pos = 0;
  const errors = [];
  for (const m of src.matchAll(MATH)) {
    html += textHTML(src.slice(pos, m.index));
    const display = m[1] !== undefined || m[2] !== undefined;
    const tex = m[1] ?? m[2] ?? m[3] ?? m[4];
    if (window.katex) {
      try { html += window.katex.renderToString(tex, { displayMode: display, throwOnError: true }); }
      catch (e) {
        errors.push(String(e.message || e).replace(/^KaTeX parse error: /, ""));
        html += `<span class="texerr">${esc(m[0])}</span>`;
      }
    } else html += `<code>${esc(m[0])}</code>`;
    pos = m.index + m[0].length;
  }
  return { html: html + textHTML(src.slice(pos)), errors };
}

/** Render the text of every [data-tex] element in `root` as the sheet shows it. */
function renderMathIn(root) {
  for (const el of root.querySelectorAll("[data-tex]")) {
    el.innerHTML = renderText(el.textContent).html;
    el.removeAttribute("data-tex");
  }
}

/** What changed between two texts: short ones as old → new; long ones only around the
 *  change ("…the network and broadcast addresses<ins>, and the router</ins>."). */
function changeDiff(a, b, cut) {
  if (a.length <= 90 && b.length <= 90)
    return h("span", { class: "diff" }, h("del", {}, cut(a)), " → ", h("ins", {}, cut(b)));
  let p = 0;
  while (p < a.length && p < b.length && a[p] === b[p]) p++;
  let s = 0;
  while (s < a.length - p && s < b.length - p && a[a.length - 1 - s] === b[b.length - 1 - s]) s++;
  const lead = a.slice(0, p), tail = a.slice(a.length - s);
  const clip = (t) => (t.length > 120 ? t.slice(0, 120) + "…" : t);
  return h("span", { class: "diff inline" },
    lead.length > 40 ? "…" + lead.slice(-40) : lead,
    a.length - s > p ? h("del", {}, clip(a.slice(p, a.length - s))) : null,
    b.length - s > p ? h("ins", {}, clip(b.slice(p, b.length - s))) : null,
    tail.length > 40 ? tail.slice(0, 40) + "…" : tail);
}

class RatEditor {
  constructor(el, doc, limits) {
    this.el = el;
    this.limits = limits;
    this.doc = doc;
    this.revision = doc.revision;
    this.problems = doc.problems || [];
    this.texErrors = new Map();         // "q3:text" or "q3:o:b" -> message
    this.scoringOpen = new Set();       // questions whose Scoring panel is open
    this.timer = null; this.saving = false; this.again = false; this.dirty = false; this.stopped = false;
    this.status = document.getElementById("ed-status");
    window.addEventListener("beforeunload", (e) => { if (this.dirty) e.preventDefault(); });
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && this.mode === "draft") {
        const card = e.target.closest("[data-q]");
        e.preventDefault();
        this.addQuestion(card ? Number(card.dataset.q) + 1 : this.doc.questions.length);
      }
    });
    const pv = document.getElementById("ed-preview");
    if (pv) pv.addEventListener("click", () => this.preview(pv));
    this.render();
    this.setStatus(doc.updated ? `Saved${doc.updated_by ? " by " + doc.updated_by : ""}` : "");
  }

  get printed() { return this.title + (this.doc.date ? ` · ${this.doc.date}` : ""); }

  get title() {
    const head = this.doc.number ? `RAT ${this.doc.number}` : "";
    return [head, this.doc.topic.trim()].filter(Boolean).join(" · ") || "Untitled RAT";
  }

  // ---- drawing ------------------------------------------------------------
  get mode() { return this.doc.mode || (this.doc.editable ? "draft" : "readonly"); }

  render(focus) {
    const ro = this.mode === "readonly", draft = this.mode === "draft";
    this.el.replaceChildren(...[this.mode === "fix" ? this.fixNotice() : null, this.details(ro),
      ...this.doc.questions.map((q, i) => this.question(q, i)),
      !draft || this.doc.questions.length >= this.limits.questions ? null
        : h("button", { class: "btn addq", type: "button", onclick: () => this.addQuestion(this.doc.questions.length) },
          h("i", { class: "fa-solid fa-plus", "aria-hidden": "true" }), "Question"),
      draft ? h("p", { class: "fine" }, "Ctrl+Enter (⌘+Enter) adds a question after the one you are in.") : null,
      h("section", { class: "card edchanges", id: "ed-changes", hidden: !this.doc.changes?.length || null }, this.changeLog())]
      .filter(Boolean));                                     // replaceChildren would print a null as "null"
    this.side();
    if (focus) { const f = this.el.querySelector(focus); if (f) { f.focus(); f.scrollIntoView?.({ block: "nearest" }); } }
  }

  fixNotice() {
    return h("div", { class: "card fixnote" },
      h("i", { class: "fa-solid fa-lock", "aria-hidden": "true" }),
      h("div", {},
        h("b", {}, "The sheets are built."),
        h("p", { class: "meta" }, "Text, notes and images can still be fixed: it is saved and logged, and sheets already "
          + "printed keep the old text. Which options give the point is changed under Scoring, below each question."),
        this.doc.answered ? null : h("form", { method: "post", action: `/rats/${this.doc.id}/unlock`,
          onsubmit: (e) => { if (!confirm("Throw the built sheets away to add, remove or move questions or options? "
            + "Printed copies stop working: build and print again afterwards.")) e.preventDefault(); else this.dirty = false; } },
          h("input", { type: "hidden", name: "csrf", value: csrf() }),
          h("button", { class: "btn small", type: "submit" }, h("i", { class: "fa-solid fa-unlock", "aria-hidden": "true" }),
            "Edit the questions"), h("span", { class: "fine" }, " Nothing is scanned yet, so the sheets can be built again."))));
  }

  details(ro) {
    const d = this.doc;
    const field = (label, input, extra, cls) => h("label", { class: cls }, h("span", { class: "flabel" }, label, extra), input);
    return h("section", { class: "card eddetails" },
      h("div", { class: "formrow" },
        field("Number", h("input", { type: "number", min: "1", max: "99", value: d.number ?? "", disabled: ro,
          "data-field": "number", oninput: (e) => { d.number = e.target.value ? Number(e.target.value) : null; this.changed(); } }),
          null, "num"),
        field("Topic", h("input", { value: d.topic, disabled: ro, placeholder: "Transport layer", "data-field": "topic",
          oninput: (e) => { d.topic = e.target.value; this.changed(); } }), h("span", { class: "optional" }, " (optional)"), "grow"),
        field("Date", h("input", { type: "date", value: d.date, disabled: ro, "data-field": "date",
          oninput: (e) => { d.date = e.target.value; this.changed(); } }), h("span", { class: "optional" }, " (optional)"), "date")),
      h("p", { class: "fine" }, "Printed on the sheet: ", h("b", { id: "ed-printed" }, this.printed)));
  }

  /** The options that give the point: the adjusted ones, or the correct one. */
  pointsFor(q) { return new Set(q.accepted?.length ? q.accepted : q.correct ? [q.correct] : []); }

  scoringBadge(q) {
    if (q.counts === false) return h("span", { class: "badge warn" }, "Doesn't count");
    if (q.accepted?.length > 1) return h("span", { class: "badge info" }, `${q.accepted.length} options give the point`);
    if (q.accepted?.length === 1 && q.accepted[0] !== q.correct) return h("span", { class: "badge info" }, "Correct option changed");
    return null;
  }

  question(q, i) {
    const ro = this.mode === "readonly", draft = this.mode === "draft", n = this.doc.questions.length;
    const tool = (icon, label, fn, off) => h("button", { class: "iconbtn", type: "button", title: label, "aria-label": label,
      disabled: off || null, onclick: fn }, h("i", { class: `fa-solid fa-${icon}`, "aria-hidden": "true" }));
    const opts = q.options.length, points = this.pointsFor(q);
    return h("section", { class: "card edq" + (q.counts === false ? " void" : ""), id: `q-${q.id}`, "data-q": i },
      h("header", {}, h("h2", {}, `Question ${i + 1}`), this.scoringBadge(q),
        h("span", { class: "tools" },
          draft ? tool("trash-can", "Delete the question", () => this.removeQuestion(i), n === 1) : null,
          this.mode === "fix" ? h("button", { class: "btn small", type: "button", "aria-expanded": String(this.scoringOpen.has(q.id)),
            onclick: () => { this.scoringOpen.has(q.id) ? this.scoringOpen.delete(q.id) : this.scoringOpen.add(q.id); this.render(); } },
            h("i", { class: "fa-solid fa-scale-balanced", "aria-hidden": "true" }), "Scoring") : null)),
      this.historyNote(q, ro),
      this.textField(q, "text", `q:${q.id}:text`, ro, "The question"),
      this.imageField(q, ro),
      this.scoringOpen.has(q.id) && this.mode === "fix" ? this.scoringPanel(q) : null,
      h("fieldset", { class: "edopts" },
        h("legend", {}, "Options ", h("span", { class: "optional" }, draft ? "· mark the correct one · shuffled on every sheet"
          : "· shuffled on every sheet")),
        q.options.map((o) => h("div", { class: "edopt" + (points.has(o.id) && q.counts !== false ? " right" : "") },
          h("label", { class: "correct", title: draft ? "The correct option" : "Changed under Scoring" },
            h("input", { type: "radio", name: `correct-${q.id}`, checked: q.correct === o.id || null, disabled: !draft,
              "aria-label": "Correct", onchange: () => { q.correct = o.id; this.changed(true, `#q-${q.id} [name="correct-${q.id}"]:checked`); } })),
          this.textField(o, "text", `q:${q.id}:o:${o.id}`, ro, "An option", true),
          draft ? tool("xmark", "Remove the option", () => this.removeOption(q, o), opts <= this.limits.min_options) : null)),
        !draft || opts >= this.limits.max_options ? null
          : h("button", { class: "btn small", type: "button", onclick: () => this.addOption(q) },
            h("i", { class: "fa-solid fa-plus", "aria-hidden": "true" }), "Option")),
      h("details", { class: "ednote", open: q.note ? true : null },
        h("summary", {}, "Note ", h("span", { class: "optional" }, "(optional, never printed)")),
        h("textarea", { rows: "2", disabled: ro, placeholder: "Why the answer is right, a source, …", "data-field": `q:${q.id}:note`,
          oninput: (e) => { q.note = e.target.value; this.changed(); } }, q.note)));
  }

  /** Where this question's scoring was changed before (it came from a copy): check it before using it again. */
  historyNote(q, ro) {
    if (!q.history?.length) return null;
    return h("div", { class: "history" },
      h("i", { class: "fa-solid fa-triangle-exclamation", "aria-hidden": "true" }),
      h("div", {},
        h("b", {}, "This question's scoring was changed where it was used before. Check it before using it again."),
        h("ul", {}, q.history.map((x) => h("li", {}, `${x.where}: ${x.what}`, x.reason ? h("span", { class: "meta" }, ` · Why: ${x.reason}`) : null))),
        ro ? null : h("button", { class: "btn small", type: "button", onclick: () => { q.history = []; this.changed(true); } },
          h("i", { class: "fa-solid fa-check", "aria-hidden": "true" }), "Checked, hide this")));
  }

  /** The question's image (one at most, between the text and the options), or a button to add one. */
  imageField(q, ro) {
    if (!q.image) {
      if (ro) return null;
      const input = h("input", { type: "file", accept: "image/png,image/jpeg,application/pdf,.pdf", hidden: true,
        onchange: (e) => { if (e.target.files[0]) this.uploadImage(q, e.target.files[0]); } });
      return h("div", { class: "edimage add" }, input, h("button", { class: "btn small", type: "button", onclick: () => input.click() },
        h("i", { class: "fa-solid fa-image", "aria-hidden": "true" }), "Image"), h("span", { class: "fine" }, " PNG or JPG, between the text and the options"));
    }
    return h("div", { class: "edimage" },
      h("img", { src: q.image_url, alt: `The image of question` }),
      ro ? null : h("div", { class: "imgtools" },
        h("span", { class: "fine" }, "Printed as wide as the column."),
        h("button", { class: "btn small bad-text", type: "button", onclick: () => {
          if (confirm("Remove the image from this question?")) { q.image = null; q.image_url = null; this.changed(true); } } },
          h("i", { class: "fa-solid fa-xmark", "aria-hidden": "true" }), "Remove")));
  }

  async uploadImage(q, file) {
    const form = new FormData();
    form.append("image", file);
    this.setStatus("Uploading the image…");
    const res = await api(`/api/rats/${this.doc.id}/images`, { method: "POST", body: form, headers: { "X-CSRF-Token": csrf() } });
    if (!res.name) { this.setStatus(`Image not added: ${res.hint || res.error}`, true); return; }
    q.image = res.name; q.image_url = res.url;
    this.changed(true);
  }

  scoringPanel(q) {
    const points = this.pointsFor(q);
    const picked = new Set(points);
    let counts = q.counts !== false;
    const reason = h("textarea", { rows: "2", placeholder: "Why: e.g. “reliable” wasn't defined, so B can be argued for as well" }, q.scoring_reason || "");
    const boxes = h("div", { class: "scorebox" }, q.options.map((o) => h("label", {},
      h("input", { type: "checkbox", checked: points.has(o.id) || null,
        onchange: (e) => { e.target.checked ? picked.add(o.id) : picked.delete(o.id); } }),
      h("span", { class: "opttext" }), o.id === q.correct ? h("small", { class: "meta" }, " the printed key") : null)));
    boxes.querySelectorAll(".opttext").forEach((el, k) => { el.innerHTML = renderText(q.options[k].text).html; });
    const voidBox = h("label", { class: "voidq" }, h("input", { type: "checkbox", checked: !counts || null,
      onchange: (e) => { counts = !e.target.checked; boxes.classList.toggle("off", !counts); } }),
      "This question doesn't count: it is left out of every student's points and maximum");
    if (!counts) boxes.classList.add("off");
    const save = async () => {
      const body = { question: q.id, accepted: q.options.map((o) => o.id).filter((id) => picked.has(id)), counts, reason: reason.value };
      const send = (dry) => api(`/api/rats/${this.doc.id}/scoring`, { method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() }, body: JSON.stringify({ ...body, dry_run: dry }) });
      const dry = await send(true);
      if (!dry.ok) { alert(dry.hint || dry.error); return; }
      const m = dry.impact;
      const lines = [`${m.changed} of ${m.students} scanned student${m.students === 1 ? "" : "s"} get a different score.`];
      if (m.before !== null) lines.push(`Average: ${m.before} % now, ${m.after} % after.`);
      if (m.max_before !== m.max_after) lines.push(`Max points: ${m.max_before} now, ${m.max_after} after.`
        + (m.hand_scores ? ` ${m.hand_scores} score${m.hand_scores === 1 ? "" : "s"} entered by hand stay as they are: check them.` : ""));
      if (!reason.value.trim()) { alert("Say why the scoring changes: the reason is kept with the change."); reason.focus(); return; }
      if (!confirm(lines.join("\n") + "\n\nChange the scoring?")) return;
      const res = await send(false);
      if (!res.ok) { alert(res.hint || res.error); return; }
      const fresh = res.doc.questions.find((x) => x.id === q.id);
      Object.assign(q, { accepted: fresh.accepted, counts: fresh.counts, scoring_reason: fresh.scoring_reason });
      this.revision = res.doc.revision;
      this.doc.changes = res.doc.changes;
      this.scoringOpen.delete(q.id);
      this.render();
      this.setStatus("Scoring changed");
    };
    return h("div", { class: "scoring" },
      h("h3", {}, "Which options give the point"),
      h("p", { class: "meta" }, "For a question that turned out unclear: tick every option that should count as right. "
        + "Every score is recomputed. The printed sheets don't change."),
      boxes, voidBox, h("label", { class: "flabel" }, "Reason ", h("small", {}, "(kept with the change, shown to the course's staff)"), reason),
      h("div", { class: "actions end" },
        h("button", { class: "btn", type: "button", onclick: () => { this.scoringOpen.delete(q.id); this.render(); } }, "Cancel"),
        h("button", { class: "btn primary", type: "button", onclick: save }, "Save the scoring…")));
  }

  changeLog() {
    const when = (iso) => { const t = new Date(iso); return isNaN(t) ? iso : t.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }); };
    const cut = (s) => (s && s.length > 90 ? s.slice(0, 90) + "…" : s || "(empty)");
    return [h("h2", {}, "Changes since the sheets were built"),
      h("ul", { class: "changelog" }, (this.doc.changes || []).map((c) => h("li", {},
        h("span", { class: "meta" }, `${when(c.at)} · ${c.who || "someone"}`), h("b", {}, c.summary),
        c.old !== null || c.new !== null ? changeDiff(c.old || "", c.new || "", cut) : null,
        c.reason ? h("span", { class: "reason" }, `Why: ${c.reason}`) : null)))];
  }

  /** A text field with its preview under it (options: beside it). */
  textField(obj, key, id, ro, placeholder, inline) {
    const preview = h("div", { class: "preview" });
    const show = () => {
      const { html, errors } = renderText(obj[key]);
      const worth = inline ? /[$*`\\]/.test(obj[key]) : obj[key].trim();     // an option's plain text needs none
      preview.innerHTML = worth ? html : "";
      preview.hidden = !worth;
      if (errors.length) this.texErrors.set(id, errors[0]); else this.texErrors.delete(id);
    };
    const attrs = { "data-field": id, disabled: ro, placeholder, oninput: (e) => { obj[key] = e.target.value; show(); this.changed(); } };
    const input = inline ? h("input", { ...attrs, value: obj[key] })
      : h("textarea", { ...attrs, rows: "3", oninput: (e) => { obj[key] = e.target.value; grow(e.target); show(); this.changed(); } }, obj[key]);
    const grow = (t) => { t.style.height = "auto"; t.style.height = `${t.scrollHeight + 2}px`; };
    if (!inline) window.requestAnimationFrame?.(() => grow(input));
    show();
    return h("div", { class: "edfield" + (inline ? " inline" : "") }, input, preview);
  }

  side() {
    const nav = document.getElementById("ed-nav"), probs = document.getElementById("ed-problems");
    const title = document.getElementById("ed-title"), printed = document.getElementById("ed-printed");
    if (title) title.textContent = this.title;
    if (printed) printed.textContent = this.printed;
    const count = document.getElementById("ed-count");
    if (count) count.textContent = `${this.doc.questions.length} / ${this.limits.questions}`;
    const all = this.allProblems();
    const bad = new Set(all.filter((p) => p.q).map((p) => p.q));
    if (nav) nav.replaceChildren(...this.doc.questions.map((q, i) => h("li", { class: bad.has(i + 1) ? "bad" : "ok" },
      h("a", { href: `#q-${q.id}` }, h("i", { class: `fa-solid fa-${bad.has(i + 1) ? "circle-exclamation" : "circle-check"}`, "aria-hidden": "true" }),
        h("span", {}, q.text.trim() ? q.text.replace(/\s+/g, " ").slice(0, 60) : "(no text yet)")))));
    if (probs) probs.replaceChildren(...(all.length ? [h("h3", {}, `Problems (${all.length})`), h("ul", { class: "problems" },
      all.map((p) => h("li", {}, h("a", { href: p.q ? `#q-${this.doc.questions[p.q - 1]?.id}` : "#", onclick: (e) => {
        e.preventDefault(); this.focusProblem(p); } }, p.q ? `${p.q}: ${p.text}` : p.text))))]
      : [h("p", { class: "meta ready" }, h("i", { class: "fa-solid fa-circle-check", "aria-hidden": "true" }), "No problems: ready to build")]));
  }

  allProblems() {
    const tex = [...this.texErrors].map(([id, msg]) => {
      const qid = id.split(":")[1];
      return { q: this.doc.questions.findIndex((q) => q.id === qid) + 1, field: id, text: `Formula: ${msg}` };
    }).filter((p) => p.q > 0);
    return [...this.problems, ...tex].sort((a, b) => (a.q || 0) - (b.q || 0));
  }

  focusProblem(p) {
    const q = p.q ? this.doc.questions[p.q - 1] : null;
    const sel = !q ? `[data-field="number"]`
      : p.field === "correct" ? `#q-${q.id} input[type=radio]`
      : p.field === "options" ? `#q-${q.id} .edopt input:not([type=radio])`
      : p.field.startsWith("q:") ? `[data-field="${p.field}"]` : `[data-field="q:${q.id}:text"]`;
    const f = this.el.querySelector(sel);
    if (f) { f.scrollIntoView?.({ block: "center" }); f.focus(); }
  }

  // ---- changing the structure ---------------------------------------------
  addQuestion(at) {
    if (this.doc.questions.length >= this.limits.questions) return;
    const used = new Set(this.doc.questions.map((q) => q.id));
    let k = 1; while (used.has(`q${String(k).padStart(2, "0")}`)) k++;
    const id = `q${String(k).padStart(2, "0")}`;
    const options = [..."abcd"].map((o) => ({ id: o, text: "" }));
    this.doc.questions.splice(at, 0, { id, text: "", note: "", correct: null, options });
    this.changed(true, `[data-field="q:${id}:text"]`);
  }

  removeQuestion(i) {
    const q = this.doc.questions[i];
    if (this.doc.questions.length === 1) return;
    if ((q.text.trim() || q.options.some((o) => o.text.trim())) && !confirm(`Delete question ${i + 1}?`)) return;
    this.doc.questions.splice(i, 1);
    this.changed(true);
  }

  addOption(q) {
    const used = new Set(q.options.map((o) => o.id));
    const id = [..."abcdefghij"].find((c) => !used.has(c));
    q.options.push({ id, text: "" });
    this.changed(true, `[data-field="q:${q.id}:o:${id}"]`);
  }

  removeOption(q, o) {
    q.options = q.options.filter((x) => x !== o);
    if (q.correct === o.id) q.correct = null;
    this.texErrors.delete(`q:${q.id}:o:${o.id}`);
    this.changed(true);
  }

  // ---- saving ---------------------------------------------------------------
  changed(redraw = false, focus = null) {
    this.dirty = true;
    if (redraw) { this.texErrors.clear(); this.render(focus); } else this.side();
    if (this.stopped) return;
    this.setStatus("Unsaved changes");
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.save(), 800);
  }

  async save() {
    if (this.saving) { this.again = true; return; }
    this.saving = true; this.again = false;
    this.setStatus("Saving…");
    const d = this.doc;
    const body = { revision: this.revision, number: d.number, topic: d.topic, date: d.date,
      questions: d.questions.map((q) => ({ id: q.id, text: q.text, note: q.note, correct: q.correct, options: q.options,
        image: q.image || null, history: q.history || [] })) };
    const res = await api(`/api/rats/${d.id}`, { method: "PUT", body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() } });
    this.saving = false;
    if (res.error === "conflict") {
      this.stopped = true;
      this.setStatus("Not saved", true);
      this.el.prepend(h("div", { class: "card error" }, h("b", {}, "Not saved. "), res.hint, " ",
        h("button", { class: "btn small", type: "button", onclick: () => { this.dirty = false; location.reload(); } }, "Reload")));
      return;
    }
    if (res.ok === false || res.revision === undefined) { this.setStatus(`Not saved: ${res.hint || res.error}`, true); return; }
    this.revision = res.revision;
    this.problems = res.problems;
    this.doc.changes = res.changes;
    const log = document.getElementById("ed-changes");
    if (log) { log.replaceChildren(...this.changeLog()); log.hidden = !res.changes?.length; }
    if (this.again) { this.save(); return; }
    this.dirty = false;
    const t = new Date();
    this.setStatus(`Saved ${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}`);
    this.side();
  }

  /** Save what is pending, then build one sample sheet and show it (or the LaTeX error). */
  async preview(button) {
    const out = document.getElementById("ed-latex");
    button.disabled = true;
    button.classList.add("busy");
    clearTimeout(this.timer);
    if (this.dirty && this.doc.editable && !this.stopped) await this.save();
    const res = await api(`/rats/${this.doc.id}/preview`, { method: "POST", headers: { "X-CSRF-Token": csrf() } });
    button.disabled = false;
    button.classList.remove("busy");
    if (!res.ok) {
      const q = res.question ? this.doc.questions[res.question - 1] : null;
      out.replaceChildren(h("div", { class: "card error latexerr" },
        h("b", {}, q ? `LaTeX can't print question ${res.question}` : "LaTeX can't print the sheet"),
        h("p", {}, res.error || res.hint || ""),
        q ? h("a", { href: `#q-${q.id}` }, "Go to the question") : null));
      return;
    }
    out.replaceChildren(h("p", { class: "meta ready" }, h("i", { class: "fa-solid fa-file-pdf", "aria-hidden": "true" }),
      `Sheet: ${res.length}`));
    const dialog = document.getElementById("ed-pdf");
    if (!dialog) return;
    $("#ed-pdf-length", dialog).textContent = res.length;
    $("iframe", dialog).src = res.url;
    $("[data-close]", dialog).onclick = () => dialog.close();
    dialog.showModal?.();
  }

  setStatus(text, bad = false) {
    if (!this.status) return;
    this.status.textContent = text;
    this.status.classList.toggle("error", bad);
  }
}

function initEditor(el, doc, limits) { return new RatEditor(el, doc, limits); }
