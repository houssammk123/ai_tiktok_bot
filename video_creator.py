"""Creates TikTok-format videos with Ken Burns background, glassmorphism card,
staggered text animation, progress bar, and voiceover.

Supports two content formats:
  - Legacy: content has "main_text" / "subtitle" keys (single quote card)
  - Segments: content has "segments" list of {"text": "...", "image_keyword": "..."}
              (image slideshow with Ken Burns + text overlay per segment)
"""
import os
import random
import textwrap
import logging
import requests
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import moviepy
import moviepy.video.fx
from moviepy import AudioFileClip, VideoClip
from io import BytesIO

from config import (
    VIDEO_WIDTH,
    VIDEO_HEIGHT,
    VIDEO_FPS,
    OUTPUT_DIR,
    PEXELS_API_KEY,
)

# ── Optional config values with backward-compat fallbacks ──────────────────
try:
    from config import WATERMARK_TEXT
except ImportError:
    WATERMARK_TEXT = "@YourChannel"

try:
    from config import WATERMARK_ENABLED
except ImportError:
    WATERMARK_ENABLED = True

try:
    from config import MUSIC_ENABLED
except ImportError:
    MUSIC_ENABLED = False

try:
    from config import MUSIC_VOLUME
except ImportError:
    MUSIC_VOLUME = 0.08

try:
    from config import ASSETS_DIR
except ImportError:
    ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

logger = logging.getLogger(__name__)

# Modern vibrant palettes  {accent RGB, bg RGB}
COLOR_PALETTES = [
    {"accent": (160,  60, 255), "bg": (15,  5, 40)},   # Purple
    {"accent": (  0, 180, 255), "bg": ( 5, 20, 45)},   # Cyan
    {"accent": (255,  60, 120), "bg": (40,  5, 20)},   # Pink
    {"accent": (  0, 220, 130), "bg": ( 5, 35, 25)},   # Emerald
    {"accent": (255, 180,   0), "bg": (40, 28,  5)},   # Gold
    {"accent": (255, 100,  40), "bg": (40, 15,  5)},   # Orange
]

# ─── Category-specific color themes ─────────────────────────────────────────
CATEGORY_COLORS = {
    "هل_تعلم":       {"accent": (0, 180, 255), "bg": (5, 15, 35)},    # Bright blue
    "علم_نفس":       {"accent": (160, 40, 255), "bg": (12, 2, 30)},   # Purple
    "صحة":           {"accent": (50, 220, 100), "bg": (5, 25, 10)},    # Green
    "غرائب":         {"accent": (255, 80, 20),  "bg": (30, 8, 2)},     # Orange-red
    "تاريخ":         {"accent": (200, 170, 50), "bg": (25, 20, 5)},    # Gold
    "تكنولوجيا":     {"accent": (0, 230, 200),  "bg": (2, 25, 22)},    # Cyan-teal
    "قصص_مرعبة":     {"accent": (200, 0, 0),    "bg": (20, 2, 2)},     # Blood red
    "أسرار_الأثرياء": {"accent": (255, 200, 0),  "bg": (30, 25, 0)},    # Gold luxury
    "رياضة":         {"accent": (0, 255, 100),  "bg": (5, 25, 10)},    # Stadium green
    "ألغاز":         {"accent": (255, 150, 0),  "bg": (30, 18, 0)},    # Orange mystery
    "قصص_قصيرة":     {"accent": (180, 100, 255),"bg": (18, 8, 30)},    # Soft purple
    "مقارنات":       {"accent": (255, 50, 50),  "bg": (30, 5, 5)},     # Red vs
    "حيل_ذكية":      {"accent": (0, 200, 255),  "bg": (0, 18, 30)},    # Bright cyan
    "مواقف_محرجة":   {"accent": (255, 180, 0),  "bg": (30, 22, 0)},    # Warm yellow
}

# ─── Pexels background keywords per category ───
CATEGORY_KEYWORDS = {
    "هل_تعلم": [
        "brain neurons", "galaxy universe", "nature wonder", "science abstract",
        "earth space", "books knowledge", "light abstract", "ocean deep",
        "technology future", "stars night sky", "atom molecule", "world map",
        "mountain landscape", "lightning storm", "microscope science", "space planet",
    ],
    "علم_نفس": [
        "dark silhouette", "shadow person", "brain neurons", "dark room light",
        "chess strategy", "puppet strings", "mirror dark", "eye close up",
        "smoke dark", "mind abstract", "dark corridor",
        "broken mirror", "noir city", "dark ocean deep",
    ],
    "صحة": [
        "healthy food", "running exercise", "water glass", "yoga meditation",
        "green vegetables", "heart health", "sleeping peaceful", "nature walk",
        "fruit colorful", "sunrise morning", "gym fitness", "cooking healthy",
        "stretching exercise", "green smoothie", "mountain hiking", "calm nature",
    ],
    "غرائب": [
        "mysterious place", "dark cave", "strange creature", "abandoned building",
        "weird nature", "deep ocean", "volcano eruption", "tornado storm",
        "haunted house", "desert sand dune", "ice cave blue", "dark jungle",
        "foggy mountain", "mysterious island", "alien landscape", "crystal cave",
    ],
    "تاريخ": [
        "ancient ruins", "pyramid egypt", "roman colosseum", "old castle",
        "medieval sword", "ancient map", "old manuscript", "viking ship",
        "greek temple", "chinese wall", "historical battle", "ancient coin",
        "pharaoh mask", "old library books", "historical monument", "stone temple",
    ],
    "تكنولوجيا": [
        "robot futuristic", "artificial intelligence", "circuit board", "space station",
        "drone flying", "virtual reality", "hologram display", "server room",
        "electric car", "3d printer", "smart city", "satellite space",
        "quantum computer", "neural network", "cyber security", "neon technology",
    ],
    "قصص_مرعبة": [
        "dark corridor horror", "abandoned house night", "creepy shadow", "haunted mansion",
        "dark forest fog", "ghost shadow", "old cemetery night", "horror dark room",
        "broken mirror dark", "foggy graveyard", "dark staircase", "empty hospital corridor",
    ],
    "أسرار_الأثرياء": [
        "luxury car gold", "mansion interior", "gold coins pile", "business suit",
        "stock market chart", "private jet", "luxury watch", "money cash bills",
        "penthouse view city", "diamond jewelry", "yacht ocean", "success celebration",
    ],
    "رياضة": [
        "soccer stadium", "football goal", "basketball dunk", "running track",
        "trophy gold winner", "sports celebration", "soccer ball field", "athlete training",
        "crowd stadium cheer", "olympic medal", "tennis court", "boxing ring",
    ],
    "ألغاز": [
        "question mark mystery", "puzzle pieces", "brain thinking", "detective magnifying",
        "riddle maze labyrinth", "mystery door key", "chess strategy", "enigma code",
        "light bulb idea", "thinking person", "maze aerial view", "lock combination",
    ],
    "قصص_قصيرة": [
        "dramatic story telling", "old photo memories", "sunset emotional", "rain window",
        "lonely person bench", "city lights night", "letter handwritten", "candle light dark",
        "bridge landscape", "coffee shop cozy", "autumn leaves path", "starry night sky",
    ],
    "مقارنات": [
        "versus battle graphic", "split screen comparison", "scale balance", "two paths fork",
        "flag country", "animal face close", "city skyline", "before after",
        "medal gold silver", "boxing gloves", "chess battle", "race track finish",
    ],
    "حيل_ذكية": [
        "light bulb idea", "smart phone hack", "kitchen cooking trick", "cleaning home",
        "money saving piggy bank", "tools workshop", "diy craft", "organized desk",
        "time management clock", "laundry clean", "phone charger cable", "keys lock door",
    ],
    "مواقف_محرجة": [
        "embarrassed face palm", "awkward moment person", "funny reaction face",
        "social situation group", "laughing friends", "nervous sweating", "public speaking",
        "restaurant dining", "office meeting room", "school classroom", "elevator doors",
        "shopping mall crowd",
    ],
}

