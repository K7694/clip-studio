"""Find candidate moments for a streamer and download just the part we need."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp
from yt_dlp.utils import download_range_func

from . import config, highlights


@dataclass
class Moment:
    streamer: dict
    media_id: str            # unique id used for "already used" tracking
    page_url: str            # what yt-dlp downloads
    credit_url: str          # link shown in the description
    source_title: str
    start: float = 0.0       # seconds inside the source
    end: float = 0.0
    pad: float = 0.0         # extra seconds downloaded on each side for trimming
    whole: bool = False      # twitch clip: download all of it
    meta: dict = field(default_factory=dict)


def _ydl(extra: dict | None = None) -> yt_dlp.YoutubeDL:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 3,
        "socket_timeout": 30,
        # several clients: if one is bot-checked from cloud IPs another may still work
        "extractor_args": {"youtube": {"player_client": ["tv", "web_safari", "mweb", "default"]}},
    }
    if extra:
        opts.update(extra)
    return yt_dlp.YoutubeDL(opts)


# ── Twitch: top viewer-made clips are already highlights ────────────────
def twitch_moments(streamer: dict, used: dict) -> list[Moment]:
    for rng in config.CLIP_RANGES:
        url = f"https://www.twitch.tv/{streamer['login']}/clips?filter=clips&range={rng}"
        with _ydl({"extract_flat": "in_playlist", "playlistend": 25}) as ydl:
            info = ydl.extract_info(url, download=False)
        out = _twitch_entries(streamer, info, used)
        if out:
            return out
    return []


def _twitch_entries(streamer: dict, info: dict, used: dict) -> list[Moment]:
    out = []
    for e in info.get("entries") or []:
        cid = f"twitch:{e.get('id')}"
        if not e.get("id") or cid in used:
            continue
        if e.get("duration") and e["duration"] < config.TWITCH_MIN_SEC:
            continue
        clip_url = e.get("url") or f"https://clips.twitch.tv/{e['id']}"
        out.append(Moment(streamer, cid, clip_url, clip_url, e.get("title") or "", whole=True,
                          meta={"views": e.get("view_count")}))
    return out


# ── YouTube: recent long videos; the loudest reaction wins ──────────────
def youtube_moments(streamer: dict, used: dict, used_windows: dict, workdir: Path) -> list[Moment]:
    with _ydl({"extract_flat": "in_playlist", "playlistend": config.YT_RECENT_VIDEOS * 3}) as ydl:
        info = ydl.extract_info(streamer["url"], download=False)
    videos = []
    for e in info.get("entries") or []:
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        dur = e.get("duration") or 0
        if dur and not (config.YT_MIN_VIDEO_SEC <= dur <= config.YT_MAX_VIDEO_SEC):
            continue
        videos.append(e)
        if len(videos) >= config.YT_RECENT_VIDEOS:
            break

    for v in videos:
        vid = v["id"]
        vurl = f"https://www.youtube.com/watch?v={vid}"
        audio = download_audio(vurl, workdir / f"{vid}.audio")
        if not audio:
            continue
        taken = [tuple(w) for w in used_windows.get(vid, [])]
        peaks = highlights.find_peaks(audio, taken)
        moments = []
        for p in peaks:
            start, end = highlights.window_around(p, highlights.media_duration(audio))
            mid = f"youtube:{vid}:{int(start)}"
            if mid in used:
                continue
            moments.append(Moment(streamer, mid, vurl, vurl, v.get("title") or "", start, end, pad=8,
                                  meta={"video_id": vid, "peak": p}))
        if moments:
            return moments
    return []


def download_audio(url: str, stem: Path) -> Path | None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    opts = {"format": "bestaudio[abr<=80]/bestaudio/worst", "outtmpl": str(stem) + ".%(ext)s"}
    with _ydl(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info))
    return path if path.exists() else None


def download_moment(m: Moment, dest_stem: Path) -> Path:
    """Download the clip (or the padded section of a long video) as mp4."""
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(dest_stem) + ".%(ext)s",
    }
    if not m.whole:
        a, b = max(0.0, m.start - m.pad), m.end + m.pad
        opts["download_ranges"] = download_range_func([], [(a, b)])
        opts["force_keyframes_at_cuts"] = True
    with _ydl(opts) as ydl:
        info = ydl.extract_info(m.page_url, download=True)
        path = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
    if not path.exists():
        # merged file may keep another extension
        cands = sorted(dest_stem.parent.glob(dest_stem.name + ".*"))
        cands = [c for c in cands if c.suffix in (".mp4", ".mkv", ".webm")]
        if not cands:
            raise RuntimeError("download produced no video file")
        path = cands[0]
    if not m.whole:
        # local offset of the original window inside the padded download
        m.meta["local_start"] = m.start - max(0.0, m.start - m.pad)
        m.meta["local_end"] = m.meta["local_start"] + (m.end - m.start)
    return path


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height:format=duration", "-of", "default=nw=1", str(path)],
        capture_output=True, text=True, check=True).stdout
    d = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
    return {"w": int(d["width"]), "h": int(d["height"]), "dur": float(d["duration"])}


# ── Game category mode: the whole Twitch category, not a fixed streamer list ─
TWITCH_GQL = "https://gql.twitch.tv/gql"
TWITCH_WEB_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"     # public web client id (same one yt-dlp uses)


def _gql(query: str) -> dict:
    import json
    import urllib.error
    import urllib.request
    req = urllib.request.Request(TWITCH_GQL, json.dumps({"query": query}).encode(),
                                 {"Client-ID": TWITCH_WEB_CLIENT_ID, "Content-Type": "application/json",
                                  "User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}") from None
    if out.get("errors"):
        raise RuntimeError(str(out["errors"])[:200])
    return out["data"]


def game_clips(game: str, period: str, first: int = 60, english: bool = True) -> list[dict]:
    """Top clips of a Twitch category. period: LAST_DAY | LAST_WEEK | LAST_MONTH."""
    node = ("id slug title viewCount durationSeconds createdAt url language "
            "broadcaster { login displayName followers { totalCount } } game { name }")
    lang = ", languages: [EN]" if english else ""
    q = (f'query {{ game(name: "{game}") {{ clips(first: {first}, criteria: '
         f'{{ period: {period}, sort: VIEWS_DESC{lang} }}) {{ edges {{ node {{ {node} }} }} }} }} }}')
    try:
        data = _gql(q)
    except RuntimeError:
        if not english:
            raise
        return game_clips(game, period, first, english=False)     # older schema without language filter
    g = data.get("game")
    if not g:
        raise RuntimeError(f"Twitch category not found: {game!r}")
    return [e["node"] for e in g["clips"]["edges"] if e.get("node")]


def streamer_game_clips(logins: list[str], game: str, period: str, first: int = 50) -> list[dict]:
    """Clips of specific streamers (one aliased GQL request), filtered to one game."""
    node = ("id slug title viewCount durationSeconds createdAt url language "
            "broadcaster { login displayName } game { name }")
    out = []
    for k in range(0, len(logins), 5):                       # small batches: Twitch rejects big queries
        batch = logins[k:k + 5]
        parts = [f'u{i}: user(login: "{lg}") {{ clips(first: {first}, criteria: {{ period: {period}, sort: VIEWS_DESC }}) '
                 f'{{ edges {{ node {{ {node} }} }} }} }}' for i, lg in enumerate(batch)]
        data = _gql("query { " + " ".join(parts) + " }")
        for i in range(len(batch)):
            u = data.get(f"u{i}")
            if not u or not u.get("clips"):
                continue
            for e in u["clips"]["edges"]:
                n = e.get("node") or {}
                if ((n.get("game") or {}).get("name") or "").lower() == game.lower():
                    out.append(n)
    return out


def probe_twitch(game: str) -> None:
    """Diagnostics for the GQL shapes we rely on (run with --probe)."""
    node = "slug title viewCount game { name } broadcaster { login }"
    tries = {
        "category": f'query {{ game(name: "{game}") {{ clips(first: 3, criteria: {{ period: LAST_WEEK, sort: VIEWS_DESC }}) {{ edges {{ node {{ {node} }} }} }} }} }}',
        "user+criteria": f'query {{ user(login: "xqc") {{ clips(first: 3, criteria: {{ period: LAST_WEEK, sort: VIEWS_DESC }}) {{ edges {{ node {{ {node} }} }} }} }} }}',
        "user+criteria+filter": f'query {{ user(login: "xqc") {{ clips(first: 3, criteria: {{ period: LAST_WEEK, sort: VIEWS_DESC, filter: ALL_TIME }}) {{ edges {{ node {{ {node} }} }} }} }} }}',
        "user+filter-arg": f'query {{ user(login: "xqc") {{ clips(first: 3, filter: LAST_WEEK) {{ edges {{ node {{ {node} }} }} }} }} }}',
        "user-plain": f'query {{ user(login: "xqc") {{ clips(first: 3) {{ edges {{ node {{ {node} }} }} }} }} }}',
    }
    for name, q in tries.items():
        try:
            print(f"PROBE {name}: OK {str(_gql(q))[:400]}")
        except Exception as e:  # noqa: BLE001
            print(f"PROBE {name}: FAIL {str(e)[:400]}")


def game_moments(game: str, used: dict, recent_broadcasters: set[str], used_slugs: set[str] | None = None) -> list[Moment]:
    """Fresh, popular clips from the whole category — one candidate list for the day.

    Fresh first (last 24 h, then last 7 days): the same viral clip gets re-uploaded by
    many channels within a day or two, and YouTube favours the first good copy.
    """
    used_slugs = used_slugs or set()
    seen, out = set(), []
    for period, min_views in (("LAST_DAY", 300), ("LAST_WEEK", 800), ("LAST_MONTH", 2000)):
        if len(out) >= 20:
            break
        try:
            clips = streamer_game_clips(config.GTA_STREAMERS, game, period)
            print(f"   {period}: {len(clips)} {game} clips from the curated streamers")
        except Exception as e:  # noqa: BLE001
            print(f"   ✗ curated streamers {period}: {str(e)[:200]} — using category clips from curated streamers only")
            try:
                allowed = set(config.GTA_STREAMERS)
                clips = [c for c in game_clips(game, period, first=100)
                         if ((c.get("broadcaster") or {}).get("login") or "").lower() in allowed]
            except Exception as e2:  # noqa: BLE001
                print(f"   ✗ {game} {period}: {e2}")
                continue
        for c in clips:
            cid = f"twitch:{c['id']}"                     # numeric id: same key the older yt-dlp path stored
            b = (c.get("broadcaster") or {})
            if (not b.get("login") or cid in used or cid in seen
                    or f"twitch:{c['slug']}" in used or c["slug"] in used_slugs):
                continue
            if c.get("language") and c["language"].lower() not in ("en", "english"):
                continue
            if (c.get("viewCount") or 0) < min_views or (c.get("durationSeconds") or 0) < config.TWITCH_MIN_SEC:
                continue
            followers = ((b.get("followers") or {}).get("totalCount")) or 0
            if b["login"].lower() in config.BLOCKED_STREAMERS:
                continue
            if b["login"].lower() not in config.TRUSTED_STREAMERS:
                continue                       # curated GTA streamers only: real gameplay, brand-safe
            seen.add(cid)
            streamer = {"name": b.get("displayName") or b["login"], "kind": "twitch", "login": b["login"],
                        "region": "intl", "game": game}
            url = c.get("url") or f"https://clips.twitch.tv/{c['slug']}"
            m = Moment(streamer, cid, url, url, c.get("title") or "", whole=True,
                       meta={"views": c.get("viewCount"), "period": period, "game": game, "followers": followers})
            m.meta["recent_broadcaster"] = b["login"] in recent_broadcasters
            out.append(m)
    # fresh day-clips first, then the week; streamers we posted recently go to the back
    out.sort(key=lambda m: (m.meta["recent_broadcaster"], m.meta["period"] != "LAST_DAY", -(m.meta["views"] or 0)))
    return out
