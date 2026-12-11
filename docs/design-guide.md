# WorkElate — UI/UX design study

Source: live homepage https://www.workelate.com, studied 2026-12-12 with the
`extract-design-system` method from skills.sh (arvindrk/extract-design-system):
computed styles and `:root` CSS variables were read from the rendered page.
WorkElate publishes no brand or design-guide page (`/brand`, `/design`,
`/press`, `/media-kit`, `/design-system`, `/styleguide` all 404), so everything
here comes from the shipped site. One page was studied; treat it as a strong
sample, not the whole product system.

## 1. Design direction in one line

An Apple-style product page (their own variables are prefixed `--ap-`) with one
brand colour, a deep teal, on white and Apple's light grey `#f5f5f7`. The
product UI itself is the hero image: real-looking mock windows (sheets, tasks,
mail drafts) do the explaining, not illustrations.

## 2. Color

| Role | Value | Notes |
|---|---|---|
| Ink (primary text) | `#1d1d1f` | Apple's near-black; never pure `#000` for text |
| Ink 2 | `#424245` | Secondary body |
| Grey (muted text) | `#6e6e73` | Captions, sub-labels |
| Line | `#d2d2d7` | Borders, outline buttons |
| Hairline | `#e8e8ed` | Dividers |
| Light surface | `#f5f5f7` | Alternating section background |
| **Teal (brand/accent)** | `#0f8083` | Primary buttons, links, highlighted words, focus ring |
| Teal dark (hover/pressed) | `#0b6366` | |
| Teal tint | `#e6f3f3` | Selected chip backgrounds |
| Navy | `#0a1a5c` | Chat bubble from the user in the demo |
| Success | `#1a8f4c` on `#e7f5ed` | "checked" ticks |
| Black section | `#000000` | One full-bleed dark section ("It asks first.") for drama |

Rules observed:
- **One accent.** Teal is the only saturated colour in the chrome. Product app
  icons carry the rest of the colour (pastel gradient squircles), so colour reads
  as "the product", not decoration.
- Accent words inside headings: "One client. **One folder.**" (second phrase in
  teal). Used in card titles, not in the big H2s.
- Leftover dark-theme tokens (`--ws-bg #07070c`, cyan→purple gradient) exist in
  CSS but are not used on the current homepage.

## 3. Typography

- **Font:** system stack only — `-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", "Segoe UI", Roboto, …`. No web font download. Mono: `ui-monospace, SFMono-Regular, Menlo`.
- **Weights:** 400 for body, 600 for every heading and button. 700 rarely. No 300/thin.

| Style | Size / line-height | Weight | Tracking |
|---|---|---|---|
| H1 hero | ~65.5px / 1.04 | 600 | −0.035em (−2.3px) |
| H2 section | ~57.3px / 1.06 | 600 | −0.03em |
| H2 small | ~34.8px / 1.1 | 600 | −0.025em |
| H3 card title | 21px / 1.25 | 600 | −0.015em |
| Lead / body large | 17–21px / 1.5 | 400 | normal |
| Body | 15px / 1.5 | 400 | normal |
| UI small | 13–14px / 1.5 | 400–600 | normal |
| Caption / mock UI | 12px / 1.34–1.5 | 400 | normal |
| Eyebrow (FAQ blog list) | ~11–12px, UPPERCASE, wide tracking, teal | 600 | +0.08em |

Rules observed: headings are tight (negative tracking scales with size), body
is loose (1.5). Headlines are **short declaratives with full stops**:
"Done. And checked." "It asks first." "Your day, sorted."

## 4. Spacing and layout

- Base unit 4px; most-used values 8, 12, 16, 20, 28, 32, 40. Gaps are mostly 8px.
- Section padding: `clamp(88px, 10vw, 140px)`; desktop sections land at 120px top/bottom.
- Gutter 24px. Content widths: 1280px main, 1440px outer, 760/900px for text blocks, ~600–620px for centred copy.
- Nav: 52–64px tall, translucent white (`rgba(251,251,253,.96)`), sticky.
- Section rhythm alternates white → `#f5f5f7` → white, with one black section. Backgrounds change; borders between sections are not used.

## 5. Shape, depth, motion

- **Radius:** pill for every button and chip (`980px`/`999px`); cards 22px (`--ws-radius`), large cards 28px, mock windows 18px, inner tiles 12–14px, small controls 8px.
- **Shadows** always pair a 1px hairline ring with a soft, negatively spread drop shadow:
  - small: `0 0 0 1px rgba(0,0,0,.04), 0 10px 20px -16px rgba(0,0,0,.3)`
  - medium: `0 0 0 1px rgba(0,0,0,.05), 0 20px 36px -22px rgba(0,0,0,.3)`
  - large (hero window): `0 0 0 1px rgba(0,0,0,.05), 0 2px 6px rgba(0,0,0,.04), 0 50px 100px -40px rgba(0,0,0,.32)`
