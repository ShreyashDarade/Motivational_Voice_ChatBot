// The line being spoken: each word springs in as it is heard, and the newest ones ride the loudness of the voice.
const still = matchMedia("(prefers-reduced-motion: reduce)");
const TAIL = 9; // words the sound travels back through

export class SpokenWords {
  constructor(element) {
    this.element = element;
    this.words = [];
    this.text = "";
  }
  /** Shows `text` with the first `lit` characters heard. */
  show(text, lit = text.length) {
    if (text !== this.text) this.write(text);
    this.words.forEach((word) => word.node.classList.toggle("lit", word.from < lit));
  }
  write(text) {
    const parts = [...text.matchAll(/\S+/g)];
    let same = 0; // keep the words that haven't changed, so they don't spring in again
    while (same < this.words.length && same < parts.length && this.words[same].node.textContent === parts[same][0]) same++;
    for (const word of this.words.splice(same)) { word.space?.remove(); word.node.remove(); }
    for (const part of parts.slice(same)) {
      const space = this.words.length ? document.createTextNode(" ") : null;
      const node = Object.assign(document.createElement("span"), { className: "word", textContent: part[0] });
      if (space) this.element.append(space);
      this.element.append(node);
      this.words.push({ node, space, from: part.index });
    }
    this.text = text;
  }
  /** Where the voice is: the first word not yet heard, or the last one. */
  get edge() { return (this.words.find((w) => !w.node.classList.contains("lit")) ?? this.words.at(-1))?.node; }

  ride(past) {
    if (still.matches) return;
    const lit = this.words.filter((w) => w.node.classList.contains("lit")).slice(-TAIL).reverse();
    for (const word of this.riding ?? []) if (!lit.includes(word)) word.node.style.translate = "";
    lit.forEach((word, i) => { word.node.style.translate = `0 ${(-(past[i * 4] ?? 0) * (1 - i / TAIL) * 0.2).toFixed(3)}em`; });
    this.riding = lit;
  }
}
