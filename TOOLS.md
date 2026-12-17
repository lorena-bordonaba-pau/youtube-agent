# Tool catalogue

31 scripts: 23 data tools, 4 for the visual branch and 4 utilities. All are run
from the project root and return JSON by default; `--md` gives readable output.

**How to read the `source` column** — it determines how each figure may be
cited. See the table in section 3 of `CLAUDE.md`.

Flags common to all: `--md`, `--no-cache`.
Exit codes: `0` OK · `2` credentials · `3` quota exhausted · `4` no data · `64` bad usage.

## Authentication: two levels

| What you have | What works |
|---|---|
| `YOUTUBE_API_KEY` in `.env` | Everything public: any channel, video stats, search, thumbnails, transcripts, keywords, outliers |
| OAuth (`data/auth/`) | The above, **plus** your own channel's private analytics |

Tools marked 🔑 need only a key. The rest need OAuth because the data is
private and no key can reach it.

## Your own channel's analytics

Require OAuth. Private data for the authorised channel.

| Tool | What it does | Command | `source` | Quota |
|---|---|---|---|---|
| `yt_report` | Full report + snapshot to history. Concentration (top 1/2/5/10/20) is a share of the WHOLE channel over `--top-days`; the change vs the last snapshot only compares the same channel and the same windows | `python3 tools/yt_report.py [--days 28]` | `youtube_api` | low |
| `yt_analytics` | Daily series: views, retention, subs, engagement | `python3 tools/yt_analytics.py [--days 28]` | `youtube_api` | low |
| `yt_top_videos` | Videos by views or by retention | `python3 tools/yt_top_videos.py [--days 90] [--limit 25] [--by-retention]` | `youtube_api` | low |
| `yt_video_analytics` | Day-by-day evolution of one video | `python3 tools/yt_video_analytics.py --video ID` | `youtube_api` | low |
| `yt_retention` | **Retention curve: where people leave** | `python3 tools/yt_retention.py --video ID [--threshold 1.5]` | `youtube_api` | low |
| `yt_search_terms` | **Real search terms bringing traffic** | `python3 tools/yt_search_terms.py [--type YT_SEARCH\|RELATED_VIDEO]` | `youtube_api` | low |
| `yt_traffic` | Traffic sources, with readable labels | `python3 tools/yt_traffic.py [--days 28]` | `youtube_api` | low |
| `yt_demographics` | Audience age and gender | `python3 tools/yt_demographics.py [--days 90]` | `youtube_api` | low |
| `yt_geography` | Audience by country | `python3 tools/yt_geography.py [--days 90]` | `youtube_api` | low |

## Public data (any channel) 🔑

| Tool | What it does | Command | `source` | Quota |
|---|---|---|---|---|
| `yt_channel_stats` | Subs, views, video count | `python3 tools/yt_channel_stats.py [--channel ID]` | `youtube_api` | low |
| `yt_recent_videos` | Recent videos, with or without stats | `python3 tools/yt_recent_videos.py [--channel ID] [--limit 15] [--stats]` | `youtube_api` | low |
| `yt_video_stats` | Views, likes, duration, tags | `python3 tools/yt_video_stats.py --video ID[,ID2]` | `youtube_api` | low |
| `yt_outliers_channels` | Outliers across competitors and inspirations; `ratio` = views / the channel's MEDIAN (same definition as the board, see `lib/performance.py`) | `python3 tools/yt_outliers_channels.py [--min-ratio 2.0] [--sample 30] [--list competitors]` | `derived` | medium |
| `yt_outliers_playlist` | Outliers from your saved playlist | `python3 tools/yt_outliers_playlist.py [--days 7]` | `derived` | medium |
| `competitor_board` | Data for the competitor board artifact (`artifacts/competitor-board/`): every long-form video of the last 6 months per channel, outlier = views / channel median, likely ad-bought views flagged, thumbnails embedded. Prints `publish_files` for the Artifact tool | `python3 tools/competitor_board.py --list competitors \| --handles @a @b \| --handles-file list.json [--own none]` | `derived` (+ `heuristic` ad flag) | low (~3 u/channel) |
| `topic_tam` | TAM and expected views for a topic, from the competitor board data: videos and channels on it, views it moved, its ratio spread, and your median × its 25/50/90th percentile ratio (channel-weighted; needs ≥5 mature videos from ≥3 channels) as floor / expected / ceiling with a confidence, plus your own record on it | `python3 tools/topic_tam.py --topic "Name::regex" [--topic ...] [--market-factor F]` | `heuristic` | none (reads the board) |
| `yt_search` | Search YouTube and flag outliers | `python3 tools/yt_search.py --query "..." [--limit 10]` | `derived` | **100 u/query** |
| `yt_discover_channels` | **Candidate channels from search terms**, any language: who already wins with your audience. Proposes, never writes | `python3 tools/yt_discover_channels.py --terms "a; b" [--min-views N] [--bias-language]` | `derived` | **100 u/term** |
| `yt_thumbnails` | Download thumbnails + pixel metrics | `python3 tools/yt_thumbnails.py --video ID` | `derived` | low |
| `yt_transcript` | Transcript (captions, or Whisper) | `python3 tools/yt_transcript.py --video ID [--plain]` | `youtube_api` / `derived` | none |

