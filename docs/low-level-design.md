# Low-level design

How each part works, for someone changing the code. Start with the [high-level design](high-level-design.md) for the reasons behind it.

## 1. Folders

```text
backend/app/
  main.py                    app, security headers, startup and shutdown
  api/
    request_guards.py        origin, rate limit, key header, visitor id
    routes/                  provider, chat, call, health
  schemas/                   what the browser may send
  companion/
    prompts/                 companion and guardrail prompts, versioned
    guardrails/              input checks, output guard, text normaliser
    harness/                 chat, voice, and what the model sees
  providers/
    provider_contract.py     the interface every provider meets
    gemini_provider.py       openai_provider.py
    provider_transport.py    HTTP, SSE and sockets to providers
    provider_registry.py     lookup and model cache
  services/
    live_call.py             one call: browser on one side, provider on the other
    usage_queue.py           counts, sent out of the request path
  core/                      settings, errors, metrics, limits, log scrubbing
frontend/
  website/                   the page at /, privacy page, recorded voices
  app/                       the page at /app
    src/setup/               provider, key, model, voice: one question each
    src/call/                the call, its sound levels, your voice trace
    src/conversation/        the talk, on screen and saved
    src/history/  src/audio/  src/motion/  src/shared/  styles/
  shared/                    colours, fonts and motion used by both
deploy/                      Dockerfile, compose, Caddy, Prometheus, alerts
run.py                       start on this computer
```

Dependencies point one way: `api → companion and services → providers → core`. Providers use the companion's prompts to open a session and nothing else from it.

## 2. HTTP API

The key travels in `X-Provider-Key`. Every error, here and on the socket, has one shape:

```json
{"code": "invalid_key", "message": "Gemini didn't accept this key. Check that you copied all of it.", "retryable": false}
```

| Code | Status | Meaning |
|---|---|---|
| `bad_request` | 400, 404, 422 | Malformed, or an unknown provider. Never echoes input |
| `invalid_key` | 401 | Missing or refused key |
| `no_permission`, `forbidden` | 403 | Key is restricted; another site is calling |
| `model_unavailable` | 400 | Provider won't run this model |
| `blocked` | 422 | Provider filtered the message |
| `quota`, `rate_limited`, `too_many_calls` | 429 | Provider's limit; ours per minute; ours per visitor |
| `cut`, `provider_down` | 502 | Reply stopped partway; provider failed |
| `busy` | 503 | This instance is full |

### POST /api/providers/{gemini|openai}/models

```json
{
  "voice_models": [{"id": "gemini-live-1", "label": "Gemini Live 1", "recommended": true, "retires": null}],
  "chat_models": [{"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash Lite", "recommended": true, "retires": null}],
  "voices": [{"id": "Aoede", "style": "breezy", "recommended": true}]
}
```

How voice models are recognised, checked against both live APIs:

| | Gemini | OpenAI |
|---|---|---|
| Rule | supports `bidiGenerateContent`, or is `gemini-live-1` | name matches `gpt-realtime`, with an optional version and `-mini` |
| Why the exception | Google returns no methods for `gemini-live-1` | the list has no capability field |
| Hidden | translate, transcribe, robotics, duplex | translate, whisper, and `gpt-live-*`, which uses another API |
| Special case | `extended-thinking` needs a thinking level | none |

Revisit this table when a provider releases a voice model.

### POST /api/chat

Body: `{"provider", "model", "turns": [{"role": "user" | "assistant", "text"}]}`, ending with a user turn. Replies as server-sent events:

| Event | Meaning |
|---|---|
| `{"type": "support"}` | Open the help panel |
| `{"type": "delta", "text"}` | More of the reply |
| `{"type": "replace", "text"}` | Discard the reply so far and show this |
| `{"type": "done"}` | Complete. A stream without it was cut off |
| `{"type": "error", ...}` | Failed after starting |

### Operations

`GET /healthz`, `GET /readyz`, `GET /metrics`. Metrics need `Authorization: Bearer <APP_METRICS_TOKEN>`, or a local caller when no token is set.

## 3. Call socket: /ws/live

Binary frames are 16-bit mono PCM. The first message must be `start`, within 10 seconds.

**Browser to server**

| Message | Fields | Meaning |
|---|---|---|
| `start` | `provider, key, model, voice, history[], resume?, preview?` | Open the call. The key is here because browsers can't set socket headers |
| binary | | Microphone, 40 ms at the rate given in `ready` |
| `text` | `text` | Typed during the call |
| `stop` | `heardMs?` | Stop reply pressed |
| `heard` | `ms` | How much of the last reply was played before it was cut |
| `latency` | `ms` | End of speech to first sound, for metrics |
| `end` | | Hang up |

