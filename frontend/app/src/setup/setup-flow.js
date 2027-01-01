// Setup, one question at a time: provider, key, voice model, voice.
import { VoiceCall } from "../call/voice-call.js";
import { VoiceLevel } from "../call/voice-level.js";
import { LiveType } from "/shared/motion/live-type.js";
import { listModels } from "../shared/api-client.js";
import { choices, keys } from "../shared/browser-storage.js";

const $ = (id) => document.getElementById(id);
const PROVIDERS = {
  gemini: { name: "Gemini", article: "a", keys: "https://aistudio.google.com/apikey" },
  openai: { name: "OpenAI", article: "an", keys: "https://platform.openai.com/api-keys" },
};
const level = new VoiceLevel($("voices"));
const names = new WeakMap(); // voices that have been heard, and now move when they speak
let provider = null, catalog = null, sample = null, checking = 0;

const saved = () => choices.get()[provider] ?? {};
const save = (change) => choices.set({ [provider]: { ...saved(), ...change } });
const title = (id) => id[0].toUpperCase() + id.slice(1);
const date = (iso) => new Date(`${iso}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

/** The current setup, or null while it is incomplete. */
export function config() {
  const { model, voice, chat } = saved();
  if (!catalog || !chat) return null;
  const key = keys.get(provider);
  return { call: model && voice ? { provider, key, model, voice } : null, chat: { provider, key, model: chat } };
}

export function ask(question) {
  sample?.end();
  for (const panel of document.querySelectorAll("[data-ask]")) panel.hidden = panel.dataset.ask !== question;
  $("view-setup").scrollTop = 0;
  if ($("view-setup").hidden) return;
  if (question === "key") $("key").focus();
  else document.querySelector(`[data-ask=${question}] h1`).focus({ preventScroll: true });
}

function choose(id) {
  provider = id;
  catalog = null;
  const { name, article, keys: link } = PROVIDERS[id];
  $("key-name").textContent = name;
  Object.assign($("key-link"), { href: link, textContent: `Get ${article} ${name} key` });
  $("key").value = keys.get(id);
  keyError("");
  choices.set({ provider: id });
}

function keyError(text) {
  $("key-error").textContent = text;
  if (text) $("key").setAttribute("aria-invalid", "true");
  else $("key").removeAttribute("aria-invalid");
}

async function checkKey() {
  const key = $("key").value.trim(), run = ++checking;
  if (!key) { keyError(`Paste your ${PROVIDERS[provider].name} key first.`); return false; }
  keyError("");
  $("key-check").disabled = true;
  $("key-check").textContent = "Checking";
  try {
    const found = await listModels(provider, key);
    if (run !== checking) return false;
    catalog = found;
    keys.set(provider, key);
    fill();
    return true;
  } catch (error) {
    if (run === checking) keyError(error.message);
    return false;
  } finally {
    if (run === checking) {
      $("key-check").disabled = false;
      $("key-check").textContent = "Continue";
    }
  }
}

const small = (text) => Object.assign(document.createElement("small"), { textContent: text });

function fill() {
  const has = (list, id) => list.some((item) => item.id === id);
  const keep = saved();
  save({
    model: has(catalog.voice_models, keep.model) ? keep.model : catalog.voice_models[0]?.id,
    voice: has(catalog.voices, keep.voice) ? keep.voice : catalog.voices[0]?.id,
    chat: has(catalog.chat_models, keep.chat) ? keep.chat : catalog.chat_models[0]?.id,
  });
  const now = saved();
  $("models").replaceChildren(...catalog.voice_models.map((model) => {
    const button = Object.assign(document.createElement("button"), { type: "button", className: `answer${model.id === now.model ? " on" : ""}`, textContent: model.label });
    button.value = model.id;
    const about = [model.recommended && "Recommended", model.retires && `Retires ${date(model.retires)}`].filter(Boolean).join(", ");
    if (about) button.append(small(about));
    return button;
  }));
  if (!catalog.voice_models.length) $("models").textContent = "This key has no voice models. You can still type.";
  $("voices").replaceChildren(...catalog.voices.map((voice) => {
    const label = Object.assign(document.createElement("label"), { className: "answer" });
    const input = Object.assign(document.createElement("input"), { type: "radio", name: "voice", value: voice.id, checked: voice.id === now.voice });
    const name = Object.assign(document.createElement("span"), { textContent: title(voice.id) });
    label.append(input, name, small(voice.style));
    return label;
  }));
  $("chat-model").replaceChildren(...catalog.chat_models.map((m) => new Option(m.label, m.id, false, m.id === now.chat)));
}

function hear(label) {
  sample?.end();
  const mine = (sample = new VoiceCall({
    config: config().call, preview: true,
    on: {
      state: (state) => {
        if (state === "speaking") (names.get(label) ?? names.set(label, new LiveType(label.querySelector("span"))).get(label)).hear(() => level.now);
        else names.get(label)?.hear(null);
        if (state === "ended" && sample === mine) sample = null;
      },
      audio: (_, them) => level.listen("them", them),
      error: (error) => notice(error.message),
    },
  }));
  mine.start();
}

let notice = () => {};

/** `start(how)` runs when setup is complete. Resolves true when a returning visitor is already set up. */
export async function initSetup({ start, notify }) {
  notice = notify;
  for (const button of document.querySelectorAll("[data-provider]")) {
    button.addEventListener("click", () => { choose(button.dataset.provider); ask("key"); });
  }
  for (const button of document.querySelectorAll("[data-back]")) button.addEventListener("click", () => ask(button.dataset.back));
  document.querySelector("[data-ask=key]").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await checkKey()) ask("model");
    else $("key").focus();
  });
  $("key").addEventListener("input", () => { checking++; catalog = null; keyError(""); $("key-check").disabled = false; $("key-check").textContent = "Continue"; });
  $("models").addEventListener("click", (e) => {
    const button = e.target.closest("button");
    if (!button) return;
    save({ model: button.value });
    for (const other of $("models").children) other.classList.toggle("on", other === button);
    ask("voice");
  });
  $("voices").addEventListener("click", (e) => {
    if (e.target.name !== "voice") return; // the label's click reaches its input
    save({ voice: e.target.value });
    notify("");
    hear(e.target.closest("label"));
  });
  $("chat-model").addEventListener("change", () => save({ chat: $("chat-model").value }));
  const go = (how) => { sample?.end(); start(how); };
  document.querySelector("[data-ask=voice]").addEventListener("submit", (e) => { e.preventDefault(); go("talk"); });
  $("go-type").addEventListener("click", () => go("type"));

  const last = choices.get().provider;
  if (!PROVIDERS[last] || !keys.get(last)) return false;
  choose(last);
  return checkKey();
}
/** Where the Voice button leads: to the voices once there are some. */
export const openSetup = () => ask(catalog ? "voice" : "provider");
