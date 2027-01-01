// A small line in the call bar that draws your own voice, so you can see you are being heard.
const POINTS = 46;

export class VoiceTrace {
  constructor(canvas) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    this.past = new Float32Array(POINTS);
  }
  draw(level) {
    const { canvas, context: c, past } = this, ratio = Math.min(devicePixelRatio, 2);
    const width = canvas.clientWidth * ratio, height = canvas.clientHeight * ratio;
    if (!width) return;
    if (canvas.width !== width) { canvas.width = width; canvas.height = height; }
    past.copyWithin(0, 1);
    past[POINTS - 1] = level;
    c.clearRect(0, 0, width, height);
    c.strokeStyle = "#fff";
    c.lineWidth = 2 * ratio;
    c.lineCap = "round";
    c.beginPath();
    past.forEach((value, i) => {
      const x = ratio * 2 + (i / (POINTS - 1)) * (width - 4 * ratio), y = height / 2 - Math.sin(i * 1.25) * value * height * 0.46;
      if (i) c.lineTo(x, y); else c.moveTo(x, y);
    });
    c.stroke();
  }
}