**Server to browser**

| Message | Fields | Meaning |
|---|---|---|
| `ready` | `inputRate, outputRate` | 16000 and 24000 on Gemini, 24000 both on OpenAI |
| `reply` | `seq` | The audio that follows belongs to this turn |
| binary | | Reply audio |
| `transcript` | `role, seq, text, final` | `final` replaces the turn's text; otherwise append |
| `interrupted` | | Silence playback now |
| `retract` | `seq` | A guardrail withdrew this reply |
| `support` | | Open the help panel |
| `resume` | `handle` | Gemini: send this when reconnecting |
| `turn_end` | | The reply is complete |
| `expiring` | | The provider will close soon; reconnect when quiet |
| `error` | error shape | The call is over. Followed by close code 4000 |

**Why `seq`.** The words someone spoke often arrive after the reply has begun. `seq` gives each turn its place, so the browser inserts late text where it belongs. It restarts on every connection, so the browser pairs it with a connection number.

## 4. Call states

```mermaid
stateDiagram-v2
  [*] --> connecting: Start talking
  connecting --> listening: ready
  connecting --> ended: refused, or no microphone
  listening --> speaking: reply audio starts
  speaking --> listening: reply ends, is interrupted or stopped
  listening --> reconnecting: line drops
  speaking --> reconnecting: line drops
  reconnecting --> listening: ready again
  reconnecting --> ended: five tries failed
  listening --> ended: End call
  speaking --> ended: End call
  ended --> [*]
```

Retries wait 0.3, 1, 2, 4 and 8 seconds, and the count resets after each completed reply. Text typed meanwhile is held and sent on `ready`. If a resume handle is refused, the next try sends the history instead.

## 5. Inside a call

[`LiveCall`](../backend/app/services/live_call.py) runs three tasks. The first to finish ends the call and the others are cancelled.

| Task | Reads | Writes |
|---|---|---|
| `_from_browser` | browser socket | microphone queue, harness, connection |
| `_send_mic` | microphone queue, 50 chunks, drops the oldest | provider socket |
| `_to_browser` | provider events | harness, then browser socket |

On the way out, the visitor's slot is released *before* the provider socket closes, because a slow goodbye would otherwise block their next call.

### Provider contract

```mermaid
classDiagram
  class Provider {
    <<interface>>
    +catalog(key) Catalog
    +chat(key, model, system, turns) stream of text, then TurnEnd
    +classify(key, system, text, schema) dict
    +live(key, options) LiveConnection
  }
  class LiveConnection {
    <<interface>>
    +input_rate, output_rate
    +begin()
    +send_audio(pcm)
    +send_text(text, steering)
    +redirect(steering)
    +stop_reply(heard_ms)
    +heard(heard_ms)
    +events() stream of LiveEvent
    +close()
  }
  Provider <|.. Gemini
  Provider <|.. OpenAI
  LiveConnection <|.. GeminiLive
  LiveConnection <|.. OpenAILive
  Provider --> LiveConnection
```

Events: `Audio`, `Transcript`, `Interrupted`, `TurnEnd`, `ResumeHandle`, `Expiring`.

### Where the providers differ

| | Gemini | OpenAI |
|---|---|---|
| Earlier turns | Quoted in the system text, because `gemini-live-1` refuses AI turns | One item per turn |
| Typed text | `clientContent`, which also interrupts | New item, then `response.create` |
| Only one reply at a time | Handled by Gemini | We cancel, wait for `response.done`, then ask again |
| Stop reply | No cancel message, so the rest is dropped here | `response.cancel` |
| After an interruption | Gemini trims its own record | We send `conversation.item.truncate` with what was heard |
| Steering | A marked note beside the message | A system item |
| Long calls | Context compression, `goAway`, resume handle | 60-minute limit, then reconnect with history |
| Errors | Often only in the close reason, so `closed_error` reads it | `error` events; invalid requests from lost races are ignored |

## 6. Typed messages

```mermaid
sequenceDiagram
  participant B as Browser
  participant H as Chat harness
  participant P as Provider
  B->>H: turns
  H->>H: patterns, and any risk earlier in the talk
  par
    H->>P: draft reply
  and
    H->>P: label the message
  end
  P-->>H: label
  alt new risk or attack
    H->>H: discard the draft unseen
    H->>P: reply again, with steering
  end
  loop each piece
    P-->>H: text
    H->>H: output guard
    H-->>B: delta
  end
```

The first event is fetched before the response starts, so a bad key is a normal 401 rather than an error inside a stream.

