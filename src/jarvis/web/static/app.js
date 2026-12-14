// The page's entry module: the core, the seven views (in rail order), then boot().
import { buildMiniReactor, buildReactor, startReactor } from "./js/reactor.js";
import { startShell } from "./js/shell.js";
import { mountAll } from "./js/views.js";
import { startRouter } from "./js/router.js";
import { connect } from "./js/connection.js";
import { startPc } from "./js/pc.js";
import "./js/views/chat.js";
import "./js/views/projects.js";
import "./js/views/notes.js";
import "./js/views/reminders.js";
import "./js/views/memory.js";
import "./js/views/tools.js";
import "./js/views/settings.js";

function boot() {
  startPc(); // the window token (#pc=...) is taken before anything reads the address
  buildReactor(document.getElementById("reactor"));
  for (const mini of document.querySelectorAll("svg.mini-rx")) buildMiniReactor(mini);
  startReactor();
  startShell();
  mountAll();
  startRouter();
  connect();
}

boot();
