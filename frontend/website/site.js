// The website's live parts. Every sound here was recorded from the app and plays only when asked.
import { Daybreak } from "/shared/motion/daybreak.js";
import { LiveType } from "/shared/motion/live-type.js";
import { SpokenWords } from "/shared/motion/spoken-words.js";

const $ = (id) => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)");

document.fonts.ready.then(() => {
  for (const element of document.querySelectorAll("[data-live]")) new LiveType(element, { reach: Math.max(150, parseFloat(getComputedStyle(element).fontSize) * 1.5) });
});

for (const button of document.querySelectorAll(".pill, .player button")) {
  button.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse" || still.matches) return;
    const box = button.getBoundingClientRect();
    button.style.translate = `${(e.clientX - box.left - box.width / 2) * 0.25}px ${(e.clientY - box.top - box.height / 2) * 0.25}px`;
  });
  button.addEventListener("pointerleave", () => { button.style.translate = ""; });
}

// One sound at a time, with its loudness available to whatever is moving
let context, analyser, playing = null;
const samples = new Float32Array(512);
function sound(name) {
  const audio = new Audio(`/voices/${name}.mp3`);
  audio.preload = "none";
  audio.start = async () => {
    playing?.pause();
    playing = audio;
    if (!context) {
      context = new AudioContext();
      analyser = new AnalyserNode(context, { fftSize: 512 });
      analyser.connect(context.destination);
    }
    await context.resume();
    audio.node ??= context.createMediaElementSource(audio);
    audio.node.connect(analyser);
    await audio.play();
  };
  return audio;
}
function loudness() {
  if (!playing || playing.paused) return 0;
  analyser.getFloatTimeDomainData(samples);
  let sum = 0;
  for (const s of samples) sum += s * s;
  return Math.min(1, Math.sqrt(sum / samples.length) * 5);
}

// The reply: words light as they are heard, and tapping one jumps to it.
// [seconds, characters heard]: the pauses between sentences, so words and voice stay together.
const CUES = [[0, 0], [0.38, 5], [0.73, 6], [1.8, 23], [2.05, 24], [4.98, 91], [5.75, 92], [7.63, 133], [8.0, 134], [12.13, 214]];
const at = (value, from, to) => {
  const i = Math.max(1, CUES.findIndex((cue) => cue[from] >= value)), a = CUES[i - 1], b = CUES[i] ?? CUES.at(-1);
  return b[from] === a[from] ? b[to] : a[to] + ((value - a[from]) / (b[from] - a[from])) * (b[to] - a[to]);
};
const reply = sound("reply"), said = $("said"), text = said.textContent;
said.textContent = "";
const words = new SpokenWords(said);
words.show(text);
const sky = new Daybreak($("sky"), () => ({ them: playing === reply ? loudness() : 0, you: 0 }));
new IntersectionObserver(([entry]) => (entry.isIntersecting ? sky.start() : sky.stop())).observe($("sky"));
const past = [];
function follow() {
  past.unshift(loudness());
  past.length = Math.min(past.length, 60);
  words.show(text, reply.ended ? text.length : Math.round(at(reply.currentTime, 0, 1)));
  words.ride(past);
  sky.morning = reply.currentTime / CUES.at(-1)[0];
  $("clock").textContent = `0:${String(Math.floor(reply.currentTime)).padStart(2, "0")}`;
  if (!reply.paused || past.some((v) => v > 0.01)) requestAnimationFrame(follow);
}
const mark = () => {
  $("play").setAttribute("aria-pressed", !reply.paused);
  $("play").setAttribute("aria-label", reply.paused ? "Play the reply" : "Pause the reply");
};
reply.addEventListener("play", () => { mark(); follow(); });
reply.addEventListener("pause", mark);
$("play").addEventListener("click", () => (reply.paused ? reply.start() : reply.pause()));
said.addEventListener("click", async (e) => {
  const word = words.words.find((w) => w.node === e.target);
  if (!word) return;
  await reply.start();
  reply.currentTime = at(word.from, 1, 0) + 0.02;
});

// Voices: the name moves with the voice
for (const button of document.querySelectorAll("[data-voice]")) {
  let voice, name;
  button.addEventListener("click", async () => {
    voice ??= sound(button.dataset.voice);
    name ??= new LiveType(button, { reach: 0.01 });
    if (!voice.paused) return voice.pause();
    voice.onpause = () => { button.classList.remove("on"); name.hear(null); };
    voice.currentTime = 0;
    await voice.start();
    button.classList.add("on");
    name.hear(loudness);
  });
}

// Languages: the question changes, word by word
const phrase = new SpokenWords($("phrase"));
function ask(line) {
  phrase.show("");
  $("phrase").textContent = "";
  phrase.show(line, 0);
  phrase.words.forEach((word, i) => setTimeout(() => word.node.classList.add("lit"), still.matches ? 0 : 60 + i * 90));
}
ask($("phrase").textContent);
for (const button of document.querySelectorAll("[data-say]")) {
  button.addEventListener("click", () => {
    for (const other of document.querySelectorAll("[data-say]")) other.setAttribute("aria-pressed", other === button);
    $("phrase").lang = button.dataset.lang;
    ask(button.dataset.say);
  });
}

// Privacy: the statement lights as you read down it
const statement = $("statement"), line = statement.textContent;
statement.textContent = "";
const promise = new SpokenWords(statement);
function read() {
  const box = statement.getBoundingClientRect(), done = (innerHeight * 0.86 - box.top) / (box.height + innerHeight * 0.22);
  promise.show(line, still.matches ? line.length : Math.round(Math.max(0, Math.min(1, done)) * line.length));
}
addEventListener("scroll", read, { passive: true });
addEventListener("resize", read);
read();
