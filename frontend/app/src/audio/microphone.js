// Runs at the device's own rate; the worklet converts to the rate the provider asked for.
import { levelAnalyser } from "./level-analyser.js";

export class Microphone {
  static async open() {
    if (!navigator.mediaDevices?.getUserMedia) throw new MicError("This browser can't use a microphone here. Open the page over https, or type instead.");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      return new Microphone(stream);
    } catch (error) {
      throw new MicError(
        error.name === "NotAllowedError" ? "The microphone is blocked. Allow it in your browser's site settings, or type instead."
        : error.name === "NotFoundError" ? "No microphone was found. Connect one, or type instead."
        : "The microphone couldn't start. Close other apps that are using it, then try again.");
    }
  }
  constructor(stream) {
    this.stream = stream;
    this.context = new AudioContext({ latencyHint: "interactive" });
    this.source = this.context.createMediaStreamSource(stream);
    this.analyser = levelAnalyser(this.context);
    this.source.connect(this.analyser);
  }
  async capture(rate, onChunk) {
    this.node?.disconnect();
    await this.context.audioWorklet.addModule(new URL("./worklets/microphone-capture.worklet.js", import.meta.url));
    await this.context.resume();
    this.node = new AudioWorkletNode(this.context, "capture", { numberOfOutputs: 0, processorOptions: { rate } });
    this.node.port.onmessage = ({ data }) => onChunk(data.pcm, data.level);
    this.source.connect(this.node);
  }
  set muted(muted) {
    for (const track of this.stream.getTracks()) track.enabled = !muted; // silence still flows, which keeps the line open
  }
  close() {
    for (const track of this.stream.getTracks()) track.stop(); // turns the browser's recording light off
    this.context.close();
  }
}

export class MicError extends Error {}
