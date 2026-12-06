"""Packaging: on-screen hook + title + description + tags.

Four hook styles (chosen by the learning module): wait / quote / viewer / reaction.
Free templates by default; with the GROQ_API_KEY (primary) or GEMINI_API_KEY (backup) secret,
an AI writes the hook and title in the chosen style from what is actually said in the clip.
"""
from __future__ import annotations

import json
import os
import random
import string
import re
import urllib.request

from . import words

GAMES = {
    "gta": "GTA", "grand theft auto": "GTA", "rp": "GTA RP", "nopixel": "GTA RP", "soulcity": "GTA RP",
    "minecraft": "Minecraft", "bgmi": "BGMI", "pubg": "PUBG", "free fire": "Free Fire",
    "valorant": "Valorant", "fortnite": "Fortnite", "cod": "COD", "warzone": "Warzone",
}


def detect_game(text: str) -> str | None:
    t = text.lower()
    for k, v in GAMES.items():
        if re.search(rf"\b{re.escape(k)}\b", t):
            return v
    return None


def _clean_title(t: str) -> str:
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[#@]\S+", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -|")
    return t


REACTIONS = [
    "WASN'T READY FOR THIS", "COULDN'T BELIEVE IT", "LOST IT", "DID NOT SEE THIS COMING",
    "WENT CRAZY", "NEEDED A MINUTE", "CAN'T STOP LAUGHING", "WAS SPEECHLESS",
]
# gemini-2.0/2.5-flash were retired (404); "-latest" aliases follow Google's current models.
GEMINI_MODELS = ["gemini-flash-lite-latest", "gemini-flash-latest"]
STYLE_BRIEF = {
    "wait": "The hook is a 'wait for it' tease that promises a payoff, e.g. 'WAIT FOR HIS REACTION'.",
    "quote": "The hook is the funniest/most shocking short line the streamer actually says in the clip.",
    "viewer": "The hook is a punchy curiosity headline about what happens, like a viral clip title.",
    "reaction": "The hook names the streamer and their reaction, e.g. 'KAI COULDN'T BREATHE'.",
}


GROQ_MODEL = "openai/gpt-oss-120b"     # same model the Shorts channel uses; check /openai/v1/models if it 404s


def _parse(text: str) -> dict | None:
    try:
        out = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    hook, title = str(out.get("hook", "")).strip(), str(out.get("title", "")).strip().strip('"')
    if hook and title:
        return {"hook": " ".join(hook.split()[:7]), "title": title[:90]}
    return None


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def _groq(prompt: str) -> dict | None:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        return None
    try:
        data = _post("https://api.groq.com/openai/v1/chat/completions",
                     {"model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}],
                      "temperature": 0.9, "reasoning_effort": "low",
                      "response_format": {"type": "json_object"}},
                     {"Authorization": f"Bearer {key}", "User-Agent": "clip-studio"})
        out = _parse(data["choices"][0]["message"]["content"])
        if out:
            print(f"   groq ({GROQ_MODEL}) wrote the hook + title")
        return out
    except Exception as e:  # noqa: BLE001
        print(f"   groq failed: {str(e)[:100]}")
        return None


def _gemini(prompt: str) -> dict | None:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return None
    for model in GEMINI_MODELS:
        try:
            data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
                         {"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9}}, {})
            out = _parse(data["candidates"][0]["content"]["parts"][0]["text"])
            if out:
                print(f"   gemini ({model}) wrote the hook + title")
                return out
        except Exception as e:  # noqa: BLE001
            print(f"   gemini {model} failed: {str(e)[:100]}")
    return None


def _ai(streamer: str, source_title: str, transcript: str, style: str, game: str | None) -> dict | None:
    """Groq first (fast, reliable for this account), Gemini as backup, templates if both fail."""
    if not transcript.strip() and not source_title.strip():
        return None
    seo = (f"SEO: the title MUST start with \"{game}\" and include the streamer name; use words people "
           f"actually search for {game} (police chase, heist, crash, glitch, funny moment, rage, wanted level, "
           "Vice City, Lucia, Jason…) only if they match the clip. " if game else "")
    prompt = (
        f"You write YouTube Shorts packaging for gaming stream clips. Streamer: {streamer}. "
        f"Game: {game or 'unknown'}. Clip title on Twitch: {source_title!r}. "
        f"What is said in the clip: {transcript[:1500]!r}.\n"
        f"{STYLE_BRIEF.get(style, '')}\n{seo}\n"
        'Return JSON only: {"hook": "on-screen hook, max 6 words, no emoji", '
        '"title": "YouTube title, max 60 chars, at most 1 emoji, no hashtags"}. '
        "Be accurate to the clip — never invent events. Curiosity beats description. "
        "No swear words or slurs in the hook or title (advertiser-friendly), even if the streamer swears."
    )
    return _groq(prompt) or _gemini(prompt)


def _viewer_title(source_title: str) -> str | None:
    clean = words.clean_title(_clean_title(source_title))
    real_words = [w for w in re.findall(r"[A-Za-z\u0900-\u097F]+", clean) if len(w) >= 3]
    if 8 <= len(clean) <= 60 and len(real_words) >= 2:
        return clean
    return None


def _template(streamer: dict, source_title: str, kind: str, style: str, quote: str | None) -> tuple[str, str, str]:
    """(hook, title, style actually used) without any AI."""
    name = streamer["name"]
    viewer = _viewer_title(source_title) if kind == "twitch" else None
    reaction = random.choice(REACTIONS)
    if style == "quote" and quote:
        hook = f"“{quote}”"
    elif style == "viewer" and viewer:
        hook = viewer
    elif style == "wait":
        hook = random.choice(["WAIT FOR IT…", "WAIT FOR HIS REACTION", "WATCH TILL THE END", "KEEP WATCHING…"])
    else:
        style = "reaction"
        hook = f"{name.split()[0]} {reaction}"
    title = f"{name}: {viewer}" if viewer else f"{name} {string.capwords(reaction.lower())} {random.choice(['😳', '😂', '💀', '🔥', '😭'])}"
    return hook, title, style


def _tagify(text: str) -> str:
    return "#" + re.sub(r"[^0-9A-Za-z]", "", text)


def make(streamer: dict, source_title: str, kind: str, transcript: str, credit_url: str,
         style: str = "reaction", quote: str | None = None) -> dict:
    name = streamer["name"]
    if streamer.get("game"):
        from . import config
        game = config.GAME_TAG
    else:
        game = detect_game(source_title + " " + transcript[:300])
    ai = _ai(name, source_title, transcript, style, game)
    if ai:
        hook, title, packaging = ai["hook"], ai["title"], "ai"
    else:
        hook, title, style = _template(streamer, source_title, kind, style, quote)
        packaging = "template"
    hook = words.mask(hook)
    title = words.clean_title(title).replace("#shorts", "").strip()
    # SEO: the game keyword leads every title ("GTA 6: …"), hashtags fill the remaining space
    if game and not title.lower().startswith(game.lower()):
        rest = re.sub(r"^(GTA ?(6|VI)\s*[:\-|]?\s*)", "", title, flags=re.I)
        if packaging == "template":                 # "xQc: xqc crashes…" -> "xQc – Crashes…"
            rest = re.sub(rf"^{re.escape(name)}\s*[:\-–]?\s*", "", rest, flags=re.I)
            rest = re.sub(r"^(GTA ?(6|VI)\s*[:\-|–]?\s*)", "", rest, flags=re.I)
            rest = re.sub(rf"^{re.escape(name)}\s*", "", rest, flags=re.I)
            rest = f"{name} – {rest[:1].upper()}{rest[1:]}" if rest else name
        title = f"{game}: {rest}"
    title = title[:72].rstrip(" -|:")
    for tag in ([_tagify(game)] if game else []) + ["#shorts"]:
        if len(title) + len(tag) + 1 <= 100:
            title += " " + tag

    channel = (f"https://www.twitch.tv/{streamer['login']}" if streamer["kind"] == "twitch"
               else streamer["url"].rsplit("/", 1)[0])
    if game == "GTA 6":
        tags = ["GTA 6", "GTA VI", "GTA 6 gameplay", "GTA 6 funny moments", "GTA 6 clips", "GTA 6 shorts",
                "Grand Theft Auto 6", "Grand Theft Auto VI", f"{name} GTA 6", f"{name} GTA 6 funny moments",
                name, f"{name} clips", "GTA 6 highlights", "GTA 6 streamer", "twitch clips", "gaming"]
        # first 3 hashtags show above the title on YouTube — the strongest go first
        hashtags = ["#GTA6", "#GTAVI", "#shorts", _tagify(name), "#GTA6Gameplay", "#GTA6FunnyMoments", "#gaming"]
        keywords = (f"{name} GTA 6 funny moment. GTA 6 gameplay highlights, GTA VI clips and the best "
                    f"Grand Theft Auto 6 moments from streamers every day.")
    else:
        tags = [name, f"{name} clips", f"{name} funny moments", "shorts", "gaming", "stream highlights",
                "funny moments", "twitch clips"] + ([game, f"{game} funny moments"] if game else [])
        hashtags = ["#shorts", _tagify(name), "#gaming", "#twitchclips"] + ([_tagify(game)] if game else [])
        keywords = f"{name} funny moment — stream highlights every day."
    tags_out, total = [], 0
    for t in tags:                                   # YouTube: 500 characters of tags max
        if total + len(t) + 2 > 480:
            break
        tags_out.append(t)
        total += len(t) + 2
    desc = (
        f"{hook if packaging == 'ai' else title.split(' #')[0]}\n"
        f"{keywords}\n\n"
        f"🎮 Clip from {name}'s stream.\n"
        f"▶ Original: {credit_url}\n"
        f"👉 Follow {name}: {channel}\n\n"
        f"💬 Who should we clip next? Tell us in the comments!\n"
        f"🔔 Subscribe for daily {game + ' ' if game else ''}clips.\n\n"
        f"All credit goes to {name}. Clipped, edited and captioned for highlights.\n\n"
        f"{' '.join(hashtags)}"
    )
    return {"title": title, "description": desc, "tags": tags_out, "hook": hook,
            "hook_style": style, "packaging": packaging}
