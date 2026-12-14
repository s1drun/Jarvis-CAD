// Native <dialog>s opened with showModal(): the confirm question, form dialogs and sheets.
// Focus returns to whatever opened them; a click outside the box closes them; Escape is the browser's own.
import { $, busy, h, icon } from "./dom.js";
import { holdsInput } from "./connection.js";
import { current } from "./views.js";
import { placeNotices } from "./toasts.js";
import { guardRoutes } from "./router.js";

let formsOpen = 0;
holdsInput(() => formsOpen > 0); // a form being filled in is never thrown away by a reload
let uid = 0;
const nextId = (prefix) => `${prefix}-${++uid}`;

function returnFocus(opener) {
  const seen = opener && opener.isConnected && opener.getClientRects().length > 0; // not in a hidden view
  if (seen && typeof opener.focus === "function" && opener !== document.body) {
    opener.focus();
    return;
  }
  const heading = $(`h-${current()}`);
  if (heading) heading.focus({ preventScroll: true });
}

const stack = []; // the open dialogs, the top one last: the notices live in the top one

// The dialog on top is asked to close as Escape would (a form still sending refuses); true when one was open.
function closeTop() {
  const top = stack[stack.length - 1];
  if (!top || !top.open) return false;
  if (top.dispatchEvent(new Event("cancel", { cancelable: true }))) top.close();
  return true;
}
guardRoutes(closeTop);

export function openDialog(dialog, { onClose, mayClose } = {}) {
  const opener = document.activeElement;
  const onClick = (e) => {
    if (e.target !== dialog || (mayClose && !mayClose())) return;
    const r = dialog.getBoundingClientRect();
    const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    if (!inside) dialog.close(); // the backdrop; a click on the box's own padding stays
  };
  dialog.addEventListener("click", onClick);
  dialog.addEventListener("close", () => {
    dialog.removeEventListener("click", onClick);
    const at = stack.indexOf(dialog);
    if (at >= 0) stack.splice(at, 1);
    placeNotices(stack[stack.length - 1]); // before onClose, which may remove the dialog and all inside it
    try {
      if (onClose) onClose();
    } finally {
      returnFocus(opener);
    }
  }, { once: true });
  dialog.showModal();
  stack.push(dialog);
  placeNotices(dialog);
}

// --- the confirm question --------------------------------------------------------------------------

let asked = null; // { resolve, answer } of the question on show
let wired = false;

function wireConfirm() {
  if (wired) return;
  wired = true;
  const dialog = $("dlg-confirm");
  $("confirm-yes").addEventListener("click", () => {
    if (asked) asked.answer = true;
    dialog.close();
  });
  $("confirm-no").addEventListener("click", () => dialog.close());
}

export function askConfirm({ title, text, yes, no = "Cancel" }) {
  wireConfirm();
  const dialog = $("dlg-confirm");
  return new Promise((resolve) => {
    if (asked) { // a second question while one is open: the first is answered "no"
      const earlier = asked;
      asked = null;
      earlier.resolve(false);
    }
    $("confirm-title").textContent = title;
    $("confirm-text").textContent = text || "";
    $("confirm-yes").textContent = yes;
    $("confirm-no").textContent = no;
    asked = { resolve, answer: false };
    if (!dialog.open) {
      openDialog(dialog, {
        onClose: () => {
          const question = asked;
          asked = null;
          if (question) question.resolve(question.answer);
        },
      });
    }
    $("confirm-no").focus();
  });
}

// --- form dialogs ----------------------------------------------------------------------------------

function control(field, id) {
  const common = { id, name: field.name, required: !!field.required };
  if (field.kind === "textarea") {
    const area = h("textarea", { ...common, class: "textarea", rows: 5, value: field.value ?? "" });
    if (field.max) area.maxLength = field.max; // maxLength = undefined would become maxlength="0"
    return area;
  }
  if (field.kind === "select") {
    const select = h("select", { ...common, class: "select" },
      (field.options || []).map((o) => h("option", { value: o.value, text: o.label })));
    if (field.value !== undefined && field.value !== null) select.value = String(field.value);
    return select;
  }
  if (field.kind === "number") {
    const input = h("input", { ...common, class: "input", type: "number", inputMode: "numeric",
      value: field.value ?? "" });
    if (field.max !== undefined) input.max = String(field.max);
    if (field.min !== undefined) input.min = String(field.min);
    return input;
  }
  if (field.kind === "time") { // the page's own 24-hour field: a native time input follows the browser's locale
    return h("input", { ...common, class: "input", type: "text", inputMode: "numeric", placeholder: "hh:mm",
      maxLength: 5, autocomplete: "off", value: field.value ?? "" });
  }
  const input = h("input", { ...common, class: "input", type: field.kind === "date" ? "date" : "text",
    autocomplete: "off", value: field.value ?? "" });
  if (field.max && field.kind !== "date") input.maxLength = field.max;
  return input;
}

