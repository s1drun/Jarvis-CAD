// Pop-up menus with full keyboard support. One menu at a time; a closed menu is removed from the DOM.
import { $, h, icon } from "./dom.js";
import { on } from "./store.js";

let open = null; // { menu, button, cleanup }
let wired = false;

function wire() {
  if (wired) return;
  wired = true;
  on("route", () => closeMenu(false));
}

function closeMenu(focusButton) {
  if (!open) return;
  const { menu, button, cleanup } = open;
  open = null;
  cleanup();
  menu.remove();
  button.setAttribute("aria-expanded", "false");
  if (focusButton) button.focus();
}

const enabled = (menu) => [...menu.querySelectorAll('[role="menuitem"]')].filter((b) => !b.disabled);

function place(menu, button) {
  const r = button.getBoundingClientRect();
  const width = menu.offsetWidth, height = menu.offsetHeight;
  let top = r.bottom + 6;
  if (top + height > window.innerHeight - 8) top = Math.max(8, r.top - height - 6);
  const left = Math.min(Math.max(8, r.right - width), Math.max(8, window.innerWidth - width - 8));
  menu.style.top = `${Math.round(top)}px`;
  menu.style.left = `${Math.round(left)}px`;
}

export function openMenu(button, items, where = "first") {
  wire();
  closeMenu(false);
  const list = typeof items === "function" ? items() : items;
  const menu = h("div", { role: "menu", class: "menu", "aria-label": button.getAttribute("aria-label") || "" });
  for (const item of list) {
    if (item === "divider") {
      menu.append(h("div", { role: "separator", class: "menu-sep" }));
      continue;
    }
    const entry = h("button", { type: "button", role: "menuitem", tabindex: "-1",
      class: item.danger ? "danger" : "", disabled: !!item.disabled },
    item.icon ? icon(item.icon) : null, h("span", { text: item.label }));
    entry.dataset.label = String(item.label).toLocaleLowerCase();
    entry.addEventListener("click", () => {
      closeMenu(true);
      item.run();
    });
    menu.append(entry);
  }
  $("menus").append(menu);
  place(menu, button);
  button.setAttribute("aria-expanded", "true");

  const onKey = (e) => {
    const entries = enabled(menu);
    if (!entries.length) return;
    const at = entries.indexOf(document.activeElement);
    const move = (i) => entries[(i + entries.length) % entries.length].focus();
    if (e.key === "ArrowDown") move(at + 1);
    else if (e.key === "ArrowUp") move(at < 0 ? entries.length - 1 : at - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(entries.length - 1);
    else if (e.key === "Escape" || e.key === "Tab") closeMenu(true);
    else if (e.key === "Enter" || e.key === " ") {
      if (at >= 0) entries[at].click();
    } else if (e.key.length === 1 && /\S/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const letter = e.key.toLocaleLowerCase();
      for (let step = 1; step <= entries.length; step++) {
        const candidate = entries[(at + step) % entries.length];
        if (candidate.dataset.label.startsWith(letter)) {
          candidate.focus();
          break;
        }
      }
    } else return;
    e.preventDefault(); // nothing else acts on a key the menu used (Escape included)
    e.stopPropagation();
  };
  const onPointer = (e) => {
    if (!menu.contains(e.target) && !button.contains(e.target)) closeMenu(false);
  };
  const onResize = () => closeMenu(false);
  menu.addEventListener("keydown", onKey);
  document.addEventListener("pointerdown", onPointer, true);
  window.addEventListener("resize", onResize);
  open = {
    menu, button,
    cleanup: () => {
      document.removeEventListener("pointerdown", onPointer, true);
      window.removeEventListener("resize", onResize);
    },
  };
  const entries = enabled(menu);
  if (entries.length) entries[where === "last" ? entries.length - 1 : 0].focus();
}

export function menuButton(label, items, { icon: iconName = "more" } = {}) {
  const button = h("button", { type: "button", class: "icon-btn", "aria-label": label, title: label,
    "aria-haspopup": "menu", "aria-expanded": "false" }, icon(iconName));
  button.addEventListener("click", () => {
    if (open && open.button === button) closeMenu(true);
    else openMenu(button, items, "first"); // Enter and Space arrive here as a click
  });
  button.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      openMenu(button, items, e.key === "ArrowUp" ? "last" : "first");
    }
  });
  return button;
}
