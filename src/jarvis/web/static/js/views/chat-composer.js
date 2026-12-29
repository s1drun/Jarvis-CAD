// The Chat view's composer: the multi-line box, pictures (picker, paste, drop), Send that becomes Stop, the hint row.
// Today's rules: the box and the picture clear at once on send, and come back on a failure only if nothing new
// was typed or attached meanwhile. The question itself appears when the `user` event arrives.
import { $, h, icon } from "../dom.js";
import { failed, post } from "../api.js";
import { holdsInput } from "../connection.js";
import { askStop } from "../controls.js";
import { restoreAfterFailure, sendMode } from "../chat-rules.js";
import { askBody, keepsDraft, shouldTouch } from "../private-rules.js";
import { canStop, on, state } from "../store.js";
import { current } from "../views.js";

export const PICTURE_SIDE = 2576;
const PLACEHOLDER = "Ask Jarvis…";
const PLACEHOLDER_PICTURE = "Ask about the picture…";
const PLACEHOLDER_OFFLINE = "Jarvis is offline. Your text will wait here.";
const PLACEHOLDER_OFFLINE_PHONE = "Offline. Your text will wait."; // the phone's one-line box
const PHONE = matchMedia("(max-width: 719px)");
const UNREADABLE = "That picture can't be read here.";

let box = null;      // the textarea #question
let send = null;     // #send (Send or Stop)
let pick = null;     // #pick
let strip = null;    // the attached-picture strip
let thumb = null;    // its <img>
let hintRight = null;
let picture = null;  // the attached picture as a JPEG data URL, or null
let asStop = false;
let lastTouch = 0;   // when typing last told Jarvis "still here" (a private chat's time starts again)
let wasPrivate = false; // the chat on show was a private one at the last `private` event

// --- pictures --------------------------------------------------------------------------------------

// Redraw on white (transparency becomes white, not black), at most PICTURE_SIDE on the longest side, as JPEG 0.85.
// Redrawing also drops what the file carried besides the picture (such as its location).
function shrink(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      try {
        const scale = Math.min(1, PICTURE_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
        const w = Math.max(1, Math.round(img.naturalWidth * scale));
        const hgt = Math.max(1, Math.round(img.naturalHeight * scale));
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = hgt;
        const g = canvas.getContext("2d");
        g.fillStyle = "#fff";
        g.fillRect(0, 0, w, hgt);
        g.drawImage(img, 0, 0, w, hgt);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      } catch (err) {
        reject(err);
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(UNREADABLE));
    };
    img.src = url;
  });
}

function setPicture(dataUrl) {
  picture = dataUrl || null;
  strip.hidden = !picture;
  if (picture) thumb.src = picture;
  else thumb.removeAttribute("src");
  paint();
}

async function attach(file) {
  if (!file || typeof file.type !== "string" || !file.type.startsWith("image/")) return;
  try {
    setPicture(await shrink(file));
    box.focus();
  } catch {
    failed(new Error(UNREADABLE));
  }
}

function firstImage(list) {
  for (const file of list || []) if (file && file.type && file.type.startsWith("image/")) return file;
  return null;
}

function wirePictures(fileInput) {
  pick.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    fileInput.value = "";
    attach(file);
  });
  // Paste: the first image item, only while Chat is shown; a text paste is left alone.
  document.addEventListener("paste", (e) => {
    if (current() !== "chat" || !e.clipboardData) return;
    for (const item of e.clipboardData.items || []) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        e.preventDefault();
        attach(item.getAsFile());
        return;
      }
    }
  });
  // A dropped file never navigates the page; only Chat takes it.
  const isFiles = (e) => e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
  document.addEventListener("dragover", (e) => {
    if (isFiles(e)) e.preventDefault();
  });
  document.addEventListener("drop", (e) => {
    if (!isFiles(e)) return;
    e.preventDefault();
    if (current() === "chat") attach(firstImage(e.dataTransfer.files));
  });
}

// --- the box ---------------------------------------------------------------------------------------

