// The scene behind a call: a night sky whose horizon warms with the voice and lifts as the talk goes on.
// One small shader, drawn at half size because it is all soft light. Without WebGL, a still gradient stands in.
const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }";
const FRAGMENT = `
precision highp float;
uniform vec2 size, pointer; uniform float time, them, you, rise, near;
float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
float cloud(vec2 p) { float v = 0., a = .5; for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.03 + 7.1; a *= .5; } return v; }
vec3 grade(float v) { // night, slate, mist, clay, peach, cream: dawn, kept clear of fire and of violet
  vec3 c = mix(vec3(.027, .050, .078), vec3(.066, .130, .172), smoothstep(0., .30, v));
  c = mix(c, vec3(.180, .262, .300), smoothstep(.24, .50, v));
  c = mix(c, vec3(.520, .385, .330), smoothstep(.44, .68, v));
  c = mix(c, vec3(.890, .610, .455), smoothstep(.62, .86, v));
  return mix(c, vec3(1., .880, .740), smoothstep(.82, 1.08, v)); }
void main() {
  vec2 uv = gl_FragCoord.xy / size; float wide = size.x / size.y; vec2 p = vec2(uv.x * wide, uv.y);
  float sun = mix(.62, pointer.x, near * .75) * wide;           // where the light comes from: it follows the pointer
  float side = exp(-pow((p.x - sun) / (wide * (.42 + them * .12)), 2.));
  float horizon = -.10 + rise * .13 + them * .11 + side * (.10 + them * .07);
  horizon += sin(p.x * 1.7 + time * .25) * .010 + sin(p.x * 3.9 - time * .6) * .012 * them;
  float light = exp(-max(uv.y - horizon, 0.) * (4.3 - rise * 1.1 - them * .5));
  float veil = cloud(vec2(p.x * .9 - time * .012, p.y * 9. + time * .01)); // long flat clouds
  light += (veil - .5) * .16 * smoothstep(.1, .5, light) * (1. - smoothstep(.85, 1., light));
  light += near * exp(-pow(distance(p, vec2(pointer.x * wide, pointer.y)), 2.) * 5.) * .07;
  light += you * exp(-uv.y * 7.) * .16;                         // your own voice, along the ground
  float star = hash(floor(gl_FragCoord.xy / 1.5));
  float stars = step(.9985, star) * smoothstep(.4, .9, uv.y) * (1. - smoothstep(.1, .4, light));
  vec3 c = grade(light) + stars * (.28 + .22 * sin(time * 1.1 + star * 9000.));
  gl_FragColor = vec4(c + (hash(gl_FragCoord.xy + fract(time)) - .5) * .018, 1.);
}`;

export class Daybreak {
  /** `voices()` gives { them, you }, each 0 to 1. */
  constructor(canvas, voices = () => ({ them: 0, you: 0 })) {
    Object.assign(this, { canvas, voices, them: 0, you: 0, rise: 0, goal: 0, near: 0, at: [0.5, 0.3], to: [0.5, 0.3] });
    this.still = matchMedia("(prefers-reduced-motion: reduce)");
    const gl = (this.gl = canvas.getContext("webgl", { alpha: false, antialias: false, powerPreference: "low-power" }));
    if (!gl) return;
    const program = gl.createProgram();
    for (const [kind, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(kind);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { this.gl = null; return; }
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.bindAttribLocation(program, 0, "p");
    gl.vertexAttribPointer(gl.getAttribLocation(program, "p"), 2, gl.FLOAT, false, 0, 0);
    this.uniform = Object.fromEntries(["size", "pointer", "time", "them", "you", "rise", "near"].map((name) => [name, gl.getUniformLocation(program, name)]));
    canvas.addEventListener("webglcontextlost", () => { this.gl = null; });
    addEventListener("pointermove", (e) => {
      const box = canvas.getBoundingClientRect();
      this.to = [(e.clientX - box.left) / box.width, 1 - (e.clientY - box.top) / box.height];
      this.close = 1;
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => { this.close = 0; });
    new ResizeObserver(() => this.draw()).observe(canvas);
  }
  /** How far into the morning it is, 0 to 1. */
  set morning(value) { this.goal = Math.min(1, value); }

  start() {
    if (this.running || !this.gl) return;
    this.running = true;
    const began = performance.now() - 20000;
    const frame = (now) => {
      if (!this.running) return;
      const { them, you } = this.voices();
      this.them += (them - this.them) * (them > this.them ? 0.22 : 0.06); // quick to light, slow to fade
      this.you += (you - this.you) * (you > this.you ? 0.25 : 0.08);
      this.rise += (this.goal - this.rise) * 0.008;
      this.near += ((this.close ?? 0) - this.near) * 0.05;
      this.at = this.at.map((v, i) => v + (this.to[i] - v) * 0.07);
      this.time = (now - began) / 1000;
      this.draw();
      if (!this.still.matches) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }
  stop() { this.running = false; }

  draw() {
    const { gl, canvas, uniform } = this;
    const width = Math.round(canvas.clientWidth / 2), height = Math.round(canvas.clientHeight / 2);
    if (!gl || !width || !height) return;
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; gl.viewport(0, 0, width, height); }
    gl.uniform2f(uniform.size, width, height);
    gl.uniform2f(uniform.pointer, ...this.at);
    for (const name of ["them", "you", "rise", "near"]) gl.uniform1f(uniform[name], this[name]);
    gl.uniform1f(uniform.time, this.time ?? 20);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
}
