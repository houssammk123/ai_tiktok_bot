# AI TikTok Video Bot — Arabic Channel

Automated TikTok video generator that creates, narrates, and uploads Arabic educational/entertainment short videos.

## Features

- **14 Arabic content categories**: هل_تعلم, علم_نفس, صحة, غرائب, تاريخ, تكنولوجيا, قصص_مرعبة, أسرار_الأثرياء, رياضة, ألغاز, قصص_قصيرة, مقارنات, حيل_ذكية, مواقف_محرجة
- **AI script generation** via DeepSeek API (with fallback scripts)
- **Category-specific TTS voices** — different Arabic voice, speed, and pitch per category
- **SSML-enhanced speech** — dramatic pauses, emphasis on hooks, natural delivery
- **Pexels background images** — auto-fetched per segment with Ken Burns zoom
- **Premium cover thumbnails** — auto-generated with glow effects, badges, branding
- **Video effects** — hook intro, slide counter, gradient text bar, engagement prompts, CTA outro, subtitle bar, transition sounds
- **Arabic text rendering** — properly connected RTL text using arabic-reshaper + bidi
- **Auto-upload** to TikTok (Selenium) and YouTube Shorts
- **MongoDB** for deduplication and analytics
- **Background music** — auto-downloaded from Jamendo (free)
- **Retry queue** — failed uploads retried automatically
- **Smart scheduling** — 3 videos/day with analytics-weighted category selection

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API keys

Copy `.env.example` to `.env` and fill in your keys:

```bash
cp .env.example .env
```

Required keys:
- **DEEPSEEK_API_KEY** — [Get free key](https://platform.deepseek.com/)
- **PEXELS_API_KEY** — [Get free key](https://www.pexels.com/api/)

### 3. Install MongoDB (optional)

Used for deduplication. Falls back gracefully if not running.

### 4. Arabic fonts

Place Arabic-compatible `.ttf` fonts in `assets/fonts/`. The bot will auto-detect them.

## Usage

```bash
# Generate a single test video
python main.py --test

# Run the scheduler (3 videos/day)
python main.py --run

# Dry run (show content without generating video)
python main.py --dry-run

# Test specific category
python main.py --test --category قصص_مرعبة

# Login to YouTube (one-time)
python main.py --login-yt
```

## Project Structure

```
├── config.py              # All configuration (API keys, video settings, etc.)
├── content_generator.py   # AI script generation (14 categories + fallbacks)
├── tts_generator.py       # Text-to-speech (category-specific voices + SSML)
├── video_creator.py       # Video rendering (slideshow, effects, covers)
├── scheduler.py           # Daily scheduling + retry queue
├── main.py                # CLI entry point
├── mongodb_store.py       # Database for dedup + analytics
├── tiktok_uploader.py     # TikTok auto-upload (Selenium)
├── youtube_uploader.py    # YouTube Shorts upload
├── music_downloader.py    # Jamendo music downloader
├── tiktok_analytics.py    # TikTok analytics scraper
├── tiktok_live.py         # TikTok LIVE streaming
├── screen_live.py         # Screen-based LIVE streaming
├── browser_helper.py      # Selenium browser utilities
├── assets/
│   ├── fonts/             # Arabic fonts (.ttf)
│   └── music/             # Background music (.mp3)
├── output/                # Generated videos, audio, covers
├── logs/                  # Bot logs
├── .env.example           # Environment variable template
└── requirements.txt       # Python dependencies
```

## Content Categories

| Category | Arabic | Voice Style | Content |
|---|---|---|---|
| Did You Know | هل_تعلم | UAE clear | Fun educational facts |
| Psychology | علم_نفس | Saudi deep, slow | Human behavior, manipulation |
| Health | صحة | UAE trustworthy | Health tips, body facts |
| Strange | غرائب | Saudi mysterious | Weird world phenomena |
| History | تاريخ | Saudi storytelling | Historical events, civilizations |
| Technology | تكنولوجيا | UAE modern | AI, inventions, tech facts |
| Horror | قصص_مرعبة | Saudi deep, very slow | Scary stories, urban legends |
| Rich Secrets | أسرار_الأثرياء | UAE confident | Money habits, success tips |
| Sports | رياضة | Egyptian energetic | Football facts, records |
| Riddles | ألغاز | UAE/Saudi | Puzzles with dramatic reveal |
| Short Stories | قصص_قصيرة | Egyptian warm | Dramatic narratives |
| Comparisons | مقارنات | UAE factual | X vs Y with numbers |
| Life Hacks | حيل_ذكية | UAE/Egyptian | Practical tips |
| Awkward | مواقف_محرجة | Egyptian comedy | Relatable funny moments |

## License

MIT