function grow() {
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight}px`; // the CSS max-height caps it; then it scrolls
}

// An example request (or anything else) put into the box: it never sends.
export function fillQuestion(text) {
  if (!box) return;
  box.value = text;
  grow();
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
  paint();
}

export function focusQuestion() {
  if (box) box.focus();
}

function submit() {
  if (asStop) {
    askStop();
    return;
  }
  if (state.phase !== "ready") return;
  const text = box.value.trim();
  const pic = picture;
  if (!text && !pic) return;
  box.value = "";
  grow();
  setPicture(null);
  // a question written in a private chat names it: Jarvis refuses it if that chat has ended meanwhile
  const body = askBody(text, pic, state.chat);
  post("/api/ask", body).catch((err) => {
    if (!keepsDraft(body.private, state.chat, err && err.status)) {
      failed(err); // written for a private chat that has ended: it is not put back
      return;
    }
    const back = restoreAfterFailure(box.value, picture, text, pic);
    if (back.text !== null) {
      box.value = back.text;
      grow();
    }
    if (back.picture) setPicture(back.picture);
    paint();
    failed(err);
  });
}

// Typing in a private chat counts as activity, so it is not erased while a question is being written.
function touchPrivate() {
  const now = Date.now();
  if (!shouldTouch(state.chat, lastTouch, now)) return;
  lastTouch = now;
  post("/api/chats/private/touch", { id: state.chat.id }).catch((err) => {
    if (err && err.status === 409) failed(err); // the private chat has ended: said now, not only on Send
  });
}

// A private chat ended (left, ended or erased after its ten minutes): what was being written for it goes with it.
// Left in the box, it would be one Enter away from being sent into, and saved in, the ordinary chat that opened.
function dropPrivateDraft(p) {
  const ended = wasPrivate && !(p && p.on);
  wasPrivate = !!(p && p.on);
  if (!ended || !box) return;
  box.value = "";
  grow();
  setPicture(null);
}

// --- Send or Stop, the phase, the hint -------------------------------------------------------------

function paint() {
  if (!send) return;
  const ready = state.phase === "ready";
  asStop = sendMode(state, box.value, !!picture) === "stop";
  send.classList.toggle("is-stop", asStop);
  send.type = asStop ? "button" : "submit";
  send.setAttribute("aria-label", asStop ? "Stop" : "Send");
  send.title = asStop ? "Stop Jarvis (Esc)" : "Send (Enter)";
  if (send.dataset.mode !== (asStop ? "stop" : "send")) {
    send.dataset.mode = asStop ? "stop" : "send";
    send.replaceChildren(asStop ? icon("stop", "ic solid") : icon("send"));
  }
  send.disabled = !ready;
  pick.disabled = !ready;
  const offline = PHONE.matches ? PLACEHOLDER_OFFLINE_PHONE : PLACEHOLDER_OFFLINE;
  box.placeholder = state.phase === "offline" ? offline : picture ? PLACEHOLDER_PICTURE : PLACEHOLDER;
  const muted = state.controls.muted === true && state.phase !== "offline";
  hintRight.classList.toggle("attn", muted);
  if (muted) hintRight.replaceChildren("The microphone is muted. Typed questions still work.");
  else if (canStop(state)) hintRight.replaceChildren(h("kbd", { text: "Esc" }), " stops Jarvis");
  else hintRight.replaceChildren("Or say “Hey Jarvis”");
  const form = $("ask");
  if (form) form.classList.toggle("is-offline", state.phase === "offline");
}

export function mountComposer() {
  box = h("textarea", { id: "question", rows: 1, placeholder: PLACEHOLDER, "aria-label": "Ask Jarvis",
    autocomplete: "off", spellcheck: true });
  send = h("button", { type: "submit", id: "send", class: "send", "aria-label": "Send", title: "Send (Enter)" },
    icon("send"));
  pick = h("button", { type: "button", id: "pick", class: "icon-btn", "aria-label": "Send a picture",
    title: "Send a picture (or paste one)" }, icon("image"));
  const fileInput = h("input", { type: "file", id: "picture-file", accept: "image/*", hidden: true, tabindex: "-1" });
  thumb = h("img", { alt: "The picture to send" });
  const remove = h("button", { type: "button", class: "rm", "aria-label": "Remove the picture",
    title: "Remove the picture" }, icon("x"));
  strip = h("div", { class: "attached", hidden: true },
    h("div", { class: "thumb" }, thumb, remove),
    h("small", { text: "Picture added. Ask about it, or just send." }));
  hintRight = h("span", { class: "chint-r" });
  const hint = h("div", { class: "chint" },
    h("span", { class: "chint-l" }, h("kbd", { text: "Enter" }), " to send · ", h("kbd", { text: "Shift" }), "+",
      h("kbd", { text: "Enter" }), " for a new line"),
    h("span", { class: "cost-mini chint-cost", "data-cost": "" }),
    hintRight);
  const form = h("form", { id: "ask", class: "composer", autocomplete: "off", noValidate: true },
    h("div", { class: "composer-in" },
      h("div", { class: "cbox" }, strip, h("div", { class: "cbox-row" }, pick, fileInput, box, send)),
      hint));

  remove.addEventListener("click", () => {
    setPicture(null);
    box.focus();
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    submit();
  });
  send.addEventListener("click", (e) => {
    if (!asStop) return; // a submit button: the form's submit handles Send
    e.preventDefault();
    submit();
  });
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    if (!asStop) submit(); // Enter never stops Jarvis; Escape does
  });
  box.addEventListener("input", () => {
    grow();
    paint();
    touchPrivate();
  });
  wirePictures(fileInput);
  holdsInput(() => box.value.trim() !== "" || picture !== null);
  for (const topic of ["phase", "state", "controls"]) on(topic, paint);
  on("private", (_, p) => dropPrivateDraft(p));
  PHONE.addEventListener("change", paint);
  paint();
  return form;
}