- Focus/selected: `0 0 0 2px #0f8083` ring.
- Easing token `cubic-bezier(.25,.1,.25,1)` (CSS `ease`). The hero runs a scripted demo: prompt chips you can click, which play out Chief's steps with ticks.

## 6. Components

- **Primary button:** teal fill, white text, pill, 40px (nav) / 44px (hero) tall, 20–22px side padding, 15–17px text.
- **Secondary button:** transparent, 1px teal border, teal text, same pill and size.
- **Dark button (in product mocks):** `#1d1d1f` fill pill ("Send"), with a grey pill beside it ("Edit").
- **Chips:** white pill with 1px `#d2d2d7` border; selected = teal tint fill + teal border.
- **Feature card:** `#f5f5f7` or white panel, 28px radius, H3 with teal second phrase, a mini product mock inside.
- **Mock window:** browser chrome with three grey dots and a centred URL (`app.workelate.com`), 18px radius, large shadow.
- **Status pill:** small icon + teal text ("Waiting for your yes").
- **App icon row:** 11 pastel gradient squircles with a 12px label below.
- **FAQ:** two columns — left, a "What is WorkElate?" summary plus a list of blog posts with teal uppercase eyebrows; right, a hairline-separated accordion with +/− icons.
- **Check list strip:** teal check icon + 13–14px text, in a row ("Acts in every app · Asks before it sends · …").

## 7. UX patterns worth borrowing

1. **Show, don't describe.** Every claim has a working mini-mock under it. The hero is interactive (click a request, watch it happen).
2. **Trust as the headline.** The copy is about control: "It asks first", "It checks its work", a draft waiting for "your yes". The UI shows confirmation states, not just results.
3. **Two CTAs, always the same pair:** "Start free" (filled) + "Book a demo" (outline).
4. **Short, rhythmic copy.** 2–4 word headlines, one-sentence leads.
5. **Restraint.** One font family, one accent, two weights, no gradients or stock imagery in the chrome.
6. **A single dark section** in the middle of the page to break the rhythm and spotlight the most important idea.

## 8. Starter tokens (CSS)

```css
:root {
  --ink: #1d1d1f;
  --ink-2: #424245;
  --grey: #6e6e73;
  --line: #d2d2d7;
  --hair: #e8e8ed;
  --surface: #ffffff;
  --surface-2: #f5f5f7;
  --accent: #0f8083;
  --accent-strong: #0b6366;
  --accent-tint: #e6f3f3;
  --navy: #0a1a5c;
  --success: #1a8f4c;
  --success-tint: #e7f5ed;

  --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text",
    "Inter", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, Menlo, monospace;

  --fs-display: clamp(44px, 5.5vw, 66px);
  --fs-h2: clamp(36px, 4.6vw, 57px);
  --fs-h3: 21px;
  --fs-lead: 17px;
  --fs-body: 15px;
  --fs-small: 13px;
  --fs-caption: 12px;

  --radius-sm: 8px;
  --radius-md: 14px;
  --radius-win: 18px;
  --radius: 22px;
  --radius-lg: 28px;
  --radius-pill: 980px;

  --shadow-sm: 0 0 0 1px rgb(0 0 0 / .04), 0 10px 20px -16px rgb(0 0 0 / .3);
  --shadow-md: 0 0 0 1px rgb(0 0 0 / .05), 0 20px 36px -22px rgb(0 0 0 / .3);
  --shadow-lg: 0 0 0 1px rgb(0 0 0 / .05), 0 2px 6px rgb(0 0 0 / .04),
    0 50px 100px -40px rgb(0 0 0 / .32);
  --ring: 0 0 0 2px var(--accent);

  --section-y: clamp(88px, 10vw, 140px);
  --gutter: 24px;
  --container: 1280px;
  --ease: cubic-bezier(.25, .1, .25, 1);
}
```

## Caveats

- One page studied; product pages, pricing and the app itself may differ.
- Sizes like 57.344px / 65.536px are fluid `clamp()` results at the capture viewport, rounded above.
- The page is Apple-derived in palette and type; copying it wholesale would read as Apple-like rather than as your own brand. Borrow the principles (restraint, one accent, product-as-hero, trust copy) more than the exact values.
