// Headlines whose letters answer the pointer, and names whose letters answer a voice.
// Each letter is a small spring on the typeface's own weight and width, so it swells rather than stretches.
const still = matchMedia("(prefers-reduced-motion: reduce)");
const pointer = { x: -9999, y: -9999, seen: 0 };
const live = new Set();
let running = false;

addEventListener("pointermove", (e) => { Object.assign(pointer, { x: e.clientX, y: e.clientY, seen: performance.now() }); wake(); }, { passive: true });
document.documentElement.addEventListener("pointerleave", () => { pointer.x = pointer.y = -9999; wake(); });
addEventListener("pointerup", (e) => { if (e.pointerType !== "mouse") { pointer.x = pointer.y = -9999; wake(); } });

function wake() {
  if (running || still.matches) return;
  running = true;
  requestAnimationFrame(frame);
}
function frame() {
  let busy = false;
  for (const type of live) {
    if (!type.element.isConnected) live.delete(type);
    else if (type.step()) busy = true;
  }
  running = busy;
  if (busy) requestAnimationFrame(frame);
}

export class LiveType {
  /** `rest` is the weight letters return to. `sound()` gives a loudness from 0 to 1, when there is one. */
  constructor(element, { rest = 600, reach = 170, sound = null } = {}) {
    Object.assign(this, { element, rest, reach, sound, text: element.textContent, past: [] });
    this.set(this.text);
    live.add(this);
    // The room around it, not its own width: that changes with every swell.
    const room = element.parentElement;
    new ResizeObserver(() => { if (room.clientWidth !== this.width) this.set(this.text); }).observe(room);
  }

  /** Letters change width as they swell, so lines are fixed first: a word must never jump to the next one. */
  set(text) {
    const { element } = this;
    this.text = text;
    this.width = element.parentElement.clientWidth;
    const words = text.trim().split(/\s+/).map((word) => Object.assign(document.createElement("span"), { textContent: word }));
    element.replaceChildren(...words.flatMap((word, i) => (i ? [" ", word] : [word])));
    const lines = [];
    for (const word of words) {
      if (lines.at(-1)?.top !== word.offsetTop) lines.push({ top: word.offsetTop, words: [] });
      lines.at(-1).words.push(word.textContent);
    }
    const spoken = Object.assign(document.createElement("span"), { className: "sr", textContent: text });
    const drawn = Object.assign(document.createElement("span"), { className: "drawn" });
    drawn.setAttribute("aria-hidden", "true");
    this.letters = [];
    for (const line of lines) {
      const row = Object.assign(document.createElement("span"), { className: "drawn__line" });
      for (const character of line.words.join(" ")) {
        const letter = Object.assign(document.createElement("span"), { textContent: character });
        row.append(letter);
        this.letters.push({ node: letter, at: 0, speed: 0 });
      }
      drawn.append(row);
    }
    element.replaceChildren(spoken, drawn);
  }

  step() {
    if (!this.element.offsetParent) return false;
    const box = this.element.getBoundingClientRect();
    const near = pointer.x > box.left - this.reach && pointer.x < box.right + this.reach && pointer.y > box.top - this.reach && pointer.y < box.bottom + this.reach;
    const loud = this.sound?.() ?? 0;
    if (this.sound) { this.past.unshift(loud); this.past.length = Math.min(this.past.length, 90); }
    let moving = near || Boolean(this.sound);
    // Read every position, then write, so the page is laid out once a frame.
    const places = near ? this.letters.map(({ node }) => { const r = node.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }) : null;
    this.letters.forEach((letter, i) => {
      let goal = 0;
      if (places) {
        const distance = Math.hypot(pointer.x - places[i][0], (pointer.y - places[i][1]) * 1.25);
        goal = Math.max(0, 1 - distance / this.reach) ** 1.6;
      }
      goal = Math.max(goal, this.past[i * 3] ?? 0); // sound travels along the word
      letter.speed = (letter.speed + (goal - letter.at) * 0.16) * 0.74;
      letter.at += letter.speed;
      if (Math.abs(letter.speed) > 0.001 || Math.abs(goal - letter.at) > 0.002) moving = true;
      const at = Math.max(-0.1, Math.min(1.1, letter.at));
      letter.node.style.fontVariationSettings = Math.abs(at) < 0.004 ? "" : `"wght" ${Math.round(this.rest + at * (900 - this.rest))}, "wdth" ${Math.round(100 + at * 25)}`;
    });
    return moving;
  }

  hear(sound) { this.sound = sound; if (!sound) this.past = []; wake(); }
}
