// The error line and the "talk to a person" panel.
const $ = (id) => document.getElementById(id);

export function notify(text) {
  $("notice-text").textContent = text;
  $("notice").hidden = !text;
}

export function help(open) {
  $("help").hidden = !open;
  for (const button of document.querySelectorAll("[data-help]")) button.setAttribute("aria-expanded", open);
  if (open) $("help").scrollIntoView({ block: "nearest" });
}

$("notice-close").addEventListener("click", () => notify(""));
let opener = null;
for (const button of document.querySelectorAll("[data-help]")) {
  button.addEventListener("click", () => { opener = button; help($("help").hidden); });
}
$("help-close").addEventListener("click", () => { help(false); opener?.focus(); });
