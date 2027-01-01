# High-level design

What the system is, how big it gets, what it is made of and what happens when parts fail. Component detail is in the [low-level design](low-level-design.md), user journeys in the [use cases](use-cases.md), and prompts and guardrails in the [AI safety design](ai-safety-design.md).

## 1. Scope

A motivational companion that people talk to or type to. Each person brings their own Gemini or OpenAI key, sees the voice models that key can use, picks one and starts a conversation.

### Functional requirements

| # | Requirement |
|---|---|
| F1 | Choose Gemini or OpenAI, then enter a key |
| F2 | Check the key and list the voice models it can use, live from the provider |
| F3 | Choose a voice and hear it before starting |
| F4 | Hold a spoken conversation, and interrupt it by speaking |
| F5 | Type instead of speaking, before, during or after a call, in the same conversation |
| F6 | Read a transcript of everything said |
| F7 | Reopen or delete past talks |
| F8 | Recognise someone at risk and point them to human help, in any language |
| F9 | Resist attempts to change or extract the companion's instructions |

### Non-functional requirements

| Quality | Target | Evidence so far |
|---|---|---|
| Voice reply, from end of speech to first sound | p95 under 3 s | 1.1 to 2.0 s across 10 measured turns |
| Typed reply, first words, safety check included | p95 under 5 s | OpenAI 0.8 to 4.0 s; Gemini Flash-Lite 0.6 to 4.6 s |
| Availability, not counting provider outages | 99.9%, or 8.8 hours down a year | Not yet measured |
| A call after its instance dies | Back within 10 s | 2.2 and 3.1 s on OpenAI, 5.1 s on Gemini |
| Keys | Never on disk, in logs or in URLs | No key found in any server log |
| Conversations | Never stored on the server | By design: no database |
| Accessibility | WCAG 2.2 AA | axe finds no issues on the website or any app screen, 320 to 1440 wide, light and dark |

### Out of scope

Accounts, sync between devices, payments, native apps, therapy or crisis service of any kind.

## 2. Capacity

The product has no users yet, so this plans for an assumed 10,000 people a day. Change the first two rows and the rest follows.

| Quantity | Working | Result |
|---|---|---|
| People a day | assumption | 10,000 |
| Use | assumption: 60% hold 1.5 calls of 6 minutes; everyone sends 12 messages | 54,000 call minutes, 120,000 messages |
| Calls at once, average | 54,000 / 1,440 | 38 |
| Calls at once, peak | × 4 for the evening | **150** |
| Messages a second | 120,000 / 86,400, × 4 at peak | 1.4, peak 6 |
| Provider requests for messages | × 2, for the reply and the safety check | peak 12 a second |
| CPU per call | **measured**: 2.7% of a core with five real calls, 1.3% each with twenty | 2.7%, to be safe |
| Memory per call | **measured** | 2.4 MB, on a 70 MB base |
| Calls per instance | one process, one core, kept near 55% busy | **20** |
| Instances at peak | 150 / 20 = 8, plus 2 spare | **10** |
| Traffic per call | mic 48 KB/s in and 64 KB/s on to the provider; replies about 64 KB/s back and 48 KB/s on, half the time | about 170 KB/s |
| Traffic at peak | 150 × 170 KB/s | 25 MB/s, or 200 Mbit/s |
| Redis memory | 100,000 usage events × 300 B, plus limits | about 30 MB |
| Conversation storage | kept in browsers | 0 |

CPU is the limit, and nearly all of it is JSON and base64 around audio. If calls grow tenfold, move that loop to a faster runtime before adding machines.

## 3. Architecture

![The browser app reaches app instances through Caddy. Every message passes the AI harness on its way to Gemini or OpenAI. Redis holds limits and usage counts, and Prometheus collects metrics.](diagrams/system-overview.svg)

### Level 1: context

```mermaid
flowchart LR
  person([Person]) -->|speaks, types| app[Motivational Companion]
  app -->|with the person's key| gemini[Google Gemini]
  app -->|with the person's key| openai[OpenAI]
  app -.->|link, when at risk| help[findahelpline.com]
  operator([Operator]) -->|metrics, alerts| app
```

### Level 2: containers

