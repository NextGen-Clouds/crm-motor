---
name: piston-instagram
description: Write hooks, cover text, reel scripts and captions for Piston's Instagram (@piston.labs), and build the reel/cover files. Use for ANY Piston Instagram post, reel, story, cover, caption or content idea. Holds the hook formula taken from the page's own best and worst posts, the audience, brand rules and the reel build steps.
---

# Piston Instagram content

Audience: Iranian motorcycle repair shop owners and mechanics, mostly 20-30 years old, scrolling fast.
Reply to the user in short, simple Persian.

## 1. What the page's own numbers say (insights, Dec 2026)

| Reel | Views | Skip rate | Avg watch | Share / Save rate | Follows | Hook ends with |
|---|---|---|---|---|---|---|
| «اول تأیید، بعد آچار.» | 30,385 | **23.3%** | 13s | 0.7% / 2.0% | 187 | . (slogan) |
| «استاد! این خط نبود!» | 17,738 | **16.8%** | 15s | 0.2% / 0.7% | 26 | ! (overheard) |
| «مشتری‌هاتو برگردون!» | 10,634 | **24.9%** | 11s | 0.7% / 2.3% | 44 | ! (command) |
| «رمز گوشیتو به شاگردت دادی؟» | 1,743 | **28.2%** | 15s | 0.3% / 1.1% | 3 | ? (question) |
| «استاد، آماده شد؟» | 1,523 | **32.3%** | 12s | **1.5% / 2.4%** | 11 | ? (question) |
| «لنت داریم؟ فکر کنم...» | 284 | n/a | n/a | n/a | n/a | ? (question, no face) |

What this shows:
- **Skip rate decides reach.** Instagram ranks it first. Under ~25% the reel went to non-followers (98-99.6%);
  at 28-32% it stalled within the first hour (the «آماده شد؟» reel was 19.5% followers: it never broke out).
- The lowest skip rate (16.8%) got 17.7K even with weak share/save rates: the first frame matters more than the rest.
- **Content quality alone does not save it.** «آماده شد؟» had the best share/like/save rates of all and still
  died at 1.5K, because a third of people skipped in the first seconds.
- **Every flop is a question; every winner is a statement or exclamation.** Small sample (6), but consistent.
- **Face looking at the camera** with a clear expression (30K) beats a face looking away or on the phone (1.5K)
  and beats a phone mockup or product (1.7K, 284).
- People watch 11-15 s on average and the 27-30 s reels lose almost everyone at the end: aim for 15-20 s.
- Audience: 18-34 is ~75-80%; 13-17 is 6-13%. Reach is from the Reels tab (~75%) and Explore (~16-26%).

Update this table when the user sends new insights.

## 2. Hook rules (check every hook against all of them)

1. **2 lines, max ~7 words total.** Line 1 white, line 2 orange. Readable in 1 second.
2. **Spoken Persian, shop slang** (استاد، شاگرد، اوستا، داداش، نسیه، کارت). Never formal words or app words
   (سامانه، مدیریت، نرم‌افزار، قابلیت، امکانات) in the hook.
3. **A statement or exclamation, never a question** (all question hooks flopped, see section 1).
   **One of these shapes:**
   - **Overheard line**: a sentence the mechanic hears daily, in quotes. «استاد! این خط نبود!»
   - **Shop rule / slogan**: short, rhythmic, sounds like workshop wisdom. «اول تأیید، بعد آچار.»
   - **Direct command + gain**: «مشتری‌هاتو برگردون!»
   - **Uncomfortable truth / call-out**: «نصف نسیه‌هات دیگه برنمی‌گرده.»
   - **Pattern break**: something unexpected or a little funny that makes them stop.
4. **Tension or a feeling** (anger, shame, money lost, pride). A neutral question = dead hook.
5. **No product name, no logo, no feature in the hook.** Piston shows up only after the hook pays off.
6. **A real-looking person's face** (Iranian mechanic or rider, 20-40, emotion visible) fills the cover.
   Object-only or phone-only covers flop.
7. Would a mechanic **send it to a friend** or **comment "دقیقاً"**? If not, rewrite.

