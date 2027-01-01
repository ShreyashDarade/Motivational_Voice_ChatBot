// Wires the page together: which view is open, the call, and where typed messages go.
import { MicError } from "./audio/microphone.js";
import { VoiceCall } from "./call/voice-call.js";
import { VoiceLevel } from "./call/voice-level.js";
import { VoiceTrace } from "./call/voice-trace.js";
import { ConversationLog } from "./conversation/conversation-log.js";
import { initPastTalks } from "./history/past-talks.js";
import { Daybreak } from "/shared/motion/daybreak.js";
import { LiveType } from "/shared/motion/live-type.js";
import { magnets, openFrom } from "./motion/page-motion.js";
import { ask, config, initSetup, openSetup } from "./setup/setup-flow.js";
import { streamChat } from "./shared/api-client.js";
import { help, notify } from "./shared/page-notices.js";

const $ = (id) => document.getElementById(id);
const level = new VoiceLevel($("keys"));
const conversation = new ConversationLog();
const sky = new Daybreak($("sky"), () => level), trace = new VoiceTrace($("trace"));
level.onFrame = (past) => {
  conversation.ride(past);
  trace.draw(muted ? 0 : level.you);
};
for (const headline of document.querySelectorAll("[data-live]")) new LiveType(headline);
magnets(".pill, .callbar button");
let call = null, reply = null, muted = false, typing = false;

const STATES = {
  connecting: "Connecting",
  listening: "Listening, take your time",
  speaking: "Tap the words to stop",
  reconnecting: "Reconnecting, your talk is safe",
};
const clock = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

function show(view) {
  for (const name of ["setup", "talk", "talks"]) $(`view-${name}`).hidden = name !== view;
  for (const button of document.querySelectorAll("[data-view]")) button.toggleAttribute("aria-current", button.dataset.view === view);
  if (view === "talks") past.list();
  paint();
}
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => {
    notify("");
    leaveTalk();
    show(button.dataset.view);
    if (button.dataset.view === "setup") openSetup();
    else $("view-talks").querySelector("h1").focus();
  });
}

/** The room changes when a call connects or ends, opening from the button that did it. */
function paint() {
  const inCall = Boolean(call) && call.state !== "connecting";
  if (inCall === document.body.hasAttribute("data-call")) return draw();
  openFrom($("desk"), () => {
    document.body.toggleAttribute("data-call", inCall);
    if (inCall) startClock();
    else { sky.stop(); clearInterval(ticking); }
    draw();
  }, !inCall);
}
let ticking, began;
function startClock() {
  began = Date.now();
  sky.start();
  clearInterval(ticking);
  const tick = () => {
    $("call-time").textContent = clock(Date.now() - began);
    sky.morning = (Date.now() - began) / 600000; // ten minutes of talking is a sunrise
  };
  tick();
  ticking = setInterval(tick, 1000);
}
function draw() {
  const state = call?.state, ready = config()?.call;
  $("keys").hidden = Boolean(call) || typing;
  $("call-start").hidden = !ready;
  $("callbar").hidden = !call;
  $("call-mute").hidden = $("call-type").hidden = state === "connecting";
  $("call-mute").setAttribute("aria-pressed", muted);
  $("call-type").setAttribute("aria-pressed", typing);
  $("call-voice").textContent = ready ? ready.voice[0].toUpperCase() + ready.voice.slice(1) : "";
  $("composer").hidden = !typing;
  $("type-close").hidden = Boolean(call) || !ready;
  const line = !call ? "" : state === "listening" && muted ? "Muted, it can't hear you" : STATES[state] ?? STATES.connecting;
  if ($("status").textContent !== line) $("status").textContent = line;
}
function type(on) {
  typing = on;
  paint();
  if (on) $("text").focus();
}

async function startCall() {
  if (call) return;
  reply?.abort();
  notify("");
  muted = typing = false;
  const mine = (call = new VoiceCall({
    config: config().call,
    history: () => conversation.history(),
    on: {
      state: (state) => {
        if (state === "ended" && call === mine) { call = null; conversation.save(); }
        if (state !== "speaking") conversation.settle();
        paint();
      },
      transcript: (event) => conversation.transcript(event),
      heard: (event) => conversation.heard(event),
      interrupted: () => conversation.cut(),
      retract: (event) => conversation.retract(event),
      turnEnd: () => conversation.save(),
      support: () => help(true),
      audio: (you, them) => { level.listen("you", you); level.listen("them", them); },
      error: (error) => notify(error.message),
    },
  }));
  show("talk");
  try {
    await mine.start();
  } catch (error) {
    mine.end();
    notify(error instanceof MicError ? error.message : "The call couldn't start. Try again, or type instead.");
  }
}
$("call-start").addEventListener("click", startCall);
$("call-end").addEventListener("click", () => { call?.end(); $("call-start").focus(); });
$("call-mute").addEventListener("click", () => { muted = !muted; call.muted = muted; paint(); });
$("log").addEventListener("click", () => { if (call?.state === "speaking" && !getSelection().toString()) call.stopReply(); });
$("log").addEventListener("keydown", (e) => { if (e.key === "Escape" && call?.state === "speaking") call.stopReply(); });
$("type-open").addEventListener("click", () => type(true));
$("call-type").addEventListener("click", () => type(!typing));
$("type-close").addEventListener("click", () => { type(false); startCall(); });

// Typing: into the call when there is one, otherwise a streamed text reply
async function sendText(text) {
  notify("");
  if (call) {
    conversation.add("user", text);
    call.say(text);
    return;
  }
  reply?.abort();
  const mine = (reply = new AbortController());
  const asked = conversation.add("user", text);
  const turns = conversation.history();
  const answer = conversation.add("assistant");
  try {
    await streamChat({ ...config().chat, turns, signal: mine.signal }, (event) => {
      if (event.type === "support") help(true);
      if (event.type === "replace") { answer.text = event.text; conversation.show(answer); }
      if (event.type === "delta") { answer.text += event.text; conversation.show(answer); }
    });
    $("announce").textContent = answer.text;
  } catch (error) {
    if (!answer.text) conversation.drop(answer);
    else { answer.cut = true; conversation.show(answer); }
    if (error.name !== "AbortError") {
      notify(error.message);
      if (!answer.text && !$("text").value) { conversation.drop(asked); $("text").value = text; } // give the words back
    }
  } finally {
    if (reply === mine) reply = null;
    conversation.save();
  }
}
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("text").value.trim();
  if (!text) return $("text").focus();
  $("text").value = "";
  sendText(text);
});
$("text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});

const past = initPastTalks({
  open(talk) {
    leaveTalk();
    conversation.open(talk);
    if (!config()) { notify("Choose a provider and paste your key to carry this talk on."); show("setup"); return ask("provider"); }
    typing = false;
    show("talk");
  },
  removed(id) {
    if (id && id !== conversation.talk.id) return;
    leaveTalk();
    conversation.open();
  },
});
$("new-talk").addEventListener("click", () => {
  leaveTalk();
  conversation.open();
  if (!config()) { show("setup"); return ask("provider"); }
  typing = false;
  show("talk");
});
function leaveTalk() {
  call?.end();
  reply?.abort();
}

show("setup");
ask("provider");
const ready = await initSetup({
  notify,
  start(how) {
    notify("");
    if (how === "talk") return startCall();
    show("talk");
    type(true);
  },
});
if (ready) show("talk");
addEventListener("pagehide", () => call?.end());