| Container | Job | State it holds | If it dies |
|---|---|---|---|
| Website and app | Recorded voices to try; setup, microphone, playback, transcript | Key for the tab; talks and choices in the browser | Talks survive a reload |
| Caddy | HTTPS, health checks, least-busy routing | Certificate | See section 6 |
| App instance | Relays calls and chat, runs the harness | Only calls in progress | Calls reconnect to another instance |
| Redis | Shared limits, usage queue | Counters that expire, recent usage | Limits fall back to each instance; calls are unaffected |
| Prometheus | Metrics and alerts | 15 days of metrics | No effect on users |

### Level 3: inside an app instance

```mermaid
flowchart TB
  subgraph api
    guards[request guards: origin, rate] --> routes[provider, chat, call and health routes]
  end
  subgraph companion
    harness[chat harness, voice harness] --> guardrails[input and output guardrails]
    harness --> prompts[versioned prompts]
  end
  subgraph providers
    contract[[provider contract]] --> g[gemini] & o[openai]
  end
  routes --> harness --> contract
  routes --> usage[usage queue]
  guards --> limiter[rate limiter]
```

Adding a provider means one new file behind the contract. Nothing else knows provider names.

## 4. Main flows

### Setup

```mermaid
sequenceDiagram
  actor P as Person
  participant B as Browser
  participant A as App
  participant V as Provider
  P->>B: choose provider, paste key
  B->>A: POST models, key in a header
  A->>V: list models
  alt key refused
    V-->>A: 400 or 401
    A-->>B: invalid_key, in plain words
  else accepted
    V-->>A: every model
    A-->>B: voice models, chat models, voices
    P->>B: pick model and voice, hear a sample
  end
```

### A spoken turn

```mermaid
sequenceDiagram
  actor P as Person
  participant B as Browser
  participant A as App and voice harness
  participant V as Live model
  P->>B: speaks
  B->>A: audio every 40 ms
  A->>V: audio
  V-->>A: reply audio and transcripts
  A-->>B: reply audio and transcripts
  par while the reply plays
    A->>V: check what was said
    V-->>A: risk or attack?
    opt risk
      A-->>B: open the help panel
    end
    opt attack
      A-->>B: take the reply back
      A->>V: steer a new reply
    end
  end
  P->>B: speaks over the reply
  V-->>A: interrupted
  A-->>B: interrupted
  B->>B: silence at once
  B->>A: how much was heard
```

### An instance dies during a call

```mermaid
sequenceDiagram
  participant B as Browser
  participant C as Caddy
  participant A1 as Instance 1
  participant A2 as Instance 2
  B->>A1: call in progress
  A1--xB: gone
  B->>B: "Reconnecting", hold anything typed
  B->>C: open a new call with the talk so far
  C->>A2: instance 1 fails its health check
  A2-->>B: ready
  B->>A2: send what was held
```

## 5. Decisions

| Decision | Chosen | Instead of | Why, and what it costs |
|---|---|---|---|
| Whose key | The visitor's | One key of ours | No bill to abuse and no stored secret. Costs: visitors must get a key |
| Where the key lives | Browser tab, then memory for the request | Encrypted on the server | Nothing to steal from us. Costs: re-entered in each new tab |
| Path of audio | Through our server | Browser straight to the provider | Guardrails can act, and one client works with both. Costs: one extra hop and the CPU above |
| Where talks live | The browser | A database | People talk about painful things. Costs: no sync, and clearing the browser deletes them |
| Call recovery | Browser resends the talk | Shared session store | Any instance can take any call. Costs: a few KB on reconnect |
| Live protocol | Gemini `BidiGenerateContent`, OpenAI Realtime | Gemini Live Interactions, GPT-Live | Both current and tested. Costs: `gemini-live-duplex-1` and `gpt-live-*` are hidden |
| Safety check | Alongside the reply, with the visitor's own provider | Before the reply | Little waiting, no third company sees the words. Costs: a second small request per message |
| Frontend | Plain modules, no build | A framework | Few parts, a strict security policy, nothing to compile |

## 6. Reliability

| Failure | What people notice | How it is handled |
|---|---|---|
| App instance crashes | "Reconnecting" for 2 to 5 s | Browser retries up to five times over 15 s. Tested by killing the instance |
| App instance restarts for a release | The same | Update one at a time; Caddy skips it |
| Redis is down | Nothing | Per-instance limits; usage events are dropped and counted |
| Provider is down or slow | A plain message, words given back | 20 s and 25 s limits; no retry of paid replies |
| Provider fails while someone is at risk | A caring answer within about 8 s | Built-in reply, plus the help panel |
| Provider ends a long call | A short pause | Gemini warns first and resumes; context is compressed so calls can run past 15 minutes |
| Visitor's internet drops | "Reconnecting" | Same as a crash |

