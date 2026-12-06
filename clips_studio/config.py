"""clips-studio settings. Everything you might want to tweak lives here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK_DIR = ROOT / "work"          # scratch downloads (gitignored)
OUT_DIR = ROOT / "out"            # finished clips (gitignored, uploaded as artifacts)
STATE_FILE = ROOT / "state" / "used.json"

# ── Sources ────────────────────────────────────────────────────────────
# kind="twitch":  top viewer-made clips from the last CLIP_RANGE (already highlights)
# kind="youtube": recent streams/videos; the highlight is found by audio analysis
# Rotation picks the least-recently-used sources each day. Add/remove freely;
# a source that fails (renamed, offline, blocked) is skipped for that day.
STREAMERS = [
    # Twitch only for now: YouTube blocks downloads from GitHub's cloud servers.
    # (YouTube sources still work in code — add {"kind": "youtube", "url": ...} entries
    #  back once cookies are set up.)
    {"name": "xQc",          "kind": "twitch", "login": "xqc",           "region": "intl"},
    {"name": "Kai Cenat",    "kind": "twitch", "login": "kaicenat",      "region": "intl"},
    {"name": "summit1g",     "kind": "twitch", "login": "summit1g",      "region": "intl"},
    {"name": "Buddha",       "kind": "twitch", "login": "buddha",        "region": "intl"},
    {"name": "CaseOh",       "kind": "twitch", "login": "caseoh_",       "region": "intl"},
    {"name": "Jynxzi",       "kind": "twitch", "login": "jynxzi",        "region": "intl"},
    {"name": "shroud",       "kind": "twitch", "login": "shroud",        "region": "intl"},
    {"name": "Tarik",        "kind": "twitch", "login": "tarik",         "region": "intl"},
    {"name": "Asmongold",    "kind": "twitch", "login": "zackrawrr",     "region": "intl"},
    {"name": "Stable Ronaldo", "kind": "twitch", "login": "stableronaldo", "region": "intl"},
]

POSTS_PER_DAY = int(os.getenv("POSTS_PER_DAY", "3"))

# ── Niche: GTA 6 only ───────────────────────────────────────────────────
# "game" mode pulls the freshest, most-viewed English clips of these Twitch
# categories from ANY streamer (one clip per streamer per day). The STREAMERS
# list above is only used in "streamers" mode.
SOURCE_MODE = os.getenv("SOURCE_MODE", "game")       # "game" | "streamers"
GAMES = ["Grand Theft Auto VI"]
GAME_TAG = "GTA 6"                                   # keyword every title starts with
# Quality/safety for game mode: only established channels (real gameplay moments; the
# long tail of a big category is full of suggestive "bait" streams).
MIN_FOLLOWERS = 200_000
# Curated GTA streamers (big names + GTA RP regulars). Game mode takes ONLY their
# Grand Theft Auto VI clips: real gameplay, brand-safe, and names people search with "GTA 6".
GTA_STREAMERS = [
    "xqc", "kaicenat", "summit1g", "buddha", "caseoh_", "jynxzi", "shroud", "zackrawrr", "tarik",
    "stableronaldo", "lirik", "sodapoppin", "moonmoon", "timthetatman", "cohhcarnage", "nickmercs",
    "ninja", "tfue", "loltyler1", "erobb221", "ludwig", "jasontheween", "lacy", "fanum", "agent00",
    "cyr", "mizkif", "esfandtv", "ramee", "penta", "ssaab", "lord_kebun", "koil", "kyle", "anthonyz",
]
TRUSTED_STREAMERS = set(GTA_STREAMERS) | {s["login"] for s in STREAMERS if s.get("login")}
BLOCKED_STREAMERS: set[str] = set()                                     # add logins to never clip
# Warm-up for a brand-new channel: (days since first upload, posts/day).
# Ramps 2 -> 3 -> 4 -> POSTS_PER_DAY so the channel never looks like a spam burst.
WARMUP = []                       # owner chose a flat 3/day from the start
CLIP_RANGES = ["7d", "30d"]       # twitch clip windows, tried in order (quiet streamers fall back to 30d)
YT_RECENT_VIDEOS = 4              # how many recent uploads to consider per YouTube source
YT_MIN_VIDEO_SEC = 8 * 60         # skip shorts/trailers
YT_MAX_VIDEO_SEC = 6 * 3600       # skip 12h marathons (audio download too big)

# ── Clip shape ─────────────────────────────────────────────────────────
CLIP_MIN_SEC = 18                 # for clips cut from long streams
TWITCH_MIN_SEC = 10               # viewer-made twitch clips can be short and still great
CLIP_MAX_SEC = 55                 # Shorts allow 3 min, but < 60s performs best
SKIP_EDGES_SEC = 4 * 60           # ignore stream intros/outros when hunting peaks
OUT_W, OUT_H = 1080, 1920

# ── Captions ───────────────────────────────────────────────────────────
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
CAPTION_FONT = "Noto Sans"        # fontconfig falls back to Noto Devanagari for Hindi
CAPTION_WORDS_PER_LINE = 3

# ── Upload / schedule ──────────────────────────────────────────────────
# Videos are uploaded once a day and scheduled with publishAt, so GitHub's
# cron delays (hours, as seen in you-shorts) don't move the posting times.
# These streamers' audience is mostly US-based, so slots hit US peak Shorts hours:
#   22:30 IST = 12:00 ET (lunch) · 01:30 IST = 15:00 ET (after school) · 06:30 IST = 20:00 ET (prime time)
# The learning report compares slots; change them here if it shows a better time.
PUBLISH_SLOTS_IST = ["01:30", "06:30", "22:30"]
YOUTUBE_CATEGORY = "20"           # Gaming
YOUTUBE_TOKEN_FILE = ROOT / "youtube_token.json"
# Preview mode = full pipeline, no upload. On automatically until the token exists.
DRY_RUN = (os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")
           or not YOUTUBE_TOKEN_FILE.exists() or YOUTUBE_TOKEN_FILE.stat().st_size < 20)