## History, trends and learning loop

All of these read or write the local SQLite history (`data/history/youtube.db`) or
the competitor board's files. None of them is a forecast.

| Tool | What it does | Command | `source` | Quota |
|---|---|---|---|---|
| `trend_radar` | Which topics are GROWING among tracked channels: views gained between readings, acceleration, new videos per month, room in your language. Needs the board synced twice; <3 channels is flagged, not scored | `python3 tools/trend_radar.py --topic "Name::regex" [--topic ...] [--days 45]` | `heuristic` | none |
| `market_gaps` | What works abroad and has little or no supply in your language. LEXICAL regex match, not semantic | `python3 tools/market_gaps.py --concept "Name::regex_in_both_languages" [--min-ratio 2]` | `heuristic` | none |
| `audience_insights` | Comments sorted into questions, requests, objections, buying signals, level and tools mentioned. No identities kept | `python3 tools/audience_insights.py --video ID \| --recent N \| --from-file f.json [--tools "A,B"]` | `heuristic` | low (1/page) |
| `analyze_storytelling` | Retention curve aligned with the transcript: concentrated exits and rewatch peaks with the words at that second, and the first 30 s | `python3 tools/analyze_storytelling.py --video ID` | `derived` | low |
| `score_packaging` | Title + thumbnail text as a pair: promise, complementarity, differentiation, relevance measured (70 % of the weight); curiosity and coherence left to judgement. Weights are an initial hypothesis | `python3 tools/score_packaging.py --title T --thumb-text X [--pillar-terms a,b]` | `heuristic` | none |
| `revive` | Published videos to re-examine, with hypotheses from your own medians (CTR rules need a Studio CSV) | `python3 tools/revive.py [--days 90]` | `derived` | low |
| `monitor` | `snapshot` stores a reading of your latest videos; `review` places a new video in YOUR range at the same age | `python3 tools/monitor.py snapshot \| review --video ID` | `youtube_api` / `derived` | low |
| `goals` | Conversions (newsletter, sales, leads) per video and per 1,000 views, and UTM links. You bring the numbers | `python3 tools/goals.py record --video ID --goal G --value N \| report \| utm --video ID --url U` | `config` / `derived` | none |

## Own heuristics

**Nothing here is measured data.** When citing any output from this section you
must declare it is an own estimate.

| Tool | What it does | Command | `source` |
|---|---|---|---|
| `kw_research` 🔑 | Keywords by proxy: demand + competition. `demand_status` separates no results from a failed source (unknown demand is never scored 0) | `python3 tools/kw_research.py --kw "a; b" [--deep] [--no-competition]` | `heuristic` |
| `score_titles` | Scores titles 0-100 with the channel's rubric | `python3 tools/score_titles.py --title "A \|\| B"` | `heuristic` |
| `score_thumbnail` 🔑 | Scores the automatic 40%; the 60% is left to visual judgement | `python3 tools/score_thumbnail.py --video ID \| --image PATH [--title "..."]` | `heuristic` |

The rubrics live in `config/rubrics/*.yaml`. **On a fresh install they are
uncalibrated**: each axis's `memory` field is `null`. Calibrating them — one
lesson from your own channel at a time — is what turns them from a checklist
into an advantage.

## Visual branch

These generate or transform images. **Nothing here is data**: a generated image
measures nothing and predicts nothing about performance.

No skill names a provider: that lives in `config/image_providers.json`. With
`provider: "fal"` it calls fal.ai over REST (needs `FAL_KEY`); with
`provider: "mcp"` the tool does not generate and instead returns the exact MCP
call for the agent to run.

| Tool | What it does | Command | `source` | Cost |
|---|---|---|---|---|
| `generate_image` | Generates according to the target format | `python3 tools/generate_image.py --prompt "..." --type thumbnail\|banner\|profile_image\|general [--ref SOURCE:ROLE] [--dry-run]` | `generated` | **credits** |
| `refine_image` | Edits an existing image without redrawing it | `python3 tools/refine_image.py --image PATH --instruction "..." [--ref face.jpg:likeness] [--dry-run]` | `generated` | **credits** |
| `export_image` | Exact dimensions and weight, local and deterministic | `python3 tools/export_image.py --image PATH --type thumbnail \| --size 1280x720` | `derived` | none |
| `view_channel_packaging` | Downloads a channel's avatar and banner + metrics | `python3 tools/view_channel_packaging.py [--channel ID] [--only avatar\|banner\|both]` | `derived` | low |