function readValue(field, el) {
  if (field.kind === "number") return el.value.trim() === "" ? null : Number(el.value);
  if (field.kind === "select") return el.value;
  return el.value.trim();
}

export function formDialog({ title, cls = "", fields = [], submit, onSubmit }) {
  const titleId = nextId("dlg-title");
  const error = h("p", { class: "form-error", role: "alert" });
  const inputs = [];
  const rows = fields.map((field) => {
    const id = nextId(`f-${field.name}`);
    const el = control(field, id);
    inputs.push([field, el]);
    let counter = null;
    if (field.counter && field.max) {
      counter = h("span", { class: "tnum", text: `${el.value.length}/${field.max}` });
      el.addEventListener("input", () => { counter.textContent = `${el.value.length}/${field.max}`; });
    }
    const hint = field.hint || counter
      ? h("p", { class: "hint field-hint" }, h("span", { text: field.hint || "" }), counter) : null;
    return h("div", { class: "field" }, h("label", { for: id, text: field.label }), el, hint);
  });
  const cancel = h("button", { type: "button", class: "btn ghost", text: "Cancel" });
  const send = h("button", { type: "submit", class: "btn primary", text: submit });
  const close = h("button", { type: "button", class: "icon-btn", "aria-label": "Close", title: "Close" }, icon("x"));
  const form = h("form", { class: "modal-in", method: "dialog", noValidate: false },
    h("div", { class: "modal-head" }, h("h2", { id: titleId, text: title }), close),
    h("div", { class: "modal-body" }, rows, error),
    h("div", { class: "modal-foot" }, cancel, send));
  const dialog = h("dialog", { class: `modal ${cls}`.trim(), "aria-labelledby": titleId }, form);
  $("dialogs").append(dialog);

  return new Promise((resolve) => {
    let result = null;
    let sending = null; // the submit in flight: closing waits for its answer, so a change made is never reported lost
    formsOpen += 1;
    const closeUnlessSending = () => { if (!sending) dialog.close(); };
    cancel.addEventListener("click", closeUnlessSending);
    close.addEventListener("click", closeUnlessSending);
    dialog.addEventListener("cancel", (e) => { if (sending) e.preventDefault(); }); // Escape
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (sending) return;
      error.textContent = "";
      const values = {};
      for (const [field, el] of inputs) values[field.name] = readValue(field, el);
      sending = busy(send, async () => onSubmit(values)).then((value) => {
        result = value;
        sending = null;
        if (dialog.open) dialog.close();
      }, (err) => {
        sending = null;
        error.textContent = err && err.message ? err.message : String(err);
      });
    });
    openDialog(dialog, {
      mayClose: () => !sending,
      onClose: () => {
        formsOpen -= 1;
        dialog.remove();
        if (sending) sending.then(() => resolve(result)); // closed anyway (a browser may on a second Escape)
        else resolve(result);
      },
    });
    if (inputs.length) inputs[0][1].focus();
  });
}

// --- sheets ----------------------------------------------------------------------------------------

export function openSheet({ title, cls = "", body, actions = [] }) {
  const titleId = nextId("sheet-title");
  const close = h("button", { type: "button", class: "icon-btn", "aria-label": "Close", title: "Close" }, icon("x"));
  const dialog = h("dialog", { class: `sheet ${cls}`.trim(), "aria-labelledby": titleId },
    h("div", { class: "sheet-in" },
      h("div", { class: "grab", "aria-hidden": "true" }),
      h("div", { class: "sheet-head" }, h("h2", { id: titleId, text: title }), close),
      h("div", { class: "sheet-body" }, body),
      actions && actions.length ? h("div", { class: "sheet-foot" }, actions) : null));
  $("dialogs").append(dialog);
  close.addEventListener("click", () => dialog.close());
  openDialog(dialog, { onClose: () => dialog.remove() });
  close.focus();
  return { dialog, close: () => { if (dialog.open) dialog.close(); } };
}
