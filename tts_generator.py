"""Text-to-Speech generator using free Microsoft Edge TTS.

Features:
  - Category-specific voice selection (dramatic for horror, warm for stories, etc.)
  - Speed control per category (slower for suspense, faster for energy)
  - SSML pauses and emphasis for natural speech
  - Multiple voices for variety within each category
"""
import asyncio
import os
import re
import random
import edge_tts
from config import TTS_VOICE, TTS_RATE, OUTPUT_DIR

# ─── Voice pool per language ─────────────────────────────────
VOICES = {
    "en": [
        "en-US-ChristopherNeural",
        "en-US-GuyNeural",
        "en-GB-RyanNeural",
        "en-AU-WilliamNeural",
        "en-US-AriaNeural",
    ],
    "ar": [
        "ar-AE-HamdanNeural",
        "ar-SA-HamedNeural",
        "ar-EG-ShakirNeural",
    ],
    "fr": [
        "fr-FR-HenriNeural",
        "fr-FR-DeniseNeural",
    ],
    "es": [
        "es-ES-AlvaroNeural",
        "es-MX-JorgeNeural",
    ],
}

# ─── Category-specific voice + speed mapping ──────────────────
# Each category gets: preferred voice(s), speech rate, and style notes
CATEGORY_VOICE_MAP = {
    "قصص_مرعبة": {
        "voices": ["ar-SA-HamedNeural"],          # Deep Saudi voice = dramatic
        "rate": "-18%",                            # Slow for suspense
        "pitch": "-5Hz",                           # Lower pitch = creepy
    },
    "أسرار_الأثرياء": {
        "voices": ["ar-AE-HamdanNeural"],          # Clear confident UAE voice
        "rate": "-8%",                             # Slightly slow = authoritative
        "pitch": "+0Hz",
    },
    "رياضة": {
        "voices": ["ar-EG-ShakirNeural"],          # Egyptian = energetic, passionate
        "rate": "+5%",                             # Faster = excitement
        "pitch": "+3Hz",
    },
    "ألغاز": {
        "voices": ["ar-AE-HamdanNeural", "ar-SA-HamedNeural"],
        "rate": "-5%",                             # Normal pace, pauses do the work
        "pitch": "+0Hz",
    },
    "قصص_قصيرة": {
        "voices": ["ar-EG-ShakirNeural"],          # Egyptian = great storytelling voice
        "rate": "-10%",                            # Slower for narrative feel
        "pitch": "+0Hz",
    },
    "مقارنات": {
        "voices": ["ar-AE-HamdanNeural"],          # Clear, factual
        "rate": "-3%",
        "pitch": "+0Hz",
    },
    "حيل_ذكية": {
        "voices": ["ar-AE-HamdanNeural", "ar-EG-ShakirNeural"],
        "rate": "+0%",                             # Normal, practical
        "pitch": "+0Hz",
    },
    "مواقف_محرجة": {
        "voices": ["ar-EG-ShakirNeural"],          # Egyptian = best for comedy
        "rate": "+3%",                             # Slightly fast = funny energy
        "pitch": "+2Hz",
    },
    "هل_تعلم": {
        "voices": ["ar-AE-HamdanNeural", "ar-SA-HamedNeural"],
        "rate": "-5%",
        "pitch": "+0Hz",
    },
    "علم_نفس": {
        "voices": ["ar-SA-HamedNeural"],           # Deep = mysterious psychology
        "rate": "-12%",                            # Slow = dramatic reveals
        "pitch": "-3Hz",
    },
    "صحة": {
        "voices": ["ar-AE-HamdanNeural"],          # Clear, trustworthy
        "rate": "-5%",
        "pitch": "+0Hz",
    },
    "غرائب": {
        "voices": ["ar-SA-HamedNeural"],           # Deep = mysterious
        "rate": "-10%",
        "pitch": "-2Hz",
    },
    "تاريخ": {
        "voices": ["ar-SA-HamedNeural", "ar-AE-HamdanNeural"],
        "rate": "-8%",                             # Slower = storytelling
        "pitch": "+0Hz",
    },
    "تكنولوجيا": {
        "voices": ["ar-AE-HamdanNeural"],          # Modern, clear
        "rate": "-3%",
        "pitch": "+0Hz",
    },
}

