# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

People facing something hard (an exam, a setback, a decision) who want to talk it through and be encouraged, by voice or by typing, in the language they think in.

Open: the owner has not yet said whether this is mainly a portfolio piece, a tool for a small group, or a public product. The design supports all three; nothing in it depends on the answer.

## Product Purpose

A motivational companion you can talk to or type to. It asks what you are facing, listens, and answers with encouragement specific to your situation. Success is a person leaving the conversation with one next step they believe they can take.

## Positioning

You bring your own Gemini or OpenAI key. The app shows the voice models that key can really use, and keeps neither the key nor the conversation on its server.

## Operating Context

A website at `/` explains the product and plays recorded voices. The app is at `/app`. First visit there, one question at a time: choose a provider, enter a key, choose from the voice models that key can use, pick a voice by hearing it. Then converse. One conversation holds both speech and typed messages.

Used on a laptop or a phone, often alone, often in the evening, sometimes upset. A microphone is needed for voice and not for chat.

## Capabilities and Constraints

- Providers: Google Gemini and OpenAI. The person pays their own provider directly.
- The model list comes live from the provider, filtered to models that can hold a spoken conversation.
- The person can interrupt the companion by speaking.
- Keys: held in the browser tab, passed through the server in memory, never written to disk or logs.
- Conversations: saved only in the person's browser, and deletable there.
- Not therapy and not a crisis service. When someone appears to be at risk, the companion stops motivating and points them to human help.

## Evidence on Hand

None. There are no users, testimonials, measured outcomes or press. Do not invent any.

## Product Principles

1. Listen before encouraging.
2. Be specific to what the person said; never generic cheer.
3. Say plainly what happens to the key and the conversation.
4. Voice and text are one conversation.
5. Safety outranks motivation.

## Accessibility & Inclusion

WCAG 2.2 AA. Everything spoken also appears as text. Everything voice can do, typing can do. Works by keyboard alone and with reduced motion.
