// The list of saved talks: open one, delete one, delete all.
import { talks } from "../shared/browser-storage.js";

const $ = (id) => document.getElementById(id);

/** `open(talk)` continues a talk; `removed(id)` runs after a delete, with no id when all are gone. */
export function initPastTalks({ open: openTalk, removed }) {
  async function list() {
    const all = await talks.all().catch(() => []);
    $("past-empty").hidden = all.length > 0;
    $("past-clear").hidden = !all.length;
    $("past-clear").textContent = "Delete all talks";
    delete $("past-clear").dataset.sure;
    $("past").replaceChildren(...all.map(row));
  }

  function row(talk) {
    const item = document.createElement("li");
    const open = Object.assign(document.createElement("button"), { type: "button", className: "open" });
    const when = new Date(talk.updated).toLocaleString([], { dateStyle: "long", timeStyle: "short" });
    open.append(
      Object.assign(document.createElement("b"), { textContent: talk.title, dir: "auto" }),
      Object.assign(document.createElement("span"), { textContent: when }));
    open.addEventListener("click", () => openTalk(talk));
    const remove = Object.assign(document.createElement("button"), { type: "button", className: "text", textContent: "Delete" });
    remove.setAttribute("aria-label", `Delete talk: ${talk.title}`);
    remove.addEventListener("click", async () => {
      removed(talk.id);
      await talks.remove(talk.id);
      await list();
      $("new-talk").focus();
    });
    item.append(open, remove);
    return item;
  }

  $("past-clear").addEventListener("click", async ({ currentTarget: button }) => {
    if (!button.dataset.sure) {
      button.dataset.sure = "1";
      button.textContent = "Really delete all? Press again";
      return;
    }
    removed();
    await talks.clear();
    list();
  });
  return { list };
}