CATEGORY_BADGE = {
    "هل_تعلم":       "\U0001f4a1  هل تعلم  \U0001f4a1",
    "علم_نفس":       "\U0001f9e0  علم النفس  \U0001f9e0",
    "صحة":           "\U0001f49a  صحة  \U0001f49a",
    "غرائب":         "\U0001f47e  غرائب وعجائب  \U0001f47e",
    "تاريخ":         "\U0001f3db  تاريخ  \U0001f3db",
    "تكنولوجيا":     "\U0001f916  تكنولوجيا  \U0001f916",
    "قصص_مرعبة":     "\U0001f480  قصص مرعبة  \U0001f480",
    "أسرار_الأثرياء": "\U0001f4b0  أسرار الأثرياء  \U0001f4b0",
    "رياضة":         "\u26bd  رياضة  \u26bd",
    "ألغاز":         "\U0001f9e9  ألغاز  \U0001f9e9",
    "قصص_قصيرة":     "\U0001f4d6  قصص قصيرة  \U0001f4d6",
    "مقارنات":       "\u2694  مقارنات  \u2694",
    "حيل_ذكية":      "\U0001f4a1  حيل ذكية  \U0001f4a1",
    "مواقف_محرجة":   "\U0001f605  مواقف محرجة  \U0001f605",
}


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _fetch_background_image(category, width, height, keyword=None):
    """Fetch portrait photo from Pexels.

    Args:
        category: content category (used to pick keyword list if *keyword* is None)
        width, height: target pixel dimensions
        keyword: if provided, use this search term directly instead of
                 picking from CATEGORY_KEYWORDS

    Returns:
        PIL RGB Image or None.
    """
    if not PEXELS_API_KEY:
        return None
    if keyword:
        query = keyword
    else:
        keywords = CATEGORY_KEYWORDS.get(category, ["nature landscape"])
        query = random.choice(keywords)
    page = random.randint(1, 5)
    try:
        resp = requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": PEXELS_API_KEY},
            params={"query": query, "per_page": 15, "orientation": "portrait", "page": page},
            timeout=10,
        )
        if resp.status_code == 401:
            logger.error("Pexels API key invalid! Check PEXELS_API_KEY in config.py")
            return None
        resp.raise_for_status()
        photos = resp.json().get("photos", [])
        if not photos:
            logger.warning("Pexels: no photos for '%s' page=%d", query, page)
            return None
        photo = random.choice(photos)
        img_url = photo["src"].get("portrait") or photo["src"].get("large2x") or photo["src"]["original"]
        img_resp = requests.get(img_url, timeout=15)
        img_resp.raise_for_status()
        img = Image.open(BytesIO(img_resp.content)).convert("RGB")
        # Center crop to exact target size
        img_ratio = img.width / img.height
        target_ratio = width / height
        if img_ratio > target_ratio:
            new_h, new_w = height, int(height * img_ratio)
        else:
            new_w, new_h = width, int(width / img_ratio)
        img = img.resize((new_w, new_h), Image.LANCZOS)
        left = (new_w - width) // 2
        top = (new_h - height) // 2
        img = img.crop((left, top, left + width, top + height))
        logger.info("Pexels background: '%s'", query)
        return img
    except Exception as e:
        logger.warning("Background fetch failed: %s", e)
        return None


def _make_gradient_bg(width, height, bg_color, accent_color):
    """Gradient fallback background when Pexels is unavailable."""
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    r0, g0, b0 = bg_color
    r1 = min(255, int(bg_color[0] + accent_color[0] * 0.12))
    g1 = min(255, int(bg_color[1] + accent_color[1] * 0.12))
    b1 = min(255, int(bg_color[2] + accent_color[2] * 0.18))
    for y in range(height):
        t = y / height
        draw.line([(0, y), (width, y)], fill=(
            int(r0 + (r1 - r0) * t),
            int(g0 + (g1 - g0) * t),
            int(b0 + (b1 - b0) * t),
        ))
    return img


def _get_font(size, language="en", bold=True):
    """Load a font, falling back to PIL default."""
    _fonts_dir = os.path.join(ASSETS_DIR, "fonts")
    if language == "ar":
        paths = [
            os.path.join(_fonts_dir, "Amiri-Bold.ttf" if bold else "Amiri-Regular.ttf"),
            os.path.join(_fonts_dir, "Amiri-Regular.ttf"),
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/tahoma.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    elif bold:
        paths = [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/calibrib.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    else:
        paths = [
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _reshape_arabic(text):
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))


def _wrap_and_reshape_arabic(text, wrap_width=24):
    clean = text.strip('"').strip()
    return [_reshape_arabic(line) for line in textwrap.fill(clean, width=wrap_width).split("\n")]


def _alpha_over(base_rgba, overlay_rgba, alpha_mult=1.0):
    """Alpha-composite overlay (H,W,4) over base (H,W,4) using numpy."""
    if alpha_mult <= 0:
        return base_rgba
    base = base_rgba.astype(np.float32)
    over = overlay_rgba.astype(np.float32)
    oa = over[:, :, 3:4] / 255.0 * alpha_mult
    result = base.copy()
    result[:, :, :3] = (1.0 - oa) * base[:, :, :3] + oa * over[:, :, :3]
    result[:, :, 3] = np.clip(base[:, :, 3] + over[:, :, 3] * alpha_mult, 0, 255)
    return result.clip(0, 255).astype(np.uint8)


# ─── Layer builders (return H*W*4 RGBA numpy arrays) ─────────────────────────

def _build_vignette(W, H):
    """Dark cinematic vignette: strong at top & bottom."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    zone = H // 3
    for y in range(zone):
        a = int(210 * ((1 - y / zone) ** 1.6))
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    for y in range(2 * H // 3, H):
        t = (y - 2 * H // 3) / zone
        a = int(220 * (t ** 1.6))
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    return np.array(img)


def _build_card(W, H, accent, card_top, card_bottom):
    """Glassmorphism card with glow, border, and accent bars (RGBA)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = 48
    r, g, b = accent

    # Outer glow
    for i in range(1, 7):
        a = max(0, 55 - i * 9)
        draw.rounded_rectangle(
            [margin - i * 2, card_top - i * 2, W - margin + i * 2, card_bottom + i * 2],
            radius=34 + i * 2,
            fill=(r, g, b, a),
        )
    # Card body
    draw.rounded_rectangle(
        [margin, card_top, W - margin, card_bottom],
        radius=30,
        fill=(6, 6, 18, 178),
    )
    # Card border
    draw.rounded_rectangle(
        [margin, card_top, W - margin, card_bottom],
        radius=30,
        outline=(r, g, b, 110),
        width=2,
    )
    # Top accent bar
    draw.rounded_rectangle(
        [margin + 24, card_top, W - margin - 24, card_top + 5],
        radius=3,
        fill=(r, g, b, 255),
    )
    # Bottom accent bar
    draw.rounded_rectangle(
        [margin + 24, card_bottom - 5, W - margin - 24, card_bottom],
        radius=3,
        fill=(r, g, b, 255),
    )
    # Corner accent dots
    for cx, cy in [
        (margin + 18, card_top + 18),
        (W - margin - 18, card_top + 18),
        (margin + 18, card_bottom - 18),
        (W - margin - 18, card_bottom - 18),
    ]:
        draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(r, g, b, 190))

    return np.array(img)


def _build_badge(W, H, text, accent, card_top, language="en"):
    """Category badge pill (RGBA)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    # Use english font for badge even on arabic videos (badge text is mixed)
    font = _get_font(26, bold=True)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    tx = (W - tw) // 2
    ty = card_top + 20
    pad = 22
    draw.rounded_rectangle(
        [tx - pad, ty - 6, tx + tw + pad, ty + 34],
        radius=22,
        fill=(r, g, b, 235),
    )
    draw.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))
    return np.array(img)


def _build_main_text(W, H, main_text, language, category, accent, card_top):
    """Main quote/fact/tip text with decorative quote mark (RGBA)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"
    margin = 48

    font_size = 50 if is_arabic else 46
    main_font = _get_font(font_size, language)

    if is_arabic:
        lines = _wrap_and_reshape_arabic(main_text, wrap_width=24)
    else:
        clean = main_text.strip('"').strip()
        lines = textwrap.fill(clean, width=24).split("\n")

    # Decorative large opening quote mark for non-arabic quotes
    if category in ("quote",) and not is_arabic:
        qfont = _get_font(130)
        draw.text(
            (margin + 14, card_top + 62),
            "\u201c",
            font=qfont,
            fill=(r, g, b, 85),
        )

    line_h = 74 if is_arabic else 66
    total_h = len(lines) * line_h
    # Center text vertically in card (card spans card_top to card_top + card_h)
    card_h = int(H * 0.64) - int(H * 0.20)  # approx
    text_start_y = card_top + (card_h - total_h) // 2 + 30

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=main_font)
        lw = bbox[2] - bbox[0]
        lx = (W - lw) // 2
        ly = text_start_y + i * line_h
        # Multi-layer shadow for depth
        draw.text((lx + 4, ly + 4), line, font=main_font, fill=(0, 0, 0, 150))
        draw.text((lx + 2, ly + 2), line, font=main_font, fill=(0, 0, 0, 100))
        draw.text((lx, ly), line, font=main_font, fill=(255, 255, 255, 255))

    return np.array(img)


