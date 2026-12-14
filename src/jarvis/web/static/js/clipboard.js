// Copying text: the Clipboard API where the page is a secure context, else a hidden textarea and execCommand.

function copyByCommand(text) {
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.className = "vh";
  document.body.append(area);
  const had = document.activeElement;
  area.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  area.remove();
  if (had && had.focus) had.focus({ preventScroll: true });
  return ok;
}

export async function copyText(text) {
  if (window.isSecureContext && navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // falls through to the older way
    }
  }
  return copyByCommand(text);
}