## 7. Limits

| Limit | With Redis | Without |
|---|---|---|
| Requests per minute | `INCR req:{visitor}:{minute}`, expires in 120 s | Dictionary, old minutes removed |
| Calls per visitor | Sorted set `live:{visitor}`, scored by lease end | Set per visitor |
| Calls per instance | Always in memory | The same |

Taking a slot is one Lua script: drop expired leases, count, add. Two instances can't both grant the last one. Leases last 90 seconds and are renewed every 30, so a crashed instance frees its callers within 90 seconds.

`{visitor}` is a shortened SHA-256 of the address. Behind a proxy the address is the last entry of `X-Forwarded-For`, the one our proxy added. Set `APP_TRUST_PROXY` only there.

## 8. Browser

| Module | Job |
|---|---|
| `setup/setup-flow.js` | One question at a time; skips to the talk for a returning visitor whose key is still in the tab |
| `call/voice-call.js` | The socket, states and retries |
| `call/voice-level.js` | How loud each side is, every frame, for everything that moves |
| `audio/microphone.js` and its worklet | Capture, convert to the provider's rate by averaging, 40 ms chunks |
| `audio/speaker.js` and its worklet | One playback queue: 80 ms cushion, instant flush, exact count of what was heard |
| `conversation/conversation-log.js` | Turns in order, lit as they are heard, and saved |
| `shared/motion/` | Letters, words and sky. See [DESIGN.md](DESIGN.md) |

**Lighting the words.** The text of a reply arrives before its sound. The player reports how much has been played, ten times or more a second. Divided by how much sound has arrived, that gives the share of the text to light. It is an estimate by length, close enough because both arrive in step.

**Keeping motion cheap.** One loop runs for all letters, and only while something moves. Positions are read together and then written together. Headlines are split into fixed lines first, so a swelling word can't jump to the next line. The sky is drawn at half size.

**Two audio contexts.** The microphone runs at the device's rate and playback at the provider's. The browser then converts one continuous stream, which avoids clicks between chunks.

**Stopping cleanly.** Audio already on its way when a reply is stopped would start it again. The stopped turn's `seq` is remembered and its late audio ignored.

**Storage**

| What | Where | Until |
|---|---|---|
| Keys | `sessionStorage` `keys` | the tab closes |
| Provider, model, voice | `localStorage` `choices` | cleared |
| Talks | IndexedDB `companion`, store `talks` | deleted |

```mermaid
erDiagram
  TALK ||--o{ TURN : has
  TALK {
    string id PK
    number started
    number updated "indexed"
    string title
  }
  TURN {
    string role "user or assistant"
    string text
    boolean cut "stopped early"
    number epoch "connection it came from"
    number seq "place within it"
  }
```

## 9. Settings

Environment variables, or `.env` at the project root.

| Name | Default | Meaning |
|---|---|---|
| `APP_ALLOWED_ORIGINS` | | Other sites allowed to call, comma separated |
| `APP_TRUST_PROXY` | `false` | Read `X-Forwarded-For` |
| `APP_REDIS_URL` | | Share limits between instances |
| `APP_METRICS_TOKEN` | | Protect `/metrics` |
| `APP_REQUESTS_PER_MINUTE` | `30` | Per visitor |
| `APP_LIVE_PER_VISITOR` | `3` | Calls open at once |
| `APP_LIVE_PER_INSTANCE` | `20` | Raise only after measuring CPU |
| `APP_MAX_CALL_S` | `3600` | Then the browser reconnects |

## 10. Common changes

| To | Change |
|---|---|
| Edit what the companion says | `companion/prompts/companion_prompt.py`, and `VERSION` with it. Then hold real conversations, including the cases in the [AI safety design](ai-safety-design.md#real-run-results-1-january-2027) |
| Add a provider | A file in `providers/` meeting the contract, `PROVIDERS` in the registry, a button in `app/index.html`, its name in `setup-flow.js` |
| Update retiring models | `RETIRES`, `RECOMMENDED_VOICE_MODEL`, `CHAT_MODELS` and `CHECK_MODEL(S)` in each provider file |
| Restyle | `frontend/shared/design-tokens.css`, following [DESIGN.md](DESIGN.md) |
| Change the website's recorded reply | The file in `website/voices/`, its words in `index.html`, and `CUES` in `site.js` |

Dates to act on: `gemini-2.5-flash-native-audio-preview-12-2025` retires 31 March 2027, `gemini-3.1-flash-lite`, the backup safety check, 7 May 2027, and `gpt-realtime-2` 1 June 2027.