def _build_subtitle(W, H, subtitle, language, accent, card_bottom):
    """Subtitle / author line in accent color (RGBA)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"
    sub_display = _reshape_arabic(subtitle) if is_arabic else subtitle
    font = _get_font(34, language, bold=False)
    bbox = draw.textbbox((0, 0), sub_display, font=font)
    sw = bbox[2] - bbox[0]
    sx = (W - sw) // 2
    sy = card_bottom - 68
    draw.text((sx + 2, sy + 2), sub_display, font=font, fill=(0, 0, 0, 160))
    draw.text((sx, sy), sub_display, font=font, fill=(r, g, b, 255))
    return np.array(img)


def _build_watermark(W, H, text, accent):
    """Renders a semi-transparent watermark in the bottom-right corner.

    Returns an RGBA numpy array the same size as the frame (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _get_font(28, bold=False)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    margin = 28
    tx = W - tw - margin
    ty = H - th - margin - 18  # just above the progress bar area
    # Drop shadow
    draw.text((tx + 2, ty + 2), text, font=font, fill=(0, 0, 0, 120))
    # White semi-transparent text
    draw.text((tx, ty), text, font=font, fill=(255, 255, 255, 200))
    return np.array(img)


def _build_outro(W, H, accent, language="en"):
    """Premium CTA outro with follow button design, channel name, and glow."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"

    # Dark backdrop
    draw.rectangle([0, 0, W, H], fill=(0, 0, 0, 180))

    # Channel name — big and centered
    ch_font = _get_font(52, language="en", bold=True)
    channel = WATERMARK_TEXT
    bbox = draw.textbbox((0, 0), channel, font=ch_font)
    cw = bbox[2] - bbox[0]
    cx = (W - cw) // 2
    cy = int(H * 0.40)
    # Glow
    for offset, alpha in [(8, 25), (5, 50), (3, 75)]:
        for dx, dy in [(-offset, 0), (offset, 0), (0, -offset), (0, offset)]:
            draw.text((cx + dx, cy + dy), channel, font=ch_font, fill=(r, g, b, alpha))
    draw.text((cx + 2, cy + 2), channel, font=ch_font, fill=(0, 0, 0, 160))
    draw.text((cx, cy), channel, font=ch_font, fill=(255, 255, 255, 255))

    # Follow button
    btn_text = "اضغط متابعة" if is_arabic else "FOLLOW"
    if is_arabic:
        btn_text = _reshape_arabic(btn_text)
    btn_font = _get_font(36, language=language, bold=True)
    bbox = draw.textbbox((0, 0), btn_text, font=btn_font)
    bw = bbox[2] - bbox[0]
    btn_x = (W - bw) // 2
    btn_y = int(H * 0.52)
    btn_pad_x, btn_pad_y = 50, 14
    draw.rounded_rectangle(
        [btn_x - btn_pad_x, btn_y - btn_pad_y, btn_x + bw + btn_pad_x, btn_y + 38 + btn_pad_y],
        radius=30,
        fill=(r, g, b, 240),
    )
    draw.text((btn_x, btn_y), btn_text, font=btn_font, fill=(255, 255, 255, 255))

    # Sub-text
    sub_text = "لا تنسى تفعيل الإشعارات" if is_arabic else "Turn on notifications!"
    if is_arabic:
        sub_text = _reshape_arabic(sub_text)
    sub_font = _get_font(26, language=language, bold=False)
    bbox = draw.textbbox((0, 0), sub_text, font=sub_font)
    sw = bbox[2] - bbox[0]
    sx = (W - sw) // 2
    sy = int(H * 0.62)
    draw.text((sx, sy), sub_text, font=sub_font, fill=(200, 200, 200, 200))

    return np.array(img)


# ─── Segment slideshow helpers ───────────────────────────────────────────────

# Engagement prompts shown randomly between segments
_ENGAGEMENT_PROMPTS_AR = [
    "ما رأيك؟ 🤔", "شاركها مع صديقك! 📲", "هل كنت تعرف هذا؟ 😱",
    "اكتب رأيك في التعليقات 💬", "تابعنا لمزيد! 🔥", "معلومة صادمة! 😳",
]
_ENGAGEMENT_PROMPTS_EN = [
    "What do you think? 🤔", "Share with a friend! 📲", "Did you know this? 😱",
    "Comment below! 💬", "Follow for more! 🔥", "Mind blown! 😳",
]

HOOK_DURATION = 2.5  # seconds for the hook intro


def _build_hook_intro(W, H, title, badge_text, accent, language="en"):
    """Build a hook intro overlay: big title + badge + channel name.

    Shown during the first HOOK_DURATION seconds on top of the first segment image.
    Returns RGBA numpy array (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"

    # Dark overlay so title pops
    draw.rectangle([0, 0, W, H], fill=(0, 0, 0, 140))

    # ── Category badge at ~25% height ──
    badge_font = _get_font(30, language=language, bold=True)
    display_badge = _reshape_arabic(badge_text) if is_arabic else badge_text
    bbox = draw.textbbox((0, 0), display_badge, font=badge_font)
    bw = bbox[2] - bbox[0]
    bx = (W - bw) // 2
    by = int(H * 0.25)
    pad = 26
    draw.rounded_rectangle(
        [bx - pad, by - 10, bx + bw + pad, by + 42],
        radius=24, fill=(r, g, b, 235),
    )
    draw.text((bx, by), display_badge, font=badge_font, fill=(255, 255, 255, 255))

    # ── Big title in the center ──
    title_font = _get_font(62 if is_arabic else 54, language=language, bold=True)
    if is_arabic:
        title_lines = _wrap_and_reshape_arabic(title, wrap_width=16)
    else:
        title_lines = textwrap.fill(title.upper(), width=18).split("\n")

    line_h = 85 if is_arabic else 75
    total_h = len(title_lines) * line_h
    start_y = (H - total_h) // 2

    for i, line in enumerate(title_lines):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        lw = bbox[2] - bbox[0]
        lx = (W - lw) // 2
        ly = start_y + i * line_h
        # Glow effect (accent color)
        for offset, alpha in [(6, 30), (4, 55), (2, 80)]:
            for dx, dy in [(-offset, 0), (offset, 0), (0, -offset), (0, offset)]:
                draw.text((lx + dx, ly + dy), line, font=title_font, fill=(r, g, b, alpha))
        # Shadow
        draw.text((lx + 3, ly + 3), line, font=title_font, fill=(0, 0, 0, 180))
        # Main text
        draw.text((lx, ly), line, font=title_font, fill=(255, 255, 255, 255))

    # ── Channel name at ~75% height ──
    ch_font = _get_font(30, language="en", bold=True)
    channel = WATERMARK_TEXT
    bbox = draw.textbbox((0, 0), channel, font=ch_font)
    cw_px = bbox[2] - bbox[0]
    cx = (W - cw_px) // 2
    cy = int(H * 0.75)
    draw.text((cx + 2, cy + 2), channel, font=ch_font, fill=(0, 0, 0, 140))
    draw.text((cx, cy), channel, font=ch_font, fill=(r, g, b, 230))

    return np.array(img)


def _build_slide_counter(W, H, current, total, accent):
    """Slide counter badge (e.g. '2/5') in the top-right corner.

    Returns RGBA numpy array (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    font = _get_font(24, bold=True)
    text = f"{current}/{total}"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    tx = W - tw - 44
    ty = 68
    pad = 14
    draw.rounded_rectangle(
        [tx - pad, ty - 6, tx + tw + pad, ty + 30],
        radius=16, fill=(0, 0, 0, 160),
    )
    draw.text((tx, ty), text, font=font, fill=(r, g, b, 255))
    return np.array(img)


def _build_subtitle_bar(W, H, title, accent, language="en"):
    """Persistent small title bar at the very top of the frame.

    Returns RGBA numpy array (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"
    font = _get_font(20, language=language, bold=True)
    display = _reshape_arabic(title) if is_arabic else title.upper()
    bbox = draw.textbbox((0, 0), display, font=font)
    tw = bbox[2] - bbox[0]
    tx = (W - tw) // 2
    ty = 28
    # Thin semi-transparent bar across top
    draw.rectangle([0, 18, W, 52], fill=(0, 0, 0, 100))
    draw.text((tx, ty), display, font=font, fill=(r, g, b, 200))
    return np.array(img)


def _build_engagement_prompt(W, H, accent, language="en"):
    """Random engagement prompt shown briefly between segments.

    Returns RGBA numpy array (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"

    prompts = _ENGAGEMENT_PROMPTS_AR if is_arabic else _ENGAGEMENT_PROMPTS_EN
    text = random.choice(prompts)
    if is_arabic:
        # Reshape only the text part (emoji stays)
        text = _reshape_arabic(text)

    font = _get_font(34, language=language, bold=True)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    tx = (W - tw) // 2
    ty = int(H * 0.65)
    pad = 20
    draw.rounded_rectangle(
        [tx - pad, ty - 10, tx + tw + pad, ty + 44],
        radius=22, fill=(r, g, b, 200),
    )
    draw.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))
    return np.array(img)


def _build_segment_text_overlay(W, H, text, accent, language="en"):
    """Build a text overlay for a single segment: GRADIENT dark bar at
    the bottom 25 % of the frame with large wrapped white text.

    Returns an RGBA numpy array (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    is_arabic = language == "ar"
    font_size = 48 if is_arabic else 44
    font = _get_font(font_size, language=language, bold=True)

    # Wrap and reshape text for proper rendering
    clean = text.strip('"').strip()
    if is_arabic:
        lines = _wrap_and_reshape_arabic(clean, wrap_width=22)
    else:
        lines = textwrap.fill(clean, width=30).split("\n")

    line_h = 68 if is_arabic else 60
    total_text_h = len(lines) * line_h
    padding = 40

    bar_top = int(H * 0.75) - padding
    bar_bottom = int(H * 0.75) + total_text_h + padding
    bar_bottom = min(bar_bottom, H - 10)

    # ── Gradient bar (transparent at top → solid dark at bottom) ──
    gradient_h = bar_bottom - bar_top
    for y_off in range(gradient_h):
        progress = y_off / max(gradient_h - 1, 1)
        alpha = int(40 + 160 * progress)  # 40 → 200
        y = bar_top + y_off
        if 0 <= y < H:
            draw.line([(30, y), (W - 30, y)], fill=(0, 0, 0, alpha))

    # Draw text lines centered in the bar
    text_start_y = int(H * 0.75)
    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        lw = bbox[2] - bbox[0]
        lx = (W - lw) // 2
        ly = text_start_y + i * line_h
        # Black shadow / outline for readability
        for dx, dy in [(-2, -2), (-2, 2), (2, -2), (2, 2), (0, 3), (3, 0)]:
            draw.text((lx + dx, ly + dy), line, font=font, fill=(0, 0, 0, 200))
        # White text
        draw.text((lx, ly), line, font=font, fill=(255, 255, 255, 255))

    return np.array(img)


def _build_segment_badge(W, H, badge_text, accent, language="en"):
    """Category badge at the top of the frame for slideshow mode.

    Returns RGBA numpy array (H, W, 4).
    """
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r, g, b = accent
    is_arabic = language == "ar"
    font = _get_font(28 if is_arabic else 26, language=language, bold=True)
    display_text = _reshape_arabic(badge_text) if is_arabic else badge_text
    bbox = draw.textbbox((0, 0), display_text, font=font)
    tw = bbox[2] - bbox[0]
    tx = (W - tw) // 2
    ty = 60
    pad = 22
    draw.rounded_rectangle(
        [tx - pad, ty - 6, tx + tw + pad, ty + 34],
        radius=22,
        fill=(r, g, b, 235),
    )
    draw.text((tx, ty), display_text, font=font, fill=(255, 255, 255, 255))
    return np.array(img)


def _ken_burns_crop(bg_arr, W, H, t, seg_duration):
    """Apply Ken Burns slow zoom (1.0 -> 1.08) on a segment image.

    Args:
        bg_arr: numpy RGB array at (H, W, 3)
        W, H: target dimensions
        t: local time within this segment (0 .. seg_duration)
        seg_duration: how long this segment lasts

    Returns:
        RGB numpy array (H, W, 3)
    """
    progress = t / max(seg_duration, 0.01)
    zoom = 1.0 + 0.08 * progress
    cw = int(W / zoom)
    ch = int(H / zoom)
    x0 = (W - cw) // 2
    y0 = (H - ch) // 2
    cropped = bg_arr[y0:y0 + ch, x0:x0 + cw]
    return np.array(Image.fromarray(cropped).resize((W, H), Image.BILINEAR))


# ─── Main video creator ───────────────────────────────────────────────────────

def create_video(content, filename=None, audio_path=None):
    """Create a high-quality TikTok video.

    Supports two content formats:
      - **Legacy** (no "segments" key): single quote card with glassmorphism overlay.
      - **Segments**: image slideshow where each segment gets its own Pexels
        background, Ken Burns zoom, and text overlay with crossfade transitions.

    Args:
        content: dict with keys depending on format (see above)
        filename: output .mp4 filename (auto-generated if None)
        audio_path: path to TTS audio file

    Returns:
        (video_path, cover_path)
    """
    # ── Detect format ─────────────────────────────────────────────────────────
    segments = content.get("segments")
    if segments:
        return _create_video_segments(content, filename, audio_path)
    else:
        return _create_video_legacy(content, filename, audio_path)


def _create_video_legacy(content, filename, audio_path):
    """Original single-frame quote card video (unchanged logic)."""
    if filename is None:
        import datetime
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"video_{content['category']}_{ts}.mp4"

    output_path = os.path.join(OUTPUT_DIR, filename)
    category = content.get("category", "quote")
    # Use category-specific color theme if available, else random palette
    if category in CATEGORY_COLORS:
        palette = CATEGORY_COLORS[category]
    else:
        palette = random.choice(COLOR_PALETTES)
    accent = palette["accent"]
    bg_color = palette["bg"]

    # Audio duration
    if audio_path and os.path.exists(audio_path):
        audio_clip_obj = AudioFileClip(audio_path)
        duration = audio_clip_obj.duration + 2.0
    else:
        duration = 12.0
        audio_clip_obj = None

    W, H = VIDEO_WIDTH, VIDEO_HEIGHT
    language = content.get("language", "en")

    card_top = int(H * 0.20)
    card_bottom = int(H * 0.84)

    # ── Fetch background image (single fetch for speed) ─────────────────────
    print("[VIDEO] Fetching background image from Pexels...")
    bg1 = _fetch_background_image(category, W, H)

    if bg1 is not None:
        print(f"[VIDEO] Pexels background loaded for '{category}'")
        bg_arr = np.array(bg1)
    else:
        print("[VIDEO] Using gradient background (Pexels unavailable)")
        bg_arr = np.array(_make_gradient_bg(W, H, bg_color, accent))

    # ── Pre-build static RGBA layers ────────────────────────
    print("[VIDEO] Building layers...")
    vignette  = _build_vignette(W, H)
    card      = _build_card(W, H, accent, card_top, card_bottom)
    badge     = _build_badge(W, H, CATEGORY_BADGE.get(category, content["title"].upper()), accent, card_top, language)
    main_text = _build_main_text(W, H, content["main_text"], language, category, accent, card_top)
    subtitle  = _build_subtitle(W, H, content["subtitle"], language, accent, card_bottom)
    watermark = _build_watermark(W, H, WATERMARK_TEXT, accent) if WATERMARK_ENABLED else None
    outro     = _build_outro(W, H, accent)

    # ── Pre-darken background for speed (avoid per-frame float math) ────
    bg_dark = (bg_arr.astype(np.float32) * 0.52).clip(0, 255).astype(np.uint8)

    # Pre-composite static layers that don't animate (vignette + watermark)
    alpha_full = np.full((H, W, 1), 255, dtype=np.uint8)
    static_base = np.concatenate([bg_dark, alpha_full], axis=2)
    static_base = _alpha_over(static_base, vignette)
    if watermark is not None:
        static_wm = watermark  # applied separately since it's constant
    else:
        static_wm = None

    # Pre-composite the "fully visible" overlay (card+badge+text+subtitle all at 100%)
    full_overlay = _alpha_over(
        _alpha_over(
            _alpha_over(card, badge),
            main_text
        ),
        subtitle
    )

    # ── Frame composer (optimized) ───────────────────────────
    def make_frame(t):
        # 1. Ken Burns: slow zoom-in from 1.0x to 1.10x
        zoom = 1.0 + 0.10 * (t / duration)
        cw = int(W / zoom)
        ch = int(H / zoom)
        x0 = (W - cw) // 2
        y0 = (H - ch) // 2
        cropped = bg_dark[y0:y0 + ch, x0:x0 + cw]
        frame_rgb = np.array(Image.fromarray(cropped).resize((W, H), Image.BILINEAR))

        # 2. Convert to RGBA
        frame = np.concatenate([frame_rgb, alpha_full], axis=2)

        # 3. Vignette
        frame = _alpha_over(frame, vignette)

        # 4. Use full pre-composited overlay if all layers fully visible (t > 3.8s)
        if t > 3.8:
            frame = _alpha_over(frame, full_overlay)
        else:
            # Animate layers individually during intro
            frame = _alpha_over(frame, card, min(1.0, t / 1.0))
            frame = _alpha_over(frame, badge, min(1.0, max(0.0, (t - 0.8) / 0.80)))
            frame = _alpha_over(frame, main_text, min(1.0, max(0.0, (t - 1.6) / 1.20)))
            frame = _alpha_over(frame, subtitle, min(1.0, max(0.0, (t - 2.8) / 1.00)))

        # 5. Watermark
        if static_wm is not None:
            frame = _alpha_over(frame, static_wm, 0.7)

        # 6. Outro — last 2.0s
        outro_start = duration - 2.0
        if t > outro_start:
            outro_alpha = min(1.0, (t - outro_start) / 0.8)
            frame = _alpha_over(frame, outro, outro_alpha)

        # 7. Progress bar
        result = frame[:, :, :3].copy()
        prog = t / duration
        bar_w = max(0, int(W * prog))
        bar_y = H - 7
        r, g, b = accent
        result[bar_y:, :] = [max(0, r // 6), max(0, g // 6), max(0, b // 6)]
        if bar_w > 0:
            result[bar_y:, :bar_w] = [r, g, b]

        return result

    # ── Build and export ────────────────────────────────────
    video = VideoClip(make_frame, duration=duration)
    video = video.with_effects([
        moviepy.video.fx.FadeIn(0.4),
        moviepy.video.fx.FadeOut(0.7),
    ])

    # Save cover image at t=4.0s (text fully visible after slower fade-ins)
    print("[VIDEO] Saving cover image...")
    cover_frame = make_frame(4.0)
    cover_path = output_path.replace(".mp4", "_cover.jpg")
    Image.fromarray(cover_frame).save(cover_path, quality=95)
    print(f"[VIDEO] Cover: {cover_path}")

    # Export video
    print("[VIDEO] Rendering video...")
    temp_video = output_path.replace(".mp4", "_temp.mp4")
    video.write_videofile(
        temp_video,
        fps=VIDEO_FPS,
        codec="libx264",
        preset="ultrafast",
        threads=os.cpu_count() or 4,
        logger=None,
    )
    video.close()

    # Merge audio (and optional background music) with ffmpeg
    if audio_clip_obj:
        audio_clip_obj.close()
        _merge_audio(temp_video, output_path, audio_path, duration)
    else:
        os.rename(temp_video, output_path)

    print(f"[VIDEO] Created: {output_path}")
    return output_path, cover_path


def _generate_premium_cover(cover_path, bg_image_arr, W, H, title, badge_text,
                             accent, category, language="ar"):
    """Generate a premium, eye-catching cover/thumbnail image.

    Design:
    - Background image (darkened + blurred for depth)
    - Large bold title text with glow effect (centered)
    - Category badge at top
    - Channel name at bottom
    - Gradient overlay top+bottom for text readability
    - Accent-colored border frame
    """
    from PIL import ImageFilter

    # Start with background image
    bg = Image.fromarray(bg_image_arr).resize((W, H), Image.LANCZOS)
    # Darken + slight blur for depth
    bg = bg.point(lambda p: int(p * 0.4))
    bg = bg.filter(ImageFilter.GaussianBlur(radius=3))

    draw = ImageDraw.Draw(bg)
    r, g, b = accent

    # ── Top gradient (dark to transparent) ────────────────────────
    for y in range(300):
        alpha = int(180 * (1 - y / 300))
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, alpha) if bg.mode == "RGBA" else (0, 0, 0))

    # ── Bottom gradient (transparent to dark) ─────────────────────
    for y in range(H - 400, H):
        alpha = int(200 * ((y - (H - 400)) / 400))
        draw.line([(0, y), (W, y)], fill=(0, 0, 0))

    # ── Accent border frame ───────────────────────────────────────
    border_w = 6
    draw.rectangle([border_w, border_w, W - border_w, H - border_w],
                   outline=(r, g, b), width=border_w)

    # ── Category badge at top ─────────────────────────────────────
    badge_font = _get_font(38, language=language)
    display_badge = badge_text
    if language == "ar":
        try:
            display_badge = _reshape_arabic(badge_text)
        except Exception:
            pass

    badge_bbox = draw.textbbox((0, 0), display_badge, font=badge_font)
    badge_w = badge_bbox[2] - badge_bbox[0]
    badge_h = badge_bbox[3] - badge_bbox[1]
    badge_x = (W - badge_w) // 2
    badge_y = 120

    # Badge background pill
    pad = 20
    draw.rounded_rectangle(
        [badge_x - pad, badge_y - pad // 2, badge_x + badge_w + pad, badge_y + badge_h + pad],
        radius=25, fill=(r, g, b),
    )
    draw.text((badge_x, badge_y), display_badge, font=badge_font, fill=(255, 255, 255))

    # ── Title text (big, bold, centered with glow) ────────────────
    title_font = _get_font(72, language=language)
    display_title = title
    if language == "ar":
        try:
            lines = _wrap_and_reshape_arabic(title, wrap_width=14)
            display_title = "\n".join(lines)
        except Exception:
            pass
    else:
        display_title = textwrap.fill(title, width=18)

    title_bbox = draw.textbbox((0, 0), display_title, font=title_font)
    title_w = title_bbox[2] - title_bbox[0]
    title_h = title_bbox[3] - title_bbox[1]
    title_x = (W - title_w) // 2
    title_y = (H - title_h) // 2 - 50

    # Glow effect (draw text multiple times with offset in accent color)
    for ox, oy in [(-3, -3), (3, -3), (-3, 3), (3, 3), (0, -4), (0, 4), (-4, 0), (4, 0)]:
        draw.text((title_x + ox, title_y + oy), display_title, font=title_font,
                  fill=(r, g, b))

    # Main title text in white
    draw.text((title_x, title_y), display_title, font=title_font, fill=(255, 255, 255))

    # ── Channel name at bottom ────────────────────────────────────
    channel_font = _get_font(42, language=language)
    channel_text = WATERMARK_TEXT
    if language == "ar":
        try:
            channel_text = _reshape_arabic(WATERMARK_TEXT)
        except Exception:
            pass

    ch_bbox = draw.textbbox((0, 0), channel_text, font=channel_font)
    ch_w = ch_bbox[2] - ch_bbox[0]
    ch_x = (W - ch_w) // 2
    ch_y = H - 200

    # Accent underline
    draw.line([(ch_x - 20, ch_y + 60), (ch_x + ch_w + 20, ch_y + 60)],
              fill=(r, g, b), width=4)
    draw.text((ch_x, ch_y), channel_text, font=channel_font, fill=(255, 255, 255))

    # ── "Swipe up" / engagement hint ──────────────────────────────
    hint_font = _get_font(30, language=language)
    hint = "اضغط لمشاهدة الفيديو"
    if language == "ar":
        try:
            hint = _reshape_arabic(hint)
        except Exception:
            pass
    hint_bbox = draw.textbbox((0, 0), hint, font=hint_font)
    hint_w = hint_bbox[2] - hint_bbox[0]
    draw.text(((W - hint_w) // 2, H - 120), hint, font=hint_font, fill=(r, g, b))

    bg.save(cover_path, quality=95)
    print(f"[VIDEO-SEG] Premium cover saved: {cover_path}")
    return cover_path


def _create_video_segments(content, filename, audio_path):
    """Image slideshow video: one Pexels image per segment with Ken Burns zoom,
    text overlay, crossfade transitions, progress bar, badge, and watermark."""
    if filename is None:
        import datetime
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"video_{content['category']}_{ts}.mp4"

    output_path = os.path.join(OUTPUT_DIR, filename)
    category = content.get("category", "quote")

    if category in CATEGORY_COLORS:
        palette = CATEGORY_COLORS[category]
    else:
        palette = random.choice(COLOR_PALETTES)
    accent = palette["accent"]
    bg_color = palette["bg"]

    segments = content["segments"]
    num_segments = len(segments)

    # Audio duration + hook intro time
    audio_clip_obj = None
    if audio_path and os.path.exists(audio_path):
        audio_clip_obj = AudioFileClip(audio_path)
        duration = audio_clip_obj.duration + 2.0 + HOOK_DURATION
    else:
        duration = max(12.0, num_segments * 4.0) + HOOK_DURATION

    W, H = VIDEO_WIDTH, VIDEO_HEIGHT
    language = content.get("language", "en")
    crossfade = 0.5  # seconds of overlap between segments

    # Segment timing: segments share the time AFTER the hook intro
    seg_phase_dur = duration - HOOK_DURATION
    seg_dur = (seg_phase_dur + crossfade * (num_segments - 1)) / num_segments

    # ── Fetch one image per segment ───────────────────────────────────────────
    print(f"[VIDEO-SEG] Fetching {num_segments} images from Pexels...")
    seg_images = []  # list of numpy RGB arrays (H, W, 3)
    for idx, seg in enumerate(segments):
        kw = seg.get("image_keyword", "")
        print(f"[VIDEO-SEG]   segment {idx+1}/{num_segments}: keyword='{kw}'")
        img = _fetch_background_image(category, W, H, keyword=kw if kw else None)
        if img is None:
            img = _make_gradient_bg(W, H, bg_color, accent)
        arr = np.array(img)
        # Darken slightly so text is readable
        arr = (arr.astype(np.float32) * 0.55).clip(0, 255).astype(np.uint8)
        seg_images.append(arr)

    # ── Pre-build per-segment text overlays ───────────────────────────────────
    print("[VIDEO-SEG] Building text overlays...")
    seg_text_overlays = []
    for seg in segments:
        overlay = _build_segment_text_overlay(W, H, seg.get("text", ""), accent, language=language)
        seg_text_overlays.append(overlay)

    # ── Pre-build shared layers ───────────────────────────────────────────────
    vignette = _build_vignette(W, H)
    badge_text = CATEGORY_BADGE.get(category, content.get("title", category).upper())
    badge_layer = _build_segment_badge(W, H, badge_text, accent, language=language)
    watermark = _build_watermark(W, H, WATERMARK_TEXT, accent) if WATERMARK_ENABLED else None
    outro = _build_outro(W, H, accent, language=language)
    alpha_full = np.full((H, W, 1), 255, dtype=np.uint8)

    # ── NEW: Hook intro, slide counters, subtitle bar, engagement prompts ────
    title = content.get("title", "")
    hook_intro = _build_hook_intro(W, H, title, badge_text, accent, language=language)
    subtitle_bar = _build_subtitle_bar(W, H, title, accent, language=language)
    slide_counters = [
        _build_slide_counter(W, H, i + 1, num_segments, accent)
        for i in range(num_segments)
    ]
    # Pre-build a few engagement prompts (shown at random crossfade moments)
    engagement_layers = [
        _build_engagement_prompt(W, H, accent, language=language)
        for _ in range(num_segments)
    ]
    hook_dur = HOOK_DURATION

    # ── Frame composer (with hook intro, counters, subtitle, engagement) ─────
    def make_frame(t):
        step = seg_dur - crossfade

        # ── HOOK INTRO phase (first hook_dur seconds) ─────────────────────
        if t < hook_dur:
            # Show first segment image with hook overlay
            hook_t = t
            frame_rgb = _ken_burns_crop(seg_images[0], W, H, hook_t, hook_dur * 2)
            frame = np.concatenate([frame_rgb, alpha_full], axis=2)
            frame = _alpha_over(frame, vignette)

            # Hook intro fades in fast (0.3s), stays, then fades out at end
            if hook_t < 0.3:
                hook_alpha = hook_t / 0.3
            elif hook_t > hook_dur - 0.5:
                hook_alpha = (hook_dur - hook_t) / 0.5
            else:
                hook_alpha = 1.0
            frame = _alpha_over(frame, hook_intro, hook_alpha)

            # Progress bar
            result = frame[:, :, :3].copy()
            prog = t / duration
            bar_w = max(0, int(W * prog))
            bar_y = H - 7
            r, g, b = accent
            result[bar_y:, :] = [max(0, r // 6), max(0, g // 6), max(0, b // 6)]
            if bar_w > 0:
                result[bar_y:, :bar_w] = [r, g, b]
            return result

        # ── SEGMENTS phase (after hook) ───────────────────────────────────
        seg_t = t - hook_dur  # time within the segments phase

        # Primary segment index
        seg_idx = int(seg_t / step)
        seg_idx = min(seg_idx, num_segments - 1)
        local_t = seg_t - seg_idx * step

        # Render primary segment background with Ken Burns
        frame_rgb = _ken_burns_crop(seg_images[seg_idx], W, H, local_t, seg_dur)

        # Crossfade zone with NEXT segment
        in_crossfade = False
        blend_progress = 0.0
        if seg_idx < num_segments - 1 and local_t > (seg_dur - crossfade):
            in_crossfade = True
            blend_progress = (local_t - (seg_dur - crossfade)) / crossfade
            next_idx = seg_idx + 1
            next_local_t = max(0, seg_t - next_idx * step)
            next_rgb = _ken_burns_crop(seg_images[next_idx], W, H, next_local_t, seg_dur)
            frame_rgb = (
                frame_rgb.astype(np.float32) * (1.0 - blend_progress)
                + next_rgb.astype(np.float32) * blend_progress
            ).clip(0, 255).astype(np.uint8)

        # Convert to RGBA
        frame = np.concatenate([frame_rgb, alpha_full], axis=2)

        # Vignette
        frame = _alpha_over(frame, vignette)

        # Subtitle bar (persistent at top, subtle)
        frame = _alpha_over(frame, subtitle_bar, 0.7)

        # Badge at top
        frame = _alpha_over(frame, badge_layer)

        # Slide counter (top-right)
        frame = _alpha_over(frame, slide_counters[seg_idx])

        # Segment text overlay (gradient bar at bottom)
        text_alpha = min(1.0, local_t / 0.4)
        if in_crossfade:
            blend_t = blend_progress
            frame = _alpha_over(frame, seg_text_overlays[seg_idx], text_alpha * (1.0 - blend_t))
            next_idx = seg_idx + 1
            next_text_alpha = min(1.0, max(0.0, (seg_t - next_idx * step) / 0.4))
            frame = _alpha_over(frame, seg_text_overlays[next_idx], next_text_alpha * blend_t)

            # Engagement prompt during crossfade (brief flash)
            eng_alpha = 1.0 - abs(blend_t - 0.5) * 2  # peaks at middle of crossfade
            if eng_alpha > 0.1:
                frame = _alpha_over(frame, engagement_layers[seg_idx], eng_alpha * 0.85)
        else:
            frame = _alpha_over(frame, seg_text_overlays[seg_idx], text_alpha)

        # Watermark
        if watermark is not None:
            frame = _alpha_over(frame, watermark, 0.7)

        # Outro — last 2.5s (better CTA)
        outro_start = duration - 2.5
        if t > outro_start:
            outro_alpha = min(1.0, (t - outro_start) / 0.8)
            frame = _alpha_over(frame, outro, outro_alpha)

        # Progress bar
        result = frame[:, :, :3].copy()
        prog = t / duration
        bar_w = max(0, int(W * prog))
        bar_y = H - 7
        r, g, b = accent
        result[bar_y:, :] = [max(0, r // 6), max(0, g // 6), max(0, b // 6)]
        if bar_w > 0:
            result[bar_y:, :bar_w] = [r, g, b]

        return result

    # ── Build and export ──────────────────────────────────────────────────────
    print("[VIDEO-SEG] Rendering slideshow video...")
    video = VideoClip(make_frame, duration=duration)
    video = video.with_effects([
        moviepy.video.fx.FadeIn(0.4),
        moviepy.video.fx.FadeOut(0.7),
    ])

    # Premium cover image
    print("[VIDEO-SEG] Generating premium cover image...")
    cover_path = output_path.replace(".mp4", "_cover.jpg")
    _generate_premium_cover(
        cover_path, seg_images[0], W, H, title, badge_text,
        accent, category, language=language,
    )

    temp_video = output_path.replace(".mp4", "_temp.mp4")
    video.write_videofile(
        temp_video,
        fps=VIDEO_FPS,
        codec="libx264",
        preset="ultrafast",
        threads=os.cpu_count() or 4,
        logger=None,
    )
    video.close()

    # Generate transition sound effects
    transition_sound_path = None
    if num_segments > 1:
        try:
            whoosh_path = os.path.join(OUTPUT_DIR, "whoosh_transition.wav")
            _generate_transition_sound(whoosh_path, duration_ms=300)
            # Build a combined transition track: silence with whoosh at each transition
            transition_sound_path = _build_transition_track(
                whoosh_path, duration, num_segments, seg_dur, crossfade,
                HOOK_DURATION, OUTPUT_DIR,
            )
            print(f"[VIDEO-SEG] Transition sounds generated ({num_segments - 1} whooshes)")
        except Exception as e:
            print(f"[VIDEO-SEG] Could not generate transition sounds: {e}")
            transition_sound_path = None

    # Merge audio
    if audio_clip_obj:
        audio_clip_obj.close()
        _merge_audio(temp_video, output_path, audio_path, duration,
                     transition_sound=transition_sound_path)
    else:
        os.rename(temp_video, output_path)

    # Clean up temp transition files
    for tmp in [transition_sound_path, os.path.join(OUTPUT_DIR, "whoosh_transition.wav")]:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    print(f"[VIDEO-SEG] Created: {output_path}")
    return output_path, cover_path


# ─── Shared audio merge helper ────────────────────────────────────────────────

def _generate_transition_sound(output_path, duration_ms=300, sample_rate=44100):
    """Generate a short 'whoosh' transition sound effect as a WAV file.

    Uses a frequency sweep (high to low) with fade-in/fade-out for a clean swoosh.
    """
    import struct
    import wave
    import math

    n_samples = int(sample_rate * duration_ms / 1000)
    samples = []
    for i in range(n_samples):
        t = i / sample_rate
        progress = i / n_samples
        # Frequency sweep: 2000 Hz -> 200 Hz
        freq = 2000 * (1 - progress) + 200 * progress
        # Amplitude envelope: quick fade in, longer fade out
        if progress < 0.1:
            amp = progress / 0.1
        elif progress > 0.6:
            amp = (1 - progress) / 0.4
        else:
            amp = 1.0
        amp *= 0.3  # overall volume (subtle)
        sample = amp * math.sin(2 * math.pi * freq * t)
        # Add some noise for texture
        sample += amp * 0.15 * math.sin(2 * math.pi * freq * 1.5 * t)
        samples.append(int(sample * 32767))

    with wave.open(output_path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    return output_path


def _build_transition_track(whoosh_path, total_duration, num_segments, seg_dur,
                             crossfade, hook_duration, output_dir):
    """Build a WAV file with whoosh sounds placed at each segment transition timestamp."""
    import struct
    import wave

    sample_rate = 44100

    # Read the whoosh WAV
    with wave.open(whoosh_path, "r") as wf:
        whoosh_frames = wf.readframes(wf.getnframes())
        whoosh_samples = list(struct.unpack(f"<{wf.getnframes()}h", whoosh_frames))

    # Total samples for the full duration
    total_samples = int(total_duration * sample_rate)
    track = [0] * total_samples

    # Calculate transition timestamps (when each segment ends / next begins)
    step = seg_dur - crossfade
    for i in range(num_segments - 1):
        # Transition happens at hook_duration + (i+1)*step - crossfade/2
        transition_time = hook_duration + (i + 1) * step
        start_sample = int(transition_time * sample_rate) - len(whoosh_samples) // 2
        start_sample = max(0, start_sample)

        for j, s in enumerate(whoosh_samples):
            pos = start_sample + j
            if pos < total_samples:
                track[pos] = max(-32767, min(32767, track[pos] + s))

    out_path = os.path.join(output_dir, "transition_track.wav")
    with wave.open(out_path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(track)}h", *track))

    return out_path


def _merge_audio(temp_video, output_path, audio_path, duration, transition_sound=None):
    """Merge TTS audio (and optional background music + transition sounds) with a
    temp video file via FFmpeg, then remove the temp file."""
    import subprocess
    from moviepy.config import FFMPEG_BINARY

    music_file = None
    if MUSIC_ENABLED:
        music_dir = os.path.join(ASSETS_DIR, "music")
        if os.path.isdir(music_dir):
            mp3_files = [
                os.path.join(music_dir, f)
                for f in os.listdir(music_dir)
                if f.lower().endswith(".mp3")
            ]
            if mp3_files:
                music_file = random.choice(mp3_files)
                print(f"[VIDEO] Background music selected: {os.path.basename(music_file)}")
            else:
                print("[VIDEO] No .mp3 files found in assets/music -- skipping background music")
        else:
            print(f"[VIDEO] Music directory not found ({music_dir}) -- skipping background music")

    # Build FFmpeg command with all audio inputs
    inputs = ["-i", temp_video, "-i", audio_path]
    audio_idx = 1  # TTS is input 1
    next_idx = 2

    music_idx = None
    if music_file:
        inputs += ["-i", music_file]
        music_idx = next_idx
        next_idx += 1

    sfx_idx = None
    if transition_sound and os.path.exists(transition_sound):
        inputs += ["-i", transition_sound]
        sfx_idx = next_idx
        next_idx += 1

    # Build filter_complex
    vol = float(MUSIC_VOLUME)
    filter_parts = [f"[{audio_idx}:a]volume=1.0[tts]"]
    mix_inputs = "[tts]"
    mix_count = 1

    if music_idx is not None:
        filter_parts.append(f"[{music_idx}:a]volume={vol}[bg]")
        mix_inputs += "[bg]"
        mix_count += 1

    if sfx_idx is not None:
        filter_parts.append(f"[{sfx_idx}:a]volume=0.4[sfx]")
        mix_inputs += "[sfx]"
        mix_count += 1

    if mix_count > 1:
        filter_parts.append(f"{mix_inputs}amix=inputs={mix_count}:duration=shortest[aout]")
        filter_str = ";".join(filter_parts)

        result = subprocess.run(
            [
                FFMPEG_BINARY, "-y",
                *inputs,
                "-filter_complex", filter_str,
                "-map", "0:v",
                "-map", "[aout]",
                "-c:v", "libx264",
                "-c:a", "libmp3lame",
                "-b:a", "192k",
                "-ar", "44100",
                "-ac", "2",
                output_path,
            ],
            capture_output=True,
            text=True,
        )
    else:
        result = subprocess.run(
            [
                FFMPEG_BINARY, "-y",
                "-i", temp_video,
                "-i", audio_path,
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "192k",
                "-ar", "44100",
                "-ac", "2",
                "-shortest",
                output_path,
            ],
            capture_output=True,
            text=True,
        )

    if result.returncode != 0:
        print(f"[VIDEO] ffmpeg merge error: {result.stderr[-300:]}")
    os.remove(temp_video)


# ─── FAST video creator for LIVE mode ─────────────────────────────────────────

def create_video_fast(content, filename=None, audio_path=None):
    """Create a TikTok video FAST -- renders a single composited frame then
    uses FFmpeg to combine it with audio into a video.

    ~3-5 seconds total instead of 30-40 seconds.
    Still looks great: background + card + text + watermark.
    No per-frame animation (no Ken Burns, no fade-ins).

    Supports both legacy (main_text) and segments formats.

    Args:
        content: dict with keys: title, main_text, subtitle, category, language
                 OR segments format with content["segments"]
        filename: output .mp4 filename
        audio_path: path to TTS audio file

    Returns:
        (video_path, cover_path)
    """
    import subprocess
    from moviepy.config import FFMPEG_BINARY

    if filename is None:
        import datetime
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"video_{content['category']}_{ts}.mp4"

    output_path = os.path.join(OUTPUT_DIR, filename)
    category = content.get("category", "quote")

    if category in CATEGORY_COLORS:
        palette = CATEGORY_COLORS[category]
    else:
        palette = random.choice(COLOR_PALETTES)
    accent = palette["accent"]
    bg_color = palette["bg"]

    W, H = VIDEO_WIDTH, VIDEO_HEIGHT
    language = content.get("language", "en")

    # Audio duration
    if audio_path and os.path.exists(audio_path):
        audio_clip_obj = AudioFileClip(audio_path)
        duration = audio_clip_obj.duration + 2.0
        audio_clip_obj.close()
    else:
        duration = 12.0

    segments = content.get("segments")

    if segments:
        # ── Segments mode: pick a random segment, show its image + text ──────
        seg = random.choice(segments)
        kw = seg.get("image_keyword", "")
        bg_pil = _fetch_background_image(category, W, H, keyword=kw if kw else None)
        if bg_pil is None:
            bg_pil = _make_gradient_bg(W, H, bg_color, accent)
        bg_arr = np.array(bg_pil)
        bg_dark = (bg_arr.astype(np.float32) * 0.55).clip(0, 255).astype(np.uint8)

        alpha_full = np.full((H, W, 1), 255, dtype=np.uint8)
        frame = np.concatenate([bg_dark, alpha_full], axis=2)
        frame = _alpha_over(frame, _build_vignette(W, H))

        # Badge at top
        badge_text = CATEGORY_BADGE.get(category, content.get("title", category).upper())
        frame = _alpha_over(frame, _build_segment_badge(W, H, badge_text, accent, language=language))

        # Segment text overlay at bottom
        frame = _alpha_over(frame, _build_segment_text_overlay(W, H, seg.get("text", ""), accent, language=language))

        if WATERMARK_ENABLED:
            frame = _alpha_over(frame, _build_watermark(W, H, WATERMARK_TEXT, accent), 0.7)

        result = frame[:, :, :3]
    else:
        # ── Legacy mode: single card ─────────────────────────────────────────
        card_top = int(H * 0.20)
        card_bottom = int(H * 0.84)

        bg_pil = _fetch_background_image(category, W, H)
        if bg_pil is None:
            bg_pil = _make_gradient_bg(W, H, bg_color, accent)
        bg_arr = np.array(bg_pil)
        bg_dark = (bg_arr.astype(np.float32) * 0.52).clip(0, 255).astype(np.uint8)

        alpha_full = np.full((H, W, 1), 255, dtype=np.uint8)
        frame = np.concatenate([bg_dark, alpha_full], axis=2)

        frame = _alpha_over(frame, _build_vignette(W, H))
        frame = _alpha_over(frame, _build_card(W, H, accent, card_top, card_bottom))
        frame = _alpha_over(frame, _build_badge(
            W, H, CATEGORY_BADGE.get(category, content["title"].upper()),
            accent, card_top, language
        ))
        frame = _alpha_over(frame, _build_main_text(
            W, H, content["main_text"], language, category, accent, card_top
        ))
        frame = _alpha_over(frame, _build_subtitle(
            W, H, content["subtitle"], language, accent, card_bottom
        ))
        if WATERMARK_ENABLED:
            frame = _alpha_over(frame, _build_watermark(W, H, WATERMARK_TEXT, accent), 0.7)

        result = frame[:, :, :3]

    # Save as temporary image
    img_path = output_path.replace(".mp4", "_frame.jpg")
    cover_path = output_path.replace(".mp4", "_cover.jpg")
    Image.fromarray(result).save(img_path, quality=92)
    Image.fromarray(result).save(cover_path, quality=95)

    # ── FFmpeg: image + audio -> video (SUPER FAST, no Python frame rendering) ──
    if audio_path and os.path.exists(audio_path):
        # Pick background music if enabled
        music_file = None
        if MUSIC_ENABLED:
            music_dir = os.path.join(ASSETS_DIR, "music")
            if os.path.isdir(music_dir):
                mp3s = [os.path.join(music_dir, f) for f in os.listdir(music_dir) if f.lower().endswith(".mp3")]
                if mp3s:
                    music_file = random.choice(mp3s)

        if music_file:
            vol = float(MUSIC_VOLUME)
            cmd = [
                FFMPEG_BINARY, "-y",
                "-loop", "1", "-i", img_path,
                "-i", audio_path,
                "-i", music_file,
                "-filter_complex",
                f"[1:a]volume=1.0[tts];[2:a]volume={vol}[bg];[tts][bg]amix=inputs=2:duration=shortest[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "libx264", "-tune", "stillimage", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p",
                "-t", str(duration),
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                "-shortest",
                output_path,
            ]
        else:
            cmd = [
                FFMPEG_BINARY, "-y",
                "-loop", "1", "-i", img_path,
                "-i", audio_path,
                "-c:v", "libx264", "-tune", "stillimage", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p",
                "-t", str(duration),
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                "-shortest",
                output_path,
            ]
    else:
        cmd = [
            FFMPEG_BINARY, "-y",
            "-loop", "1", "-i", img_path,
            "-c:v", "libx264", "-tune", "stillimage", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            "-t", str(duration),
            output_path,
        ]

    print("[VIDEO-FAST] Encoding video from static frame...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[VIDEO-FAST] FFmpeg error: {res.stderr[-300:]}")

    # Cleanup temp image
    if os.path.exists(img_path):
        os.remove(img_path)

    print(f"[VIDEO-FAST] Created: {output_path}")
    return output_path, cover_path


# ─── GIF preview generator ────────────────────────────────────────────────────

def create_preview_gif(content, audio_path=None):
    """Creates a 3-second preview GIF at half resolution (540x960) at 8 FPS.

    Supports both legacy (single card) and segments (slideshow) formats.

    Args:
        content: dict (legacy or segments format)
        audio_path: unused, accepted for API symmetry

    Returns:
        gif_path: absolute path to the saved .gif file
    """
    import datetime

    GIF_W, GIF_H = 540, 960
    GIF_FPS = 8
    GIF_DURATION = 3.0

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    category = content.get("category", "quote")
    gif_filename = f"preview_{category}_{ts}.gif"
    gif_path = os.path.join(OUTPUT_DIR, gif_filename)

    # Use category-specific color theme if available
    if category in CATEGORY_COLORS:
        palette = CATEGORY_COLORS[category]
    else:
        palette = random.choice(COLOR_PALETTES)
    accent = palette["accent"]
    bg_color = palette["bg"]

    duration = GIF_DURATION
    language = content.get("language", "en")
    W, H = GIF_W, GIF_H

    segments = content.get("segments")

    if segments:
        # ── Segments mode GIF ────────────────────────────────────────────────
        num_segments = len(segments)
        crossfade = 0.3
        seg_dur = (duration + crossfade * (num_segments - 1)) / num_segments

        print(f"[GIF] Fetching {min(num_segments, 3)} images for slideshow preview...")
        seg_images = []
        for idx, seg in enumerate(segments):
            kw = seg.get("image_keyword", "")
            img = _fetch_background_image(category, W, H, keyword=kw if kw else None)
            if img is None:
                img = _make_gradient_bg(W, H, bg_color, accent)
            arr = np.array(img)
            arr = (arr.astype(np.float32) * 0.55).clip(0, 255).astype(np.uint8)
            seg_images.append(arr)

        seg_text_overlays = []
        for seg in segments:
            overlay = _build_segment_text_overlay(W, H, seg.get("text", ""), accent, language=language)
            seg_text_overlays.append(overlay)

        vignette = _build_vignette(W, H)
        badge_text = CATEGORY_BADGE.get(category, content.get("title", category).upper())
        badge_layer = _build_segment_badge(W, H, badge_text, accent, language=language)
        watermark = _build_watermark(W, H, WATERMARK_TEXT, accent) if WATERMARK_ENABLED else None
        alpha_full = np.full((H, W, 1), 255, dtype=np.uint8)

        def make_frame_gif(t):
            step = seg_dur - crossfade
            seg_idx = int(t / step)
            seg_idx = min(seg_idx, num_segments - 1)
            local_t = t - seg_idx * step

            frame_rgb = _ken_burns_crop(seg_images[seg_idx], W, H, local_t, seg_dur)

            if seg_idx < num_segments - 1 and local_t > (seg_dur - crossfade):
                blend = (local_t - (seg_dur - crossfade)) / crossfade
                next_idx = seg_idx + 1
                next_local_t = max(0, t - next_idx * step)
                next_rgb = _ken_burns_crop(seg_images[next_idx], W, H, next_local_t, seg_dur)
                frame_rgb = (
                    frame_rgb.astype(np.float32) * (1.0 - blend)
                    + next_rgb.astype(np.float32) * blend
                ).clip(0, 255).astype(np.uint8)

            frame = np.concatenate([frame_rgb, alpha_full], axis=2)
            frame = _alpha_over(frame, vignette)
            frame = _alpha_over(frame, badge_layer)

            text_alpha = min(1.0, local_t / 0.3)
            if seg_idx < num_segments - 1 and local_t > (seg_dur - crossfade):
                bp = (local_t - (seg_dur - crossfade)) / crossfade
                frame = _alpha_over(frame, seg_text_overlays[seg_idx], text_alpha * (1.0 - bp))
                next_idx = seg_idx + 1
                nta = min(1.0, max(0.0, (t - next_idx * step) / 0.3))
                frame = _alpha_over(frame, seg_text_overlays[next_idx], nta * bp)
            else:
                frame = _alpha_over(frame, seg_text_overlays[seg_idx], text_alpha)

            if watermark is not None:
                frame = _alpha_over(frame, watermark, 0.7)

            result = frame[:, :, :3].copy()
            prog = t / duration
            bar_w = max(0, int(W * prog))
            bar_y = H - 7
            r, g, b = accent
            result[bar_y:, :] = [max(0, r // 6), max(0, g // 6), max(0, b // 6)]
            if bar_w > 0:
                result[bar_y:, :bar_w] = [r, g, b]
            return result

    else:
        # ── Legacy mode GIF ──────────────────────────────────────────────────
        card_top = int(H * 0.20)
        card_bottom = int(H * 0.84)

        print("[GIF] Fetching background image for preview...")
        bg_pil = _fetch_background_image(category, W, H)
        if bg_pil is None:
            bg_pil = _make_gradient_bg(W, H, bg_color, accent)
        bg_arr = np.array(bg_pil)

        print("[GIF] Building preview layers...")
        vignette  = _build_vignette(W, H)
        card      = _build_card(W, H, accent, card_top, card_bottom)
        badge     = _build_badge(W, H, CATEGORY_BADGE.get(category, content["title"].upper()), accent, card_top, language)
        main_text = _build_main_text(W, H, content["main_text"], language, category, accent, card_top)
        subtitle  = _build_subtitle(W, H, content["subtitle"], language, accent, card_bottom)
        watermark = _build_watermark(W, H, WATERMARK_TEXT, accent) if WATERMARK_ENABLED else None
        outro     = _build_outro(W, H, accent)

        def make_frame_gif(t):
            zoom = 1.0 + 0.10 * (t / duration)
            cw = int(W / zoom)
            ch = int(H / zoom)
            x0 = (W - cw) // 2
            y0 = (H - ch) // 2
            cropped = bg_arr[y0:y0 + ch, x0:x0 + cw]
            frame_rgb = np.array(Image.fromarray(cropped).resize((W, H), Image.BILINEAR))
            frame_rgb = (frame_rgb.astype(np.float32) * 0.52).clip(0, 255).astype(np.uint8)
            alpha_full = np.full((H, W, 1), 255, dtype=np.uint8)
            frame = np.concatenate([frame_rgb, alpha_full], axis=2)
            frame = _alpha_over(frame, vignette)
            frame = _alpha_over(frame, card, min(1.0, t / 0.6))
            frame = _alpha_over(frame, badge, min(1.0, max(0.0, (t - 0.4) / 0.45)))
            frame = _alpha_over(frame, main_text, min(1.0, max(0.0, (t - 0.85) / 0.70)))
            frame = _alpha_over(frame, subtitle, min(1.0, max(0.0, (t - 1.6) / 0.50)))

            if watermark is not None:
                frame = _alpha_over(frame, watermark, 0.7)

            outro_start = duration - 1.5
            if t > outro_start:
                outro_alpha = min(1.0, (t - outro_start) / 0.5)
                frame = _alpha_over(frame, outro, outro_alpha)

            result = frame[:, :, :3].copy()
            prog = t / duration
            bar_w = max(0, int(W * prog))
            bar_y = H - 7
            r, g, b = accent
            result[bar_y:, :] = [max(0, r // 6), max(0, g // 6), max(0, b // 6)]
            if bar_w > 0:
                result[bar_y:, :bar_w] = [r, g, b]
            return result

    print("[GIF] Rendering frames...")
    n_frames = int(GIF_DURATION * GIF_FPS)
    frames_pil = []
    for i in range(n_frames):
        t = i / GIF_FPS
        frame_arr = make_frame_gif(t)
        frames_pil.append(Image.fromarray(frame_arr.astype(np.uint8), "RGB"))

    print(f"[GIF] Saving preview GIF ({n_frames} frames @ {GIF_FPS} fps)...")
    frames_pil[0].save(
        gif_path,
        save_all=True,
        append_images=frames_pil[1:],
        duration=int(1000 / GIF_FPS),  # milliseconds per frame
        loop=0,
        optimize=True,
    )
    print(f"[GIF] Preview saved: {gif_path}")
    return gif_path


if __name__ == "__main__":
    # Legacy test
    test_content = {
        "category": "quote",
        "title": "Daily Motivation",
        "main_text": "هل تعلم أن دماغك يحذف 90% من ذكرياتك كل ليلة؟",
        "subtitle": "معلومات مدهشة",
        "language": "ar",
    }
    path, cover = create_video(test_content, "test_video.mp4")
    print(f"Video: {path}")
    print(f"Cover: {cover}")

    # Segments test
    test_segments = {
        "category": "هل_تعلم",
        "title": "جسمك أغرب مما تتخيل",
        "language": "ar",
        "segments": [
            {"text": "معدتك تنتج حمضاً يذيب المعادن.", "image_keyword": "stomach acid science"},
            {"text": "عظامك أقوى من الفولاذ بخمس مرات.", "image_keyword": "skeleton bones strong"},
            {"text": "قلبك ينبض 100 ألف مرة كل يوم.", "image_keyword": "heart beat red"},
        ],
    }
    path2, cover2 = create_video(test_segments, "test_video_segments.mp4")
    print(f"Segments Video: {path2}")
    print(f"Segments Cover: {cover2}")
