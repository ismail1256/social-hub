"""Agnes AI client - wraps the Agnes API for content generation and comment replies.

Uses the OpenAI-compatible endpoint (Agnes-3.0-flash) so it works with `openai` SDK.
Set AGNES_API_KEY and AGNES_API_BASE in .env.

Default base: https://api.agnes.dev/v1  (or your self-hosted endpoint)
Model:       agnes-3.0-flash
"""
import os
import json
import openai
from openai import OpenAI

# AGNES_API_KEY may hold multiple comma-separated keys (round-robin rotation).
AGNES_API_KEYS = [k.strip() for k in os.getenv("AGNES_API_KEY", "").split(",") if k.strip()]
AGNES_API_BASE = os.getenv("AGNES_API_BASE", "https://api.agnes.dev/v1")
AGNES_MODEL    = os.getenv("AGNES_MODEL", "agnes-3.0-flash")

_clients: dict[int, OpenAI] = {}
_key_idx = 0


def _client_for(i: int) -> OpenAI:
    if not AGNES_API_KEYS:
        raise RuntimeError("AGNES_API_KEY is not set (.env me key bharo)")
    i = i % len(AGNES_API_KEYS)
    if i not in _clients:
        _clients[i] = OpenAI(api_key=AGNES_API_KEYS[i], base_url=AGNES_API_BASE)
    return _clients[i]


def test_agnes_connection() -> tuple[bool, str]:
    """Try every key; connected if any one works."""
    if not AGNES_API_KEYS:
        return False, "AGNES_API_KEY not set"
    last_err = None
    for i in range(len(AGNES_API_KEYS)):
        try:
            global _key_idx
            _key_idx = i
            _client_for(i).chat.completions.create(
                model=AGNES_MODEL,
                messages=[{"role": "user", "content": "Say OK."}],
                max_tokens=10,
            )
            return True, f"connected ({len(AGNES_API_KEYS)} keys, active #{i + 1})"
        except Exception as e:
            last_err = e
    return False, str(last_err)


# ---------------------------------------------------------------------------
# Content generation - one prompt, N platform variants
# ---------------------------------------------------------------------------
def generate_platform_content(
    video_title: str,
    video_description: str,
    platforms: list[str],
    video_duration_sec: int = 0,
) -> dict:
    """
    Returns per-platform optimized content:
      youtube:   {title, description, tags[]}
      tiktok:    {caption, hashtags[]}
      instagram: {caption, hashtags[]}
    """
    prompt = (
        "You are a social media copywriter. "
        f"Given this video, write platform-optimized content.\n\n"
        f"VIDEO TITLE: {video_title}\n"
        f"VIDEO DESCRIPTION: {video_description}\n"
        f"VIDEO DURATION: {video_duration_sec}s\n\n"
        f"Return JSON with keys: {platforms}.\n"
        f"Each key has the fields listed in the schema below.\n"
        f"Use the platform's own tone and length rules:\n"
        f"- youtube.title: <=100 chars, keyword-first\n"
        f"- youtube.description: 3-5 sentences + timestamp markers if long-form\n"
        f"- youtube.tags: 8-12 comma-separated keywords\n"
        f"- tiktok.caption: <=150 chars, casual, hook in first 10 words\n"
        f"- tiktok.hashtags: 4-6 niche hashtags\n"
        f"- instagram.caption: <=125 chars, first line is the hook\n"
        f"- instagram.hashtags: 5-10 relevant hashtags\n"
        f"Output ONLY valid JSON."
    )
    result = _chat(prompt, temperature=0.6, max_tokens=2000)
    try:
        return json.loads(result)
    except Exception:
        # fallback: return raw text per platform
        return {p: {"caption": result[:200]} for p in platforms}


# ---------------------------------------------------------------------------
# AI comment replies
# ---------------------------------------------------------------------------
def generate_comment_reply(
    comment: str,
    commenter: str,
    channel_tone: str = "friendly, professional, concise",
) -> str:
    prompt = (
        "You are an AI social media assistant replying on behalf of a creator.\n"
        f"Channel tone: {channel_tone}\n\n"
        f"COMMENT FROM {commenter}: \"{comment}\"\n\n"
        "Write a short, genuine, engaging reply (1-3 sentences). "
        "Match the creator's tone. Do NOT say you are an AI. "
        "If the comment is spam or abusive, reply politely: 'Thanks for stopping by!' "
        "Output only the reply text."
    )
    return _chat(prompt, temperature=0.5, max_tokens=150).strip()


# ---------------------------------------------------------------------------
# Low-level helper
# ---------------------------------------------------------------------------
def _chat(prompt: str, temperature: float = 0.7, max_tokens: int = 1000) -> str:
    """Call chat with key rotation: on 429/403 errors, try the next key."""
    global _key_idx
    last_err = None
    for attempt in range(len(AGNES_API_KEYS)):
        i = (_key_idx + attempt) % len(AGNES_API_KEYS)
        try:
            resp = _client_for(i).chat.completions.create(
                model=AGNES_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            _key_idx = i  # remember which key last worked
            return resp.choices[0].message.content or ""
        except openai.RateLimitError as e:
            last_err = e
            continue  # this key quota exceeded -> try next key
        except openai.AuthenticationError as e:
            last_err = e
            continue  # this key rejected -> try next key
    if last_err is not None:
        raise last_err
    raise RuntimeError("no Agnes keys configured")
