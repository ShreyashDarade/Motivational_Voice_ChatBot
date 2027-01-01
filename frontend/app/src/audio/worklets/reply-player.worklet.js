// Plays replies from one queue, so an interruption silences them at once and we know exactly how
// much was heard.
const CUSHION = sampleRate * 0.08; // wait for 80 ms before starting, to ride out network jitter

class Player extends AudioWorkletProcessor {
  constructor() {
    super();
    this.queue = [];
    this.at = 0;
    this.waiting = 0; // samples queued
    this.heard = 0; // samples of the current reply already played
    this.seq = null;
    this.playing = false;
    this.idle = 0;
    this.report = 0;
    this.port.onmessage = ({ data }) => {
      if (data.flush) {
        const active = this.playing || this.waiting > 0;
        this.queue = [];
        this.at = this.waiting = 0;
        this.port.postMessage({ flushed: true, heardMs: active ? Math.round((this.heard / sampleRate) * 1000) : null });
        this.setPlaying(false);
        return;
      }
      const pcm = new Int16Array(data.pcm);
      this.queue.push({ pcm, seq: data.seq });
      this.waiting += pcm.length;
      this.idle = 0;
    };
  }
  setPlaying(playing) {
    if (playing !== this.playing) this.port.postMessage({ playing: (this.playing = playing) });
  }
  process(_, [[out]]) {
    if (!this.playing && this.waiting > 0) {
      this.idle += out.length;
      if (this.waiting >= CUSHION || this.idle >= CUSHION * 2) this.setPlaying(true);
    }
    if (!this.playing) return true;
    if (++this.report % 12 === 0) this.port.postMessage({ seq: this.seq, heardMs: (this.heard / sampleRate) * 1000 });
    for (let i = 0; i < out.length; i++) {
      const chunk = this.queue[0];
      if (!chunk) {
        this.idle = 0;
        this.setPlaying(false);
        break;
      }
      if (chunk.seq !== this.seq) {
        this.seq = chunk.seq;
        this.heard = 0;
      }
      out[i] = chunk.pcm[this.at++] / 32768;
      this.heard++;
      this.waiting--;
      if (this.at === chunk.pcm.length) {
        this.queue.shift();
        this.at = 0;
      }
    }
    return true;
  }
}
registerProcessor("player", Player);