**Recovery targets.** Talks: nothing on the server to lose. Usage counts: up to everything in Redis may be lost, which is acceptable. Service: 10 s for a lost instance; 30 minutes for a lost host, by running the same compose file elsewhere.

**Two stages of redundancy.**

1. **One host**, as in [`deploy/`](../deploy/docker-compose.yml): two app instances, 40 calls. The host and Caddy are single points of failure. Right for a launch.
2. **Two zones**, before promising 99.9%: a managed load balancer with long WebSocket timeouts, five or more instances per zone, a managed Redis with a replica. Nothing in the app changes.

## 7. Scaling data

There is no server database, on purpose. If accounts or sync are ever added:

1. One PostgreSQL primary with a standby. Talks encrypted with a key per person.
2. Read replicas when reads pass about 70% of the primary.
3. Partition by month, then shard by person, which every query would already include. At 120,000 messages of 500 B a day that is 22 GB a year, so sharding is years away.

**Caching.** Model lists are kept 5 minutes per key, in memory, under a hash that changes at every start. Refused keys are never cached. Static files are revalidated by ETag.

**Queues.** Usage leaves the request path through a queue of 1,000 that drops when full, into a Redis stream capped at 100,000. Microphone audio has a 2-second queue per call that drops the oldest.

## 8. Operations

**Health.** `/healthz` says the process is alive. `/readyz` turns 503 when an instance is full, so new calls go elsewhere and open ones continue.

**Alerts**, in [`deploy/alert-rules.yml`](../deploy/alert-rules.yml):

| Alert | Fires when |
|---|---|
| InstanceDown | no metrics for 1 minute |
| ProviderFailing | over 5% of a provider's calls fail |
| OurFault | any internal error, or over 1% server errors |
| SlowReplies | p95 voice reply over 3 s for 10 minutes |
| SafetyCheckDown | over 5 failed checks in 10 minutes |
| InstructionsLeaking | the leak guard fires over 3 times in an hour |
| NearlyFull | over 70% of call capacity in use |

Logs are plain text with hashed visitors and keys scrubbed. There is no tracing: a request crosses one service of ours, so metrics by provider already show where time goes.

**Releases.** Build an image tagged with the commit. Replace one instance, make a real call on it, watch `OurFault` and `SlowReplies` for 10 minutes, then replace the other. To roll back, set `VERSION` to the previous tag and repeat.

## 9. Security

| Threat | Defence |
|---|---|
| Script injection stealing the key | No inline or third-party script, on the website or the app; model output is only ever set as text |
| Another site using a visitor's session | Origin checked on every call and POST |
| Keys in logs | Sent in headers or the first socket message, never URLs; a scrubber as backup |
| Flooding | 30 requests a minute and 3 calls per visitor; 20 calls per instance |
| Oversized or malformed input | Schemas with limits; errors never echo input |
| Prompt attacks | [AI safety design](ai-safety-design.md) |

## 10. Scorecard

Scored on the eight checks of the system-design review used at the start, when every row failed.

| Check | Before | Design | Built and checked today |
|---|---|---|---|
| Requirements listed | No | Yes, section 1 | Yes |
| Load estimated | No | Yes, section 2 | Yes, from measured cost per call |
| Everything redundant | No | Yes, stage 2 | **Partly**: app instances, yes; host and proxy, no |
| Database scaling defined | No | Yes, section 7 | Yes: none needed |
| Cache for repeated reads | No | Yes | Yes |
| Queues for background work | No | Yes | Yes |
| Monitoring and alerts | No | Yes | Yes: real Prometheus loaded all seven rules, and InstanceDown fired when an instance was killed |
| Deployment strategy | No | Yes | Proxy, two instances, limits and monitoring run together natively; the image itself is not yet built, as Docker isn't on this computer |
| **Score** | **0/10** | **10/10** | **Reaches 10 after stage 2 and a first container build** |

## 11. Open points

1. Who it is for: portfolio, a small group or the public. Stage 1 suits the first two.
2. A public launch needs a professional review of the crisis wording, in every language it is given in, and a legal review of the privacy page.
3. One instance has been tested full, with 20 real calls: all connected and spoke, and the 21st was turned away politely. More than one full instance is calculated, not tested.
4. The image is built by the deployment check workflow the first time it runs on GitHub.
