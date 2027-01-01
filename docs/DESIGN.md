# Design

## Direction

**Voice first, with Apple's restraint.** Chosen by the owner on 1 January 2027, after two versions that kept the usual AI layout (form, side list, chat bubbles) were rejected.

Three rules follow:

1. **Words are the interface.** Questions, choices and replies are large type. No cards, bubbles, sidebars or boxed options.
2. **One thing at a time.** Each setup question fills the screen. In a call there are words, a sky and one bar.
3. **Colour means you are in a call.** Everything else is black on white, or white on black after dark.

## Signature: words that hear

The typeface is the animation. Everything that moves answers a person or a voice.

| Motion | Answers | Code |
|---|---|---|
| Headline letters swell | Your pointer | `shared/motion/live-type.js` |
| A voice's name ripples as it speaks | That voice's loudness | the same |
| Words light and spring up as they are heard, then ride the sound | The companion's voice | `shared/motion/spoken-words.js` |
| The night sky warms and lifts | The voice, your pointer, and how long you have talked | `shared/motion/daybreak.js` |
| The call opens out of its button | Your press | `app/src/motion/page-motion.js` |
| Buttons lean toward you | Your pointer | the same |

References: pointer-reactive variable type ([Variable Type](https://www.framer.com/marketplace/components/variable-type/), [Text Pressure](https://www.framer.com/community/marketplace/components/text-pressuree/)), sound-driven type ([RCA Records](https://www.webbyawards.com/crafted-with-code/rca-records)), and synced lyrics ([a recreation](https://gist.github.com/mageshsridhar/4fafe577c339c2f5839170a53393c130)). Ideas only; no code was taken.

With reduced motion, letters and words stand still, the sky is a single frame and the call opens at once. Nothing is hidden or lost.

## Colour

Values are in `frontend/shared/design-tokens.css`. Light and dark follow the device.

| Token | Light | Dark | In a call | Role |
|---|---|---|---|---|
| `--room` | `#ffffff` | `#0b0b0c` | `#070d14` | background |
| `--ink` | `#0b0b0c` | `#f5f5f7` | `#ffffff` | words in focus |
| `--soft` | `#5f6166` | `#a5a7ad` | `#d6d8dc` | supporting text, your own words |
| `--faint` | `#83858b` | `#72747a` | white at 60% | large text only: words still to come, choices not picked |
| `--strong` | `#0b0b0c` | `#f5f5f7` | `#ffffff` | the main button |
| `--alert` | `#c02617` | `#ff9d8c` | `#ffc0b3` | errors |
| `--help` | `#ffe9cf` | `#33200e` | as device | help panel |

**The sky** runs night, slate, mist, clay, peach, cream. It must read as dawn. An earlier grade of red and orange read as fire, which is wrong for someone in distress. Never violet.

## Type

Mona Sans, self-hosted, for its weight (200 to 900) and width (75 to 125) axes. Anek Devanagari for Hindi. Other scripts use the device's fonts. Both are under the SIL Open Font License.

| Use | Size |
|---|---|
| Website headline | up to 212px |
| App questions | 40 to 88px |
| The companion's words | 32 to 68px; long replies 25 to 44px |
| Your words | 21 to 30px, regular weight |
| Body | 17 to 19px |

Headlines are 600 with tight tracking. Text is 400 or 500.

## Controls

- **Main action:** a black pill, once per view.
- **Everything else:** underlined text.
- **Choices:** large words, faint until pointed at or picked. Native buttons and radios underneath.
- **Call bar:** voice, time, status, a trace of your own voice, Mute, Type, End call. Red appears only on End call.
