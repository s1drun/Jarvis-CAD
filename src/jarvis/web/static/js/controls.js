// Mute, Pause and Stop: under the rail's mini reactor ("rail") and in the phone header ("compact"), on every view.
// The pressed state follows only the `controls` event; the POST's answer is never used to draw.
import { busy, h, icon } from "./dom.js";
import { failed, post } from "./api.js";
import { canStop, emit, on, state } from "./store.js";

const TOGGLES = {
  muted: { off: ["mic", "Mute"], on: ["mic-off", "Unmute"] },
  paused: { off: ["pause", "Pause"], on: ["play", "Resume"] },
};

// Every Stop on the page (the rail, the phone header, the Send button, Escape) comes here; "stopping" lets the
// chat leave a "Stopped." line under a question that got no reply.
export function askStop() {
  emit("stopping");
  post("/api/stop").catch(failed);
}

export function mountControls(host, variant) {
  if (!host) return;
  const toggles = {};
  for (const flag of Object.keys(TOGGLES)) {
    const button = h("button", { type: "button", class: `qc qc-${flag}`, "aria-pressed": "false" }, icon("mic"));
    button.addEventListener("click", () => {
      busy(button, () => post("/api/controls", { [flag]: !state.controls[flag] })).catch(failed).finally(paint);
    });
    toggles[flag] = button;
  }
  const stopButton = h("button", { type: "button", class: "qc-stop", "aria-label": "Stop", title: "Stop Jarvis (Esc)" },
    icon("stop", "ic solid"), h("span", { text: "Stop" }));
  stopButton.addEventListener("click", askStop);
  // The rail keeps Stop's slot, so the nav under it never moves; the button itself exists only while it can act.
  const stopSlot = h("div", { class: "qc-stop-slot" });
  host.classList.add(`qctl-${variant}`);
  if (variant === "compact") host.append(stopSlot, toggles.muted, toggles.paused);
  else host.append(toggles.muted, toggles.paused, stopSlot);

  function paint() {
    const known = state.controls.known;
    const why = state.phase === "offline" ? "Jarvis is offline" : "Connecting…";
    for (const [flag, button] of Object.entries(toggles)) {
      const pressed = state.controls[flag] === true;
      const [name, label] = TOGGLES[flag][pressed ? "on" : "off"];
      button.setAttribute("aria-pressed", String(pressed));
      button.setAttribute("aria-label", label);
      button.title = known ? label : why;
      button.querySelector("use").setAttribute("href", `#i-${name}`);
      if (button.getAttribute("aria-busy") !== "true") button.disabled = !known;
    }
    const live = canStop(state);
    if (live && !stopButton.isConnected) stopSlot.append(stopButton);
    if (!live && stopButton.isConnected) stopButton.remove();
  }
  for (const topic of ["controls", "phase", "state"]) on(topic, paint);
  paint();
}