_DEFAULT_LANGUAGE = "en"


def get_category_voice(category: str, language: str = "ar") -> tuple:
    """Return (voice, rate, pitch) for a given category.

    Returns:
        Tuple of (voice_name, rate_string, pitch_string)
    """
    if language != "ar" or category not in CATEGORY_VOICE_MAP:
        pool = VOICES.get(language) or VOICES.get(_DEFAULT_LANGUAGE, [])
        voice = random.choice(pool) if pool else TTS_VOICE
        return voice, TTS_RATE, "+0Hz"

    cat_config = CATEGORY_VOICE_MAP[category]
    voice = random.choice(cat_config["voices"])
    rate = cat_config.get("rate", TTS_RATE)
    pitch = cat_config.get("pitch", "+0Hz")
    return voice, rate, pitch


def get_random_voice(language: str = "en") -> str:
    """Return a randomly selected Edge TTS voice for the given language."""
    pool = VOICES.get(language) or VOICES.get(_DEFAULT_LANGUAGE)
    if pool:
        return random.choice(pool)
    return TTS_VOICE


# ─── SSML Enhancement ─────────────────────────────────────────

def _add_ssml_pauses(text: str, category: str = "") -> str:
    """Add natural pauses to Arabic text for better TTS delivery.

    Rules:
    - After each sentence (. or ،) → short pause
    - Before CTA (تابع) → longer pause
    - For riddles: before answer reveal → long dramatic pause
    - For horror: after scary sentences → medium pause
    """
    # Add pause before CTA
    text = re.sub(r'(تابع\s)', r'... \1', text)

    # Add pause after periods and Arabic comma
    text = text.replace(". ", "... ")
    text = text.replace("، ", "،... ")

    # Category-specific pauses
    if category == "ألغاز":
        # Long pause before answer reveal
        text = re.sub(r'(الجواب[:\s])', r'...... \1', text)
        # Pause after "فكر"
        text = re.sub(r'(فكر[\.٠]*)', r'\1......', text)

    elif category == "قصص_مرعبة":
        # Dramatic pauses after scary words
        scary_words = ["اختفى", "مرعب", "مخيف", "ظلام", "أشباح", "صراخ", "دم", "ميت"]
        for word in scary_words:
            text = text.replace(word, word + "...")

    elif category == "مقارنات":
        # Pause before revealing winner
        text = re.sub(r'(الفائز|يفوز|النتيجة)', r'... \1', text)

    elif category == "قصص_قصيرة":
        # Pause before twist/ending
        text = re.sub(r'(لكن|ولكن|المفاجأة|فجأة)', r'... \1', text)

    elif category == "أسرار_الأثرياء":
        # Emphasis pause before key numbers/stats
        text = re.sub(r'(\d+%)', r'... \1', text)

    # Clean up multiple dots
    text = re.sub(r'\.{7,}', '......', text)
    text = re.sub(r'\s{2,}', ' ', text)

    return text


def _build_ssml(text: str, voice: str, rate: str, pitch: str,
                category: str = "") -> str:
    """Build SSML markup for enhanced speech.

    Adds:
    - Voice selection
    - Rate and pitch control
    - Break tags for natural pauses
    - Emphasis on key segments
    """
    # Convert pause dots to SSML break tags
    # 3 dots = short pause, 6 dots = long pause
    ssml_text = text.replace("......", '<break time="800ms"/>')
    ssml_text = ssml_text.replace("...", '<break time="400ms"/>')

    # Wrap sentences in prosody for the hook (first sentence gets emphasis)
    sentences = ssml_text.split('<break')
    if len(sentences) > 1:
        # First sentence = hook → slightly louder
        sentences[0] = f'<prosody volume="+15%">{sentences[0].strip()}</prosody> '
        ssml_text = '<break'.join(sentences)

    ssml = f'''<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="ar-SA">
    <voice name="{voice}">
        <prosody rate="{rate}" pitch="{pitch}">
            {ssml_text}
        </prosody>
    </voice>
</speak>'''

    return ssml