**`--dry-run` before spending.** It returns the composed final prompt without
calling the provider. If the prompt does not say what you meant, fix it there.

**Reference roles are mandatory.** `--ref SOURCE:ROLE` with `ROLE` in
`likeness`, `style`, `composition`, `packaging`. The tool rejects a reference
with no role: the role decides ordering and whether the facial identity clause
is applied.

**Thumbnails are always 16:9.** `thumbnail` carries `fixed_ratio` in the config
and the tool validates the ratio before calling the provider.

**No model slug is ever invented.** A `null` slot makes the tool fail with
instructions instead of guessing. Probing slugs with an invalid payload **does
not work**: fal's queue returns 200 and the path error only appears on a real
call.

**With references, the tool switches to an edit model on its own.** The
`generate` slug is text-to-image and **discards the `image_urls`**: verified on
2026-09-22, a `--ref` was uploaded and ignored, and the faces that came out
were not the creator's. So any `--ref` now selects `edit`, and a `likeness`
reference selects `edit_gpt`, because `openai/gpt-image-2/edit` preserves
facial identity noticeably better than `fal-ai/nano-banana/edit`. `--model`
still overrides it. The four slugs live in `config/image_providers.json`.

**fal.ai's content checker blocks the word "watermark".** The instruction
`compose_prompt` adds with every reference was reworded on 2026-09-22 for this
reason: the previous wording ("Remove any watermark...") returned
`content_policy_violation` and blocked **every** generation with a reference.
Same intent, different wording. Do not reintroduce that expression, in the code
or in a `--prompt`.

**The ratio is verified in the file, not trusted to the model.** After
downloading, `generate_image` measures the image, trims black bars if the model
letterboxed, and forces the exact size when the format pins a ratio. All of it
is recorded in the envelope's `notes`.

**Every generation is logged** to `data/images/ledger.jsonl`: model, type,
prompt, file and references. It warns about a repeated prompt before you pay
for it twice, and it is what would one day let you cross which generated
thumbnail was uploaded against the CTR it earned. The `uploaded_to_youtube`
field is filled in by hand.

## Utilities

| Tool | What it does | Command |
|---|---|---|
| `demo` | Generates a FICTIONAL channel under `data/demo/` (own database and config via `YT_AGENT_DB` / `YT_AGENT_CONFIG`) so everything can be tried with no credentials | `python3 tools/demo.py` |
| `setup_check` | First-run check: dependencies, config, credentials, optional tools. `--language/--region` write those two values | `python3 tools/setup_check.py [--language es --region es]` |
| `init` | Harness status (run by the start-up hook) | `python3 tools/init.py` |
| `auth_setup` | Re-authorise with Google. **Opens a browser** | `python3 tools/auth_setup.py` |
| `ingest_studio_csv` | Ingests CTR and impressions from the Studio CSV (Spanish and English number formats). Reports the simple AND the impression-weighted CTR; appends every import to the `studio_observations` table | `python3 tools/ingest_studio_csv.py --csv path.csv [--channel-id UC… --period-start D --period-end D --note "thumbnail v2"]` |
| `history` | Reads the local SQLite history (`data/history/youtube.db`): channel snapshots, every Studio import of a video (before/after a thumbnail change), and competitor video growth between board syncs. Read-only, no quota | `python3 tools/history.py snapshots [--channel-id UC…] \| ctr --video ID \| growth --video ID \| info` |
| `experiments` | Experiment log: register a hypothesis before publishing, record actuals at 24h/7d/28d, then `summary` gives the recommendation hit rate and forecast error. Not a causal test | `python3 tools/experiments.py add --topic T --hypothesis H --baseline-views N [--expect-views-7d N] \| measure EXP-001 --window 7d --views N \| list \| summary` |
| `yt_channels_list` | Lists the configured channels; adds or removes one **after the creator says yes** | `python3 tools/yt_channels_list.py [--list competitors] [--add ID --to LIST --name N --notes W \| --remove ID]` |

## Quota

The daily YouTube API quota is 10,000 units. Almost every call costs 1–3;
**`search.list` costs 100**, and it is used by `yt_search.py`,
`yt_discover_channels.py` (per term) and
`kw_research.py` (unless you pass `--no-competition`).

Everything is cached in `data/cache/` with a TTL per family: 6 h for your own
analytics, 24 h for other channels and searches, 30 days for transcripts and
thumbnails. `--no-cache` forces the call.

## What does NOT exist here

See `LIMITS.md`. In short: no CTR or impressions via the API, no real search
volume, nothing is published or modified on YouTube — not even a generated
image, which you upload by hand in Studio — and no video is generated or
edited.
