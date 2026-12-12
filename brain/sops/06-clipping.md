# SOP Workflow 6 — Clipping branch (test from 12 Dec 2026)
Owner: clip-scout (Claude), clip-editor and clip-counter (code). Jim approves every clip before it goes online.

Why: paid clipping campaigns (Whop Content Rewards and similar) pay per 1,000 approved views for short clips
made from a brand's or creator's footage. It runs on a **separate YouTube channel**, never on Made or Broke,
so the main channel keeps its own identity and YPP chances.

1. **Campaign in:** Jim joins a campaign on Whop himself and sends the bot `/campagne <whop-link> <source-link> <$ per 1000>`.
   Only use footage the campaign provides or allows. Follow the campaign's own rules (tags, length, mentions).
2. **Source:** the server downloads the source (yt-dlp), transcribes it locally (faster-whisper, free).
3. **Pick (clip-scout, skill `clip-picker`):** choose up to 6 self-contained moments of 20–59 s with a strong
   first sentence. Each clip gets its **own hook** (max 7 words) and title. No misleading hooks, no claims the
   footage does not support, nothing that breaks POLICIES.
4. **Cut (clip-editor):** 9:16 with the original picture centred on a blurred copy, big burned-in captions,
   hook on top for the first 3 s. Max 3 clips per day are offered to Jim.
5. **Gate (Jim):** each clip arrives in Telegram with 🚀 Plaatsen / ❌ Overslaan. Only Jim's click publishes.
6. **Submit:** after posting the bot sends the YouTube link and the Whop link. Jim submits within 30 minutes
   (Whop has no submit API). He taps ✅ Ingediend so the dashboard knows.
7. **Count (clip-counter):** views are fetched daily (YouTube Data API, free). Expected payout =
   views / 1000 × rate × (1 − 10% fee). Best and worst hooks go to `data/clip_lessons.md`, which the clip-scout
   reads at the next pick (learning from real numbers).
8. **Limits:** Claude costs for clipping max €5 per month (own cap) inside the €90 monthly stop.
   After 14 days the branch pauses and Jim gets an evaluation; `/clipsdoor` continues.