# ─── Core generation ──────────────────────────────────────────

async def _generate_speech(text: str, output_path: str, voice: str = TTS_VOICE,
                           rate: str = TTS_RATE) -> str:
    """Async core: generate speech and save to file (plain text mode)."""
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(output_path)
    return output_path


async def _generate_speech_ssml(ssml: str, output_path: str) -> str:
    """Async core: generate speech from SSML markup."""
    communicate = edge_tts.Communicate(ssml, "")
    # edge_tts doesn't support raw SSML directly in Communicate(),
    # so we fall back to using text with pauses embedded
    await communicate.save(output_path)
    return output_path


def generate_audio(text: str, filename: str = "speech.mp3",
                   language: str = "en", category: str = "") -> str:
    """Convert text to speech with category-aware voice, speed, and pauses.

    Args:
        text: Text to convert to speech.
        filename: Output filename (placed inside OUTPUT_DIR).
        language: Language code — "en", "ar", "fr", "es".
        category: Content category for voice/speed selection.

    Returns:
        Absolute path to the saved audio file.
    """
    output_path = os.path.join(OUTPUT_DIR, filename)

    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    # Get category-specific voice and speed
    voice, rate, pitch = get_category_voice(category, language)

    # Add SSML-style pauses to the text
    enhanced_text = _add_ssml_pauses(text, category=category)

    # edge_tts uses rate and pitch directly in Communicate
    communicate = edge_tts.Communicate(enhanced_text, voice, rate=rate, pitch=pitch)
    asyncio.run(communicate.save(output_path))

    print(f"[TTS] Audio saved ({language}, voice={voice}, rate={rate}, pitch={pitch}): {output_path}")
    return output_path


async def list_voices():
    """List all available Edge TTS voices (filtered to common locales)."""
    voices = await edge_tts.list_voices()
    for v in voices:
        locale = v.get("Locale", "")
        if any(locale.startswith(code) for code in ("ar-", "en-", "fr-", "es-")):
            print(f"{v['ShortName']} - {v['Gender']} - {locale}")


if __name__ == "__main__":
    # Quick smoke test
    print("Testing category-specific voices...")

    test_cases = [
        ("قصص_مرعبة", "في بيت قديم وجدوا باباً مغلقاً. لا أحد يعرف ما خلفه. الجيران يسمعون طرقاً كل ليلة."),
        ("أسرار_الأثرياء", "90% من المليارديرات يستيقظون قبل الخامسة. يقرؤون كتاباً كل أسبوع."),
        ("رياضة", "كريستيانو سجل أكثر من 900 هدف! يركض 33 كيلومتر في الساعة."),
        ("ألغاز", "رجل وُجد ميتاً في غرفة مغلقة. فكر... الجواب: سمكة في حوض سقط!"),
        ("مواقف_محرجة", "تشوف شخص من بعيد وتلوح له بحماس. يطلع ما يعرفك!"),
    ]

    for cat, text in test_cases:
        voice, rate, pitch = get_category_voice(cat, "ar")
        print(f"\n  Category: {cat}")
        print(f"  Voice: {voice}, Rate: {rate}, Pitch: {pitch}")
        enhanced = _add_ssml_pauses(text, category=cat)
        print(f"  Enhanced: {enhanced[:80]}...")
        generate_audio(text, f"test_{cat}.mp3", language="ar", category=cat)

    print("\nAll tests done!")
