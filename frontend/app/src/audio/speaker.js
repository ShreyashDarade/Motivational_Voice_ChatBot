// Runs at the provider's rate, so the browser resamples one continuous stream and chunks have no seams.
import { levelAnalyser } from "./level-analyser.js";

export class Speaker {
  static async open(rate) {
    const speaker = new Speaker(rate);
    await speaker.context.audioWorklet.addModule(new URL("./worklets/reply-player.worklet.js", import.meta.url));
    await speaker.context.resume();
    speaker.node = new AudioWorkletNode(speaker.context, "player", { numberOfInputs: 0, outputChannelCount: [1] });
    speaker.node.connect(speaker.analyser);
    speaker.analyser.connect(speaker.context.destination);
    speaker.node.port.onmessage = ({ data }) => {
      if (data.flushed) speaker.onFlushed?.(data.heardMs);
      else if ("seq" in data) speaker.onProgress?.(data.seq, data.heardMs);
      else {
        speaker.playing = data.playing;
        speaker.onPlaying?.(data.playing);
      }
    };
    return speaker;
  }
  constructor(rate) {
    this.context = new AudioContext({ sampleRate: rate, latencyHint: "interactive" });
    this.analyser = levelAnalyser(this.context);
    this.playing = false;
  }
  play(pcm, seq) { this.node.port.postMessage({ pcm, seq }, [pcm]); }
  flush() { this.node.port.postMessage({ flush: true }); }
  close() { this.context.close(); }
}
