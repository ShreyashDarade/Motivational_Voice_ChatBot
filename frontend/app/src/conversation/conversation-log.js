// The turns of one talk, in order, on screen and in storage. Speech and typing share it.
// On screen they are lines of large text; the one being spoken lights up as it is heard.
import { LiveType } from "/shared/motion/live-type.js";
import { SpokenWords } from "/shared/motion/spoken-words.js";
import { talks } from "../shared/browser-storage.js";

const $ = (id) => document.getElementById(id);
const LONG = 110; // characters before a line steps down a size
const fresh = () => ({ id: crypto.randomUUID(), started: Date.now(), updated: Date.now(), turns: [] });
const element = (tag, className, textContent = "") => Object.assign(document.createElement(tag), { className, textContent });

export class ConversationLog {
  constructor() {
    this.log = $("log");
    this.nodes = new Map();
    this.part = new Map(); // how much of each spoken turn has been heard, 0 to 1
    // Scrolling back to read lights every line; the next words dim them again.
    for (const type of ["wheel", "touchmove", "keydown"]) this.log.addEventListener(type, () => this.log.classList.add("reading"), { passive: true });
    this.open();
  }
  get turns() { return this.talk.turns; }
  /** What a provider needs to know: roles and words. */
  history() { return this.turns.filter((t) => t.text.trim()).map(({ role, text }) => ({ role, text: text.trim() })); }

  open(talk) {
    this.talk = talk ?? fresh();
    this.part.clear();
    this.render();
    this.log.classList.toggle("reading", Boolean(talk));
  }

  add(role, text = "") {
    const turn = { role, text };
    this.turns.push(turn);
    this.show(turn);
    return turn;
  }

  /** A spoken turn. What you said can arrive after the reply has begun, so its number decides its place. */
  transcript({ role, seq, epoch, text, final }) {
    let turn = this.turns.find((t) => t.epoch === epoch && t.seq === seq);
    if (!turn) {
      turn = { role, text: "", epoch, seq };
      if (role === "assistant") this.part.set(turn, 0);
      const after = this.turns.findIndex((t) => t.epoch === epoch && t.seq > seq);
      if (after < 0) this.turns.push(turn);
      else this.turns.splice(after, 0, turn);
    }
    turn.text = final ? text : turn.text + text;
    this.show(turn);
  }

  /** `part` of the reply's sound has been played. */
  heard({ key, part }) {
    const turn = this.turns.findLast((t) => `${t.epoch}:${t.seq}` === key);
    if (!turn || !this.part.has(turn) || turn.cut) return;
    this.part.set(turn, Math.max(part, this.part.get(turn)));
    this.show(turn);
  }
  /** Nothing is being spoken: light whatever is left. */
  settle() {
    for (const turn of [...this.part.keys()]) {
      this.part.delete(turn);
      if (this.turns.includes(turn)) this.show(turn);
    }
  }

  retract({ seq, epoch }) {
    const turn = this.turns.find((t) => t.epoch === epoch && t.seq === seq);
    if (turn?.role === "assistant") this.drop(turn);
  }

  /** The last reply stopped early. */
  cut() {
    const turn = this.turns.findLast((t) => t.role === "assistant");
    if (turn && !turn.cut) { turn.cut = true; this.show(turn); }
  }

  drop(turn) {
    this.turns.splice(this.turns.indexOf(turn), 1);
    this.nodes.get(turn)?.root.remove();
    this.nodes.delete(turn);
    this.part.delete(turn);
    if (!this.turns.length) this.render();
  }

  show(turn) {
    let node = this.nodes.get(turn);
    if (!node) {
      if (!this.nodes.size) { this.log.replaceChildren(); this.log.classList.remove("empty"); }
      node = { root: element("p"), said: element("span", ""), cut: element("span", "cut", "Stopped here") };
      node.words = new SpokenWords(node.said);
      node.root.dir = "auto";
      node.root.append(element("span", "sr", turn.role === "user" ? "You: " : "Companion: "), node.said, node.cut);
      const next = this.turns[this.turns.indexOf(turn) + 1];
      this.log.insertBefore(node.root, this.nodes.get(next)?.root ?? null);
      this.nodes.set(turn, node);
      this.log.classList.remove("reading");
    }
    const text = turn.text.trim();
    node.words.show(text, this.part.has(turn) ? Math.round(text.length * this.part.get(turn)) : text.length);
    node.cut.hidden = !turn.cut;
    node.root.className = `line ${turn.role}${text ? "" : " wait"}${text.length > LONG ? " long" : ""}`;
    const last = this.turns.at(-1);
    for (const [t, n] of this.nodes) {
      n.root.classList.toggle("now", t === last || (last.role === "assistant" && !last.text && t === this.turns.at(-2)));
      n.root.classList.toggle("far", this.turns.indexOf(t) < this.turns.length - 3);
    }
    this.follow(node);
  }

  /** Keep the words being spoken a little above the middle. */
  follow(node) {
    if (this.log.classList.contains("reading")) return;
    const edge = node.cut.hidden ? node.words.edge ?? node.root : node.cut;
    const y = edge.getBoundingClientRect().bottom - this.log.getBoundingClientRect().top + this.log.scrollTop;
    if (y === this.y) return;
    this.y = y;
    this.log.scrollTo({ top: y - this.log.clientHeight * 0.52, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  render() {
    this.nodes.clear();
    this.log.replaceChildren();
    this.log.classList.toggle("empty", !this.turns.length);
    for (const turn of this.turns) this.show(turn);
    if (!this.turns.length) {
      const question = element("h1", "", "What are you facing today?");
      question.setAttribute("aria-hidden", "true"); // the page already has its heading
      this.log.append(question, element("p", "note", "Say it or type it, in the language you think in."));
      this.question = new LiveType(question);
    }
  }

  /** Called every frame of a call with how loud the companion has just been. */
  ride(past) {
    const turn = this.turns.at(-1);
    if (turn?.role === "assistant") this.nodes.get(turn)?.words.ride(past);
  }

  async save() {
    const said = this.turns.filter((t) => t.role === "user" && t.text.trim()).map((t) => t.text.trim());
    if (!said.length) return;
    this.talk.title = (said.find((text) => text.length > 24) ?? said[0]).slice(0, 90); // skips "English, please"
    this.talk.updated = Date.now();
    await talks.save(structuredClone(this.talk)).catch(() => {}); // private windows may refuse; the talk still works
  }
}