Always write **10 hooks**, score each 1-10 against the rules, and show the top 3 to the user with one line why.

## 3. Reel structure (15-20 s)

| Time | Part |
|---|---|
| 0-2 s | Hook: face looking at the camera + the 2-line text, on the first frame (no fade-in, no logo intro, slight motion/zoom) |
| 2-8 s | The pain: the situation everyone knows, short text beats |
| 8-18 s | The fix: real app screen recording from the demo shop, finger taps, one feature only |
| 18-25 s | Payoff line + CTA: «دموی رایگان: لینک بیو» or «کامنت بذار "دمو"» |

Text on screen changes every 1.5-2.5 s. Captions must read without sound.

## 4. Caption

- First line = the hook again or a stronger twist (it shows above "more").
- 2-4 short lines, one question to drive comments («تو هم شده؟ کامنت کن 👇»).
- 4-6 hashtags: #تعمیرگاه_موتور #تعمیرکار_موتور #موتورسیکلت #نرم_افزار_تعمیرگاه #پیستون

## 5. Covers / photos

Claude cannot make photoreal people here. For each post, write an image prompt (English) the user can
run in an image tool: Iranian mechanic, specific emotion, real workshop in Iran, motorcycle model common
in Iran (Honda 125, Pulsar, Click), warm light, 9:16, empty top/bottom third for text, no text in the image.
When the user sends the photo, add the text layer with the brand layout (below).

## 6. Brand and layout

- Colors: orange `#f97316` / `#ea580c`, navy `#0f172a`, light `#f6f7fb`. Font: Vazirmatn (`crm/static/crm/fonts/`).
- Small «پیستون» tag + logo (`crm/static/crm/logo.svg`) in a top corner, never big.
- Hook text bottom third, heavy weight, line 2 orange, dark gradient behind it.
- Safe area: keep text out of the top 250 px and bottom 350 px of 1080x1920; 60 px side margins.
- Reel: 1080x1920 MP4, H.264, 30 fps, under ~30 s. Cover: 1080x1920 (grid crops to 1080x1350, keep text in it).
- Previous kit: `docs/brand/instagram/`, tutorial clips: `crm/static/site/video/`.

## 7. Hard rules

- Only demo data: record from a local dev server with `python manage.py create_tenant demo --demo` (or `seed_demo`).
- Never show or name the main pilot shop or any real shop, and never name competitors.
- No fake testimonials, user counts or results. Real numbers only if the user gives them.
- Free trial length is a setting (`crm/sitecfg.py`, default `trial_days` 7, changeable in the panel): ask before quoting it.
- Demo link: `pistonlabs.ir/demo`. Site: `pistonlabs.ir`. Instagram: `@piston.labs`.
- Deliver files with SendUserFile. Never push to `claude/v3-accounting-inventory-redesign`.

## 8. Other skills (ig-* pack and plugins)

The `ig-*` skills in `.claude/skills/` come from Jakeschincariol/instagram-agent-skill (MIT).
Before using them, copy the voice file: `mkdir -p ~/.claude/instagram && cp .claude/instagram/voice.md ~/.claude/instagram/`.

- Useful: `ig-reel/hooks.json` (26 hook formulas), the Reel shape, `ig-plan`, `ig-carousel`, `ig-story`,
  `ig-caption` structure, `ig-viral` method (ranking by multiple over each account's median).
- **Their Python scorers are English-only** (`hookscore.py` gives Persian hooks ~8/100 no matter what;
  `detect.py`/`humanize.py` look for English AI words). Do not show those scores for Persian text.
  Score Persian hooks with section 2 above instead.
- Their safe zone (nothing above y=230 or below y=1440, right 230 px clear on 1080x1920) is stricter
  than section 6: use theirs for the hook card.
- Their files under `~/.claude/instagram/` (log.md, swipe.md) are lost when the cloud session ends;
  copy anything worth keeping to `.claude/instagram/` on branch `claude/instagram-content`.
- If the Social Media Skills / Marketing plugins are enabled, use them for raw ideas too.

Everything from these sources goes through sections 1-2 above: they are generic and English,
this file is what works for this page.
