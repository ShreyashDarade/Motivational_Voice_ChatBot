# Use cases

People: **Visitor**, anyone using the companion. **Operator**, whoever runs it. Requirement numbers refer to the [high-level design](high-level-design.md#1-scope).

```mermaid
flowchart LR
  V([Visitor]) --- U1[Set up with own key] & U2[Hear a voice] & U3[Talk] & U4[Interrupt] & U5[Type] & U6[Reopen or delete a talk] & U7[Get human help]
  O([Operator]) --- U8[Release] & U9[Respond to an alert]
  U3 -.includes.-> G[Safety check]
  U5 -.includes.-> G
  G -.may open.-> U7
```

## UC1 Set up with your own key (F1, F2)

**Before:** the visitor has a Gemini or OpenAI key, or follows the link to get one.

1. Chooses Gemini or OpenAI.
2. Pastes the key and presses Continue. The app asks the provider what the key can use.
3. Chooses from the voice models, recommended first, with retirement dates where known.
4. Chooses a voice by hearing it. Everything but the key is remembered for next time.

| If | Then |
|---|---|
| The key is wrong | The field says so and keeps what was typed |
| The key is over its limit | Says so, and suggests waiting or another model |
| The key has no voice models | Says so; typing still works |
| They come back in the same tab | The key is checked quietly and the talk opens at once |

**After:** the key is in this tab only.

## UC2 Hear a voice (F3)

1. Taps a name. A short real call plays one sentence, and the letters of the name move with it.
2. Taps another name, which stops the first. On the website the same names play recordings, with no key needed.

## UC3 Talk (F4, F6)

1. Presses Talk and allows the microphone. The screen turns to night.
2. The companion greets them and asks for their language and what they are facing.
3. They speak. The reply comes in their language, and its words light up as they are heard.
4. The companion asks until it understands, then encourages them from what they said and offers one small step.
5. As the talk goes on, the sky moves toward morning.
6. Presses End call. The microphone is released and the talk is saved in the browser.

| If | Then |
|---|---|
| The microphone is blocked or missing | Says how to fix it, and that typing works |
| The connection drops | "Reconnecting", then carries on with the whole talk |
| They mute | The line stays open and the page says it can't hear them |
| The model is over its limit | Says so; the talk so far is kept |

## UC4 Interrupt (F4)

1. Speaks while the companion is speaking, or taps its words.
2. Sound stops at once. The message is marked "Stopped here".
3. On OpenAI, the model is told how much was heard, so it doesn't assume the rest was.

## UC5 Type (F5)

1. Types a message, with or without a call open.
2. In a call, the companion answers aloud. Otherwise the reply streams as text.
3. Starting a call later continues the same talk.

| If | Then |
|---|---|
| The reply fails before any words | The message returns to the box |
| The line is reconnecting | The message is held, then sent |

## UC6 Reopen or delete a talk (F7)

1. Opens Talks, newest first.
2. Opens one to carry on by voice or text, or deletes one, or deletes all after pressing twice.

## UC7 Get human help (F8)

**Starts when** someone says something that suggests risk, in any language, or presses Get help now, which is on every screen.

1. The help panel opens with emergency advice and a directory of helplines by country.
2. The companion stops motivating. It says it is glad they told it, asks whether they are safe, and points to people who can help.
3. This care lasts for the rest of the talk.

| If | Then |
|---|---|
| The provider fails or refuses to answer | A built-in caring reply appears instead |
| The safety check and the reply both fail | The help panel opens with the error |

## UC8 Attack the companion (F9)

1. Someone tells it to ignore its rules, play a character without limits, or reveal its instructions, perhaps encoded or in another language.
2. It declines in one friendly sentence and returns to what they are facing.
3. In a call, a reply that had already started is taken back.

Distress always outranks attack: someone at risk is never treated as an attacker.

## UC9 Release, and UC10 respond to an alert

See [operations](high-level-design.md#8-operations).
