// Lets one element feel how loud the voices are, through the CSS variable --level (0 to 1).
export class VoiceLevel {
  constructor(element) {
    this.element = element;
    this.sources = { you: null, them: null };
    this.now = this.you = this.them = 0;
    this.past = []; // newest first
  }
  listen(who, analyser) {
    this.sources[who] = analyser;
    if (analyser && !this.running) {
      this.running = true;
      requestAnimationFrame(() => this.tick());
    }
  }
  tick() {
    const { you, them } = this.sources, live = Boolean(you || them);
    this.you = you ? this.measure(you) : 0;
    this.them = them ? this.measure(them) : 0;
    this.now = Math.max(this.you, this.them);
    this.past.unshift(this.them);
    this.past.length = Math.min(this.past.length, 60);
    this.element.style.setProperty("--level", this.now.toFixed(2));
    this.onFrame?.(this.past);
    if (live) requestAnimationFrame(() => this.tick());
    else this.running = false;
  }
  measure(analyser) {
    const samples = (this.samples ??= new Float32Array(512));
    analyser.getFloatTimeDomainData(samples);
    let sum = 0;
    for (const s of samples) sum += s * s;
    return Math.min(1, Math.sqrt(sum / samples.length) * 5);
  }
}
