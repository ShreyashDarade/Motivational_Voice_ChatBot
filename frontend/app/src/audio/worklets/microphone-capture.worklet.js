// Microphone to 16-bit PCM at the rate the provider asked for. Averages the samples that fall in
// each output step, carrying the remainder between blocks so there are no seams.
class Capture extends AudioWorkletProcessor {
  constructor({ processorOptions }) {
    super();
    this.step = sampleRate / processorOptions.rate;
    this.out = new Int16Array(Math.round(processorOptions.rate * 0.04)); // 40 ms
    this.n = 0;
    this.sum = 0;
    this.weight = 0;
    this.energy = 0;
  }
  process([[input]]) {
    if (!input) return true;
    for (const sample of input) {
      let left = 1; // how much of this input sample is still unspent
      while (this.weight + left >= this.step) {
        const take = this.step - this.weight;
        this.emit((this.sum + sample * take) / this.step);
        left -= take;
        this.sum = 0;
        this.weight = 0;
      }
      this.sum += sample * left;
      this.weight += left;
    }
    return true;
  }
  emit(value) {
    const s = Math.max(-1, Math.min(1, value));
    this.out[this.n++] = s * 32767;
    this.energy += s * s;
    if (this.n < this.out.length) return;
    const level = Math.sqrt(this.energy / this.n);
    const pcm = this.out.buffer;
    this.port.postMessage({ pcm, level }, [pcm]);
    this.out = new Int16Array(this.n);
    this.n = 0;
    this.energy = 0;
  }
}
registerProcessor("capture", Capture);
