// One voice call. Survives a dropped connection or a server restart: it reconnects to whichever
// server answers and hands over the conversation so far.
import { Microphone } from "../audio/microphone.js";
import { Speaker } from "../audio/speaker.js";

const RETRY_MS = [300, 1000, 2000, 4000, 8000];
const SPEECH = 0.02; // microphone level that counts as talking

export class VoiceCall {
  // `on` receives: state, transcript, interrupted, support, error, done
  constructor({ config, history, on, preview = false }) {
    Object.assign(this, { config, history, on, preview, outputRate: 24000 });
    this.epoch = 0;
    this.retries = 0;
    this.handle = null;
    this.ended = false;
    this.spokeAt = null;
    this.unsent = [];
    this.sentMs = {}; // sound received for each reply
  }

  async start() {
    this.setState("connecting");
    if (!this.preview) this.mic = await Microphone.open();
    if (this.ended) return this.release();
    this.connect();
  }

  connect() {
    this.epoch++;
    this.expiring = false;
    this.open = false;
    const socket = (this.socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/live`));
    socket.binaryType = "arraybuffer";
    socket.onopen = () => this.send({
      type: "start", ...this.config, preview: this.preview,
      history: this.preview ? [] : this.history(), ...(this.handle && { resume: this.handle }),
    });
    socket.onmessage = ({ data }) => {
      if (socket !== this.socket) return;
      if (data instanceof ArrayBuffer) this.play(data);
      else this.handleEvent(JSON.parse(data));
    };
    socket.onclose = () => socket === this.socket && this.dropped();
  }

  async handleEvent(event) {
    switch (event.type) {
      case "ready": return this.ready(event);
      case "reply": this.seq = event.seq; return this.measure();
      case "transcript": return this.on.transcript?.({ ...event, epoch: this.epoch });
      case "interrupted": return this.silence();
      case "retract":
        if (this.seq === event.seq) this.silence();
        return this.on.retract?.({ seq: event.seq, epoch: this.epoch });
      case "resume": this.handle = event.handle; return;
      case "support": return this.on.support?.();
      case "turn_end":
        this.turnOver = true;
        this.retries = 0;
        this.on.turnEnd?.();
        return this.settle();
      case "expiring": this.expiring = true; return this.settle();
      case "error":
        if (this.handle) { this.handle = null; return; } // a stale handle: onclose retries with the history instead
        if (event.retryable && this.connected && this.retries < RETRY_MS.length) return;
        this.ended = true;
        this.on.error?.(event);
        return this.release();
    }
  }

  async ready({ inputRate, outputRate }) {
    const { epoch } = this;
    this.outputRate = outputRate;
    if (!this.speaker) {
      const speaker = await Speaker.open(outputRate);
      if (this.ended) return speaker.close();
      this.speaker = speaker;
      speaker.onPlaying = (playing) => { if (playing) this.setState("speaking"); else this.settle(); };
      speaker.onProgress = (key, ms) => this.on.heard?.({ key, part: Math.min(1, ms / (this.sentMs[key] || Infinity)) });
      speaker.onFlushed = (ms) => {
        if (ms === null) return;
        this.send({ type: "heard", ms });
        this.on.interrupted?.();
      };
      for (const [pcm, seq] of this.early ?? []) speaker.play(pcm, seq);
      this.early = null;
      this.on.audio?.(this.mic?.analyser ?? null, speaker.analyser);
    }
    this.connected = this.open = true;
    for (const text of this.unsent.splice(0)) this.send({ type: "text", text });
    await this.mic?.capture(inputRate, (pcm, level) => {
      if (epoch !== this.epoch) return;
      if (level > SPEECH && !this.speaker.playing) this.spokeAt = performance.now();
      if (this.socket.readyState === WebSocket.OPEN) this.socket.send(pcm);
    });
    if (!this.speaker.playing && !this.ended) this.setState("listening");
  }

  play(pcm) {
    this.turnOver = false;
    const seq = `${this.epoch}:${this.seq}`;
    if (seq === this.silenced) return; // sound already on its way when the reply was stopped
    this.sentMs[seq] = (this.sentMs[seq] ?? 0) + pcm.byteLength / 2 / this.outputRate * 1000;
    if (this.speaker) this.speaker.play(pcm, seq);
    else (this.early ??= []).push([pcm, seq]);
  }

  // From the last moment you were talking to the first sound of the answer.
  measure() {
    if (this.spokeAt === null) return;
    const ms = Math.round(performance.now() - this.spokeAt);
    this.spokeAt = null;
    if (ms > 100 && ms < 15000) this.send({ type: "latency", ms });
  }

  settle() {
    if (this.ended || this.speaker?.playing || !this.connected) return;
    if (this.preview && this.turnOver) return this.end();
    if (this.expiring && this.turnOver !== false) return this.socket.close();
    if (this.state === "speaking" || this.state === "connecting") this.setState("listening");
  }

  dropped() {
    if (this.ended) return;
    if (this.preview || !this.connected || this.retries >= RETRY_MS.length) {
      this.ended = true;
      this.on.error?.({ message: "The connection was lost. Check your internet, then start again." });
      return this.release();
    }
    this.open = false;
    this.setState("reconnecting");
    this.timer = setTimeout(() => this.connect(), RETRY_MS[this.retries++]);
  }

  silence() {
    this.silenced = `${this.epoch}:${this.seq}`;
    this.speaker?.flush(); // the speaker answers with how much was heard
  }
  say(text) {
    this.silence();
    if (this.open) this.send({ type: "text", text });
    else this.unsent.push(text); // sent when the line is back
  }
  stopReply() {
    this.silence();
    this.send({ type: "stop" });
  }
  set muted(muted) { if (this.mic) this.mic.muted = muted; }

  end() {
    this.ended = true;
    this.send({ type: "end" });
    this.release();
  }
  release() {
    clearTimeout(this.timer);
    this.socket?.close();
    this.mic?.close();
    this.speaker?.close();
    this.on.audio?.(null, null);
    this.setState("ended");
  }
  send(message) { if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message)); }
  setState(state) {
    if (this.state === state) return;
    this.state = state;
    this.on.state?.(state);
  }
}
