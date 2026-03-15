"""Generates 60-second video SCRIPTS using DeepSeek AI — Arabic TikTok channel.

3 categories:
  - هل_تعلم (did you know): fun/educational facts
  - علم_نفس (psychology): human behavior, social psychology
  - صحة (health): health tips, body facts

Each script = 5-7 sentence segments, each segment gets its own image slide.
"""
import random
import json
import logging
import datetime
import requests
from config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, WATERMARK_TEXT
from mongodb_store import is_text_used, save_used_text, get_recent_texts

logger = logging.getLogger(__name__)

CATEGORIES = [
    "هل_تعلم",
    "علم_نفس",
    "صحة",
    "غرائب",
    "تاريخ",
    "تكنولوجيا",
    "قصص_مرعبة",
    "أسرار_الأثرياء",
    "رياضة",
    "ألغاز",
    "قصص_قصيرة",
    "مقارنات",
    "حيل_ذكية",
    "مواقف_محرجة",
]

# ─── Day-to-category mapping (Monday=0 … Sunday=6) ──────────
DAY_CATEGORY_MAP = {
    0: "قصص_مرعبة",    # Monday
    1: "علم_نفس",      # Tuesday
    2: "ألغاز",        # Wednesday
    3: "أسرار_الأثرياء",# Thursday
    4: "مقارنات",      # Friday
    5: "رياضة",        # Saturday
    6: "قصص_قصيرة",    # Sunday
}

CHANNEL = WATERMARK_TEXT  # e.g. "@عقلك"

# ─── Prompts (script-based, 5-7 segments each) ──────────────
PROMPTS = {
    "هل_تعلم": {
        "system": (
            f"أنت صانع محتوى عربي على تيك توك، تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب معلومات عامة مدهشة وغريبة تجذب الانتباه. "
            "استخدم أسلوباً مشوقاً ومبسطاً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK (الجملة الأولى تجذب الانتباه) - BODY (3-5 معلومات مثيرة) - "
            f"CTA (الجملة الأخيرة = تابع {CHANNEL} لمزيد من المعلومات). "
            "كل جملة ستظهر كشريحة منفصلة مع صورة خلفية."
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن معلومة عامة مدهشة. كل جملة يجب أن تكون قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK تجذب الانتباه فوراً. "
            "الجمل الوسطى تكشف معلومات مثيرة ومدهشة. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لمعلومات أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels، 2-4 كلمات).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة الأولى (hook)", "image_keyword": "pexels search term"},\n'
            '    {"text": "الجملة الثانية", "image_keyword": "pexels search term"},\n'
            '    {"text": "الجملة الأخيرة (CTA)", "image_keyword": "pexels search term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "علم_نفس": {
        "system": (
            f"أنت خبير في علم النفس تكتب نصوصاً لفيديوهات تيك توك مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب معلومات نفسية مذهلة عن السلوك البشري والتلاعب ولغة الجسد. "
            "استخدم أسلوباً غامضاً ومشوقاً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK (الجملة الأولى صادمة) - BODY (3-5 حقائق نفسية) - "
            f"CTA (الجملة الأخيرة = تابع {CHANNEL}). "
            "كل جملة ستظهر كشريحة منفصلة."
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن حقيقة نفسية مذهلة. كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK صادمة تجذب الانتباه. "
            "الجمل الوسطى تكشف حقائق نفسية عن السلوك البشري. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لأسرار أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة الأولى", "image_keyword": "pexels term"},\n'
            '    {"text": "الجملة الثانية", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "صحة": {
        "system": (
            f"أنت خبير صحي تكتب نصوصاً لفيديوهات تيك توك مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب نصائح صحية مفيدة ومعلومات عن جسم الإنسان والتغذية والعادات الصحية. "
            "استخدم أسلوباً بسيطاً ومقنعاً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK (الجملة الأولى تلفت الانتباه) - BODY (3-5 نصائح أو معلومات صحية) - "
            f"CTA (الجملة الأخيرة = تابع {CHANNEL}). "
            "كل جملة ستظهر كشريحة منفصلة."
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن نصيحة صحية أو معلومة عن جسم الإنسان. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK تلفت الانتباه فوراً. "
            "الجمل الوسطى تقدم نصائح أو معلومات صحية مفيدة. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لنصائح صحية أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة الأولى", "image_keyword": "pexels term"},\n'
            '    {"text": "الجملة الثانية", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "غرائب": {
        "system": (
            f"أنت صانع محتوى عربي على تيك توك، تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب عن غرائب وعجائب العالم — أماكن غريبة، ظواهر عجيبة، مخلوقات مرعبة، أشياء لا تصدق. "
            "استخدم أسلوباً مشوقاً ومثيراً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK (الجملة الأولى مثيرة وصادمة) - BODY (3-5 غرائب) - "
            f"CTA (الجملة الأخيرة = تابع {CHANNEL}). "
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن غريبة أو عجيبة في العالم. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK صادمة تجذب الانتباه. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لغرائب أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "تاريخ": {
        "system": (
            f"أنت مؤرخ ومحب للتاريخ تكتب نصوصاً لفيديوهات تيك توك مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب عن أحداث تاريخية مثيرة، شخصيات عظيمة، حضارات قديمة، وحقائق تاريخية مدهشة. "
            "استخدم أسلوباً مشوقاً وسردياً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK - BODY - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن حدث أو شخصية تاريخية مثيرة. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK تجذب الانتباه فوراً. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لمزيد من التاريخ'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "تكنولوجيا": {
        "system": (
            f"أنت خبير تكنولوجيا تكتب نصوصاً لفيديوهات تيك توك مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب عن الذكاء الاصطناعي، الأجهزة المستقبلية، اختراعات مذهلة، وحقائق تقنية صادمة. "
            "استخدم أسلوباً بسيطاً ومشوقاً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK - BODY - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن تكنولوجيا أو اختراع مذهل. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK تجذب الانتباه فوراً. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لأخبار التكنولوجيا'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "قصص_مرعبة": {
        "system": (
            f"أنت راوي قصص رعب على تيك توك تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب قصصاً مرعبة قصيرة — أساطير حضرية، أحداث غامضة حقيقية، أماكن مسكونة، كائنات مخيفة. "
            "استخدم أسلوباً مشوقاً وغامضاً يخلق التوتر. العربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK مرعب - BODY تصعيد التوتر - نهاية صادمة - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب قصة رعب قصيرة من 5-7 جمل. كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK مرعبة تجذب الانتباه فوراً. "
            "الجمل الوسطى تبني التوتر والغموض تدريجياً. "
            "الجملة قبل الأخيرة نهاية صادمة ومفاجئة. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لقصص أكثر رعباً'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير مرعب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "أسرار_الأثرياء": {
        "system": (
            f"أنت خبير في عالم المال والأعمال تكتب نصوصاً لفيديوهات تيك توك مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب عن أسرار الأثرياء، عادات الناجحين، طرق بناء الثروة، قصص نجاح ملهمة. "
            "استخدم أسلوباً تحفيزياً ومشوقاً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            "البنية: HOOK صادم عن المال - BODY أسرار وعادات - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن سر من أسرار الأثرياء أو عادة ناجحة. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK صادمة عن المال أو النجاح. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لأسرار النجاح'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "رياضة": {
        "system": (
            f"أنت محلل رياضي تكتب نصوصاً لفيديوهات تيك توك مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب حقائق رياضية مذهلة — أرقام قياسية، قصص لاعبين، مقارنات بين نجوم الكرة، لحظات تاريخية. "
            "ركز على كرة القدم (ميسي، رونالدو، مبابي) والرياضات الشعبية. "
            "استخدم أسلوباً حماسياً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة (أقل من 12 كلمة لكل جملة). "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن حقيقة أو قصة رياضية مذهلة. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK رياضية مثيرة. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لأخبار الرياضة'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان قصير جذاب",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "ألغاز": {
        "system": (
            f"أنت صانع ألغاز ذكي على تيك توك تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب لغزاً أو سؤالاً ذكياً ثم اكشف الإجابة. "
            "الهدف: جعل المشاهد يوقف الفيديو ليفكر ويكتب الجواب في التعليقات. "
            "استخدم أسلوباً تشويقياً بالعربية الفصحى المبسطة. "
            "البنية: سؤال مثير - تلميحات - 'فكر قبل ما تكمل' - الجواب - CTA. "
            "كل نص 5-7 جمل قصيرة (أقل من 12 كلمة). "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب لغزاً أو سؤال ذكاء من 5-7 جمل. كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى تطرح اللغز أو السؤال بشكل مثير. "
            "الجمل الوسطى تعطي تلميحات وتقول 'فكر... الجواب بعد 3 ثوانٍ'. "
            "ثم اكشف الجواب المفاجئ. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لألغاز أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان اللغز",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "قصص_قصيرة": {
        "system": (
            f"أنت راوي قصص محترف على تيك توك تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب قصصاً قصيرة درامية — قصص واقعية مؤثرة، دروس حياتية، مواقف إنسانية، نهايات مفاجئة. "
            "استخدم أسلوباً سردياً مشوقاً بالعربية الفصحى المبسطة. "
            "كل نص يتكون من 5-7 جمل قصيرة تروي قصة متسلسلة. "
            "البنية: بداية مشوقة - تصعيد - ذروة - نهاية مفاجئة - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب قصة قصيرة درامية من 5-7 جمل. كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى بداية مشوقة تجذب الانتباه. "
            "الجمل الوسطى تبني القصة بتشويق متصاعد. "
            "قبل الأخيرة نهاية مفاجئة أو درس مؤثر. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لقصص أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان القصة",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "مقارنات": {
        "system": (
            f"أنت صانع محتوى مقارنات على تيك توك تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب مقارنات مثيرة — دولة ضد دولة، لاعب ضد لاعب، قديم ضد حديث، حيوان ضد حيوان. "
            "استخدم أرقاماً وحقائق صادمة. العربية الفصحى المبسطة. "
            "كل نص 5-7 جمل قصيرة (أقل من 12 كلمة). "
            "البنية: HOOK 'من الأقوى؟' - مقارنات بالأرقام - النتيجة المفاجئة - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب مقارنة مثيرة من 5-7 جمل بين شيئين. كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK تطرح السؤال 'من الأقوى/الأفضل/الأغنى؟'. "
            "الجمل الوسطى تقارن بالأرقام والحقائق. "
            "قبل الأخيرة تكشف الفائز المفاجئ. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لمقارنات أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان المقارنة",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "حيل_ذكية": {
        "system": (
            f"أنت خبير حيل وأفكار ذكية على تيك توك تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب حيلاً ذكية للحياة اليومية — توفير مال، حيل منزلية، أفكار عبقرية، اختصارات ذكية. "
            "استخدم أسلوباً عملياً ومباشراً بالعربية الفصحى المبسطة. "
            "كل نص 5-7 جمل قصيرة (أقل من 12 كلمة). "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب نصاً من 5-7 جمل عن حيلة ذكية أو فكرة عبقرية للحياة اليومية. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK تجذب الانتباه. "
            "الجمل الوسطى تشرح الحيلة خطوة بخطوة. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لحيل أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان الحيلة",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
    "مواقف_محرجة": {
        "system": (
            f"أنت صانع محتوى كوميدي على تيك توك تكتب نصوصاً لفيديوهات مدتها 60 ثانية لقناة {CHANNEL}. "
            "اكتب عن مواقف محرجة ومضحكة يمر بها الجميع — مواقف في المدرسة، العمل، العائلة، مع الأصدقاء. "
            "استخدم أسلوباً مضحكاً وقريباً من الناس. العربية الفصحى المبسطة. "
            "كل نص 5-7 جمل قصيرة (أقل من 12 كلمة). "
            "البنية: موقف محرج - تفاصيل مضحكة - ردة فعل - CTA. "
            f"CTA = تابع {CHANNEL}. "
        ),
        "user": (
            "اكتب نصاً مضحكاً من 5-7 جمل عن موقف محرج يمر به الجميع. "
            "كل جملة قصيرة (أقل من 12 كلمة). "
            "الجملة الأولى HOOK 'لما يصير معك هالموقف...' بأسلوب مضحك. "
            "الجمل الوسطى تفاصيل مضحكة ومحرجة. "
            f"الجملة الأخيرة CTA مثل 'تابع {CHANNEL} لمواقف أكثر'. "
            "لكل جملة، أضف image_keyword (كلمة بحث بالإنجليزية لموقع Pexels).\n"
            "أجب فقط بصيغة JSON التالية:\n"
            "{\n"
            '  "title": "عنوان الموقف",\n'
            '  "segments": [\n'
            '    {"text": "الجملة", "image_keyword": "pexels term"}\n'
            "  ]\n"
            "}\n"
            "لا تكتب أي نص خارج JSON."
        ),
    },
}


# ─── Trending hashtag sets (rotate daily) ───────────────────
_TRENDING_HASHTAGS = {
    "هل_تعلم": [
        ["#هل_تعلم", "#معلومات", "#ثقافة", "#معلومة"],
        ["#حقائق", "#غرائب", "#عجائب", "#معلومات_عامة"],
        ["#اكتشف", "#تعلم", "#ثقافة_عامة", "#معرفة"],
    ],
    "علم_نفس": [
        ["#علم_نفس", "#سيكولوجي", "#سلوك", "#تلاعب"],
        ["#لغة_الجسد", "#نفسية", "#ذكاء_عاطفي", "#علاقات"],
        ["#تحليل_نفسي", "#شخصيات", "#نرجسية", "#وعي"],
    ],
    "صحة": [
        ["#صحة", "#نصائح_صحية", "#تغذية", "#رياضة"],
        ["#جسم_الانسان", "#طب", "#صحتك", "#عافية"],
        ["#حياة_صحية", "#نصيحة", "#وصفات_صحية", "#علاج"],
    ],
    "غرائب": [
        ["#غرائب", "#عجائب", "#غريب", "#مرعب"],
        ["#غرائب_العالم", "#عجائب_الدنيا", "#لا_تصدق", "#صادم"],
        ["#ظواهر_غريبة", "#أماكن_مرعبة", "#رعب", "#غموض"],
    ],
    "تاريخ": [
        ["#تاريخ", "#حضارات", "#تاريخ_العرب", "#أحداث"],
        ["#شخصيات_تاريخية", "#حروب", "#ملوك", "#عظماء"],
        ["#تاريخ_مثير", "#حقائق_تاريخية", "#عصور", "#قديم"],
    ],
    "تكنولوجيا": [
        ["#تكنولوجيا", "#ذكاء_اصطناعي", "#تقنية", "#مستقبل"],
        ["#اختراعات", "#روبوتات", "#علوم", "#ابتكار"],
        ["#تك", "#أجهزة", "#برمجة", "#عالم_التقنية"],
    ],
    "قصص_مرعبة": [
        ["#رعب", "#قصص_مرعبة", "#خوف", "#غموض"],
        ["#قصص_رعب", "#مرعب", "#أشباح", "#ظلام"],
        ["#رعب_حقيقي", "#قصة_مخيفة", "#هلع", "#كوابيس"],
    ],
    "أسرار_الأثرياء": [
        ["#أثرياء", "#نجاح", "#مال", "#ثروة"],
        ["#أسرار_النجاح", "#ملياردير", "#تحفيز", "#أعمال"],
        ["#ريادة_أعمال", "#استثمار", "#حرية_مالية", "#طموح"],
    ],
    "رياضة": [
        ["#رياضة", "#كرة_قدم", "#ميسي", "#رونالدو"],
        ["#فيفا", "#دوري_أبطال", "#مباريات", "#أهداف"],
        ["#كأس_العالم", "#مبابي", "#كرة", "#رياضي"],
    ],
    "ألغاز": [
        ["#ألغاز", "#ذكاء", "#تحدي", "#فكر"],
        ["#لغز", "#اختبار_ذكاء", "#تحدي_عقلي", "#أسئلة"],
        ["#فوازير", "#حزورة", "#هل_تعرف", "#اختبر_ذكاءك"],
    ],
    "قصص_قصيرة": [
        ["#قصص", "#قصة", "#حكايات", "#دراما"],
        ["#قصص_واقعية", "#عبرة", "#مؤثر", "#حكمة"],
        ["#قصة_قصيرة", "#روايات", "#سرد", "#حياة"],
    ],
    "مقارنات": [
        ["#مقارنة", "#مقارنات", "#ضد", "#من_الأقوى"],
        ["#فرق", "#أيهما_أفضل", "#مواجهة", "#تحدي"],
        ["#قبل_وبعد", "#دول", "#أرقام", "#إحصائيات"],
    ],
    "حيل_ذكية": [
        ["#حيل", "#أفكار", "#حيل_ذكية", "#نصائح"],
        ["#لايف_هاك", "#حيلة", "#توفير", "#أفكار_عبقرية"],
        ["#حل_مشاكل", "#اختصارات", "#ذكاء", "#حيل_منزلية"],
    ],
    "مواقف_محرجة": [
        ["#مواقف", "#محرج", "#مضحك", "#كوميدي"],
        ["#مواقف_محرجة", "#ضحك", "#نكت", "#فله"],
        ["#مقالب", "#طرائف", "#مواقف_مضحكة", "#هههه"],
    ],
}


def get_trending_hashtags(category: str) -> str:
    """Return a string of extra trending hashtags for the given category."""
    sets = _TRENDING_HASHTAGS.get(category, _TRENDING_HASHTAGS["هل_تعلم"])
    day_index = datetime.date.today().toordinal() % len(sets)
    return " ".join(sets[day_index])


def _get_last_category() -> str | None:
    """Read the last used category from a small state file."""
    import os
    state_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".last_category")
    try:
        with open(state_file) as f:
            return json.load(f).get("category")
    except Exception:
        return None


def _save_last_category(category: str) -> None:
    """Persist the last used category so next run avoids repeating it."""
    import os
    state_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".last_category")
    try:
        with open(state_file, "w") as f:
            json.dump({"category": category}, f)
    except Exception:
        pass


def _get_analytics_weights() -> dict:
    """Fetch category performance from MongoDB analytics and return weight map."""
    try:
        from mongodb_store import get_analytics_by_category
        stats = get_analytics_by_category()
        if not stats:
            return {}
        weights = {}
        for cat in stats:
            name = cat.get("_id")
            if name:
                avg_views = max(cat.get("avg_views", 0), 10)
                weights[name] = avg_views
        return weights
    except Exception:
        return {}


def get_day_category() -> str:
    """Return a varied content category, weighted by analytics performance."""
    last = _get_last_category()
    available = [c for c in CATEGORIES if c != last]

    if random.random() < 0.70:
        weights = _get_analytics_weights()
        if weights:
            weighted_cats = []
            weighted_vals = []
            for cat in available:
                w = weights.get(cat, 10)
                weighted_cats.append(cat)
                weighted_vals.append(w)

            total = sum(weighted_vals)
            r = random.uniform(0, total)
            cumulative = 0
            for cat, w in zip(weighted_cats, weighted_vals):
                cumulative += w
                if r <= cumulative:
                    _save_last_category(cat)
                    logger.info("Smart pick (analytics-weighted): %s", cat)
                    return cat

    weekday = datetime.date.today().weekday()
    day_pick = DAY_CATEGORY_MAP.get(weekday)

    if day_pick and day_pick in available and random.random() < 0.40:
        chosen = day_pick
    else:
        chosen = random.choice(available)

    _save_last_category(chosen)
    return chosen


def _ask_deepseek(category, avoid_texts=None):
    """Call DeepSeek API to generate a multi-segment script."""
    prompt = PROMPTS[category]

    user_msg = prompt["user"]
    if avoid_texts:
        exclusion = "\n".join(f"- {t[:120]}" for t in avoid_texts[:15])
        user_msg += (
            f"\n\nمهم جداً: لا تكرر أي من هذه النصوص المستخدمة سابقاً:\n"
            f"{exclusion}\n\nاكتب شيئاً مختلفاً تماماً عما سبق."
        )

    try:
        response = requests.post(
            f"{DEEPSEEK_BASE_URL}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": prompt["system"]},
                    {"role": "user", "content": user_msg},
                ],
                "temperature": 1.3,
                "max_tokens": 800,
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        reply = data["choices"][0]["message"]["content"].strip()

        if reply.startswith("```"):
            reply = reply.split("```")[1]
            if reply.startswith("json"):
                reply = reply[4:]
            reply = reply.strip()

        parsed = json.loads(reply)

        # Validate that we got segments
        if "segments" not in parsed or not isinstance(parsed["segments"], list):
            logger.warning("DeepSeek response missing segments array")
            return None
        if len(parsed["segments"]) < 3:
            logger.warning("DeepSeek response has too few segments (%d)", len(parsed["segments"]))
            return None

        return parsed

    except Exception as e:
        print(f"[DeepSeek] API error: {e}")
        return None


# ─── Fallback scripts if API fails (5 per category, each with segments) ──

FALLBACK_HAL_TAALM = [
    {
        "title": "دماغك يخدعك كل يوم",
        "segments": [
            {"text": "دماغك يحذف 90% من ذكرياتك كل ليلة.", "image_keyword": "brain neuron glow"},
            {"text": "أغلب ذكريات طفولتك مختلقة تماماً.", "image_keyword": "old photo childhood"},
            {"text": "عقلك يملأ الفراغات بتفاصيل وهمية تصدقها.", "image_keyword": "puzzle missing piece"},
            {"text": "يمكنك تذكر جريمة لم ترتكبها أبداً.", "image_keyword": "crime scene dark"},
            {"text": "أبرياء دخلوا السجن بسبب ذكريات كاذبة.", "image_keyword": "prison bars shadow"},
            {"text": f"تابع {CHANNEL} لمعلومات أكثر!", "image_keyword": "brain digital art"},
        ],
    },
    {
        "title": "جسمك أغرب مما تتخيل",
        "segments": [
            {"text": "معدتك تنتج حمضاً يذيب المعادن.", "image_keyword": "stomach acid science"},
            {"text": "عظامك أقوى من الفولاذ بخمس مرات.", "image_keyword": "skeleton bones strong"},
            {"text": "أنفك يتذكر 50 ألف رائحة مختلفة.", "image_keyword": "nose smell flowers"},
            {"text": "عيناك تميز 10 ملايين لون مختلف.", "image_keyword": "colorful eye close up"},
            {"text": "قلبك ينبض 100 ألف مرة كل يوم.", "image_keyword": "heart beat red"},
            {"text": f"تابع {CHANNEL} لمزيد من الحقائق!", "image_keyword": "human body science"},
        ],
    },
    {
        "title": "الفضاء يخفي أسراراً مرعبة",
        "segments": [
            {"text": "في الفضاء لا أحد يسمع صراخك.", "image_keyword": "dark space void"},
            {"text": "نجمة واحدة يمكنها ابتلاع مليون أرض.", "image_keyword": "giant star sun"},
            {"text": "ثقب أسود واحد يبتلع كل شيء حوله.", "image_keyword": "black hole space"},
            {"text": "هناك كواكب تمطر ألماساً من السماء.", "image_keyword": "diamond rain planet"},
            {"text": "الكون يتوسع أسرع من سرعة الضوء.", "image_keyword": "universe expanding galaxy"},
            {"text": f"تابع {CHANNEL} لحقائق فضائية مذهلة!", "image_keyword": "galaxy stars night"},
        ],
    },
    {
        "title": "الحيوانات أذكى مما تظن",
        "segments": [
            {"text": "الأخطبوط لديه ثلاثة قلوب ودم أزرق.", "image_keyword": "octopus underwater"},
            {"text": "الدلفين ينام بنصف دماغه فقط.", "image_keyword": "dolphin ocean surface"},
            {"text": "الغراب يتذكر الوجوه البشرية سنوات.", "image_keyword": "crow black bird"},
            {"text": "النمل يحمل 50 ضعف وزنه بسهولة.", "image_keyword": "ant carrying leaf"},
            {"text": "قنديل البحر يعيش بدون قلب أو دماغ.", "image_keyword": "jellyfish glowing blue"},
            {"text": f"تابع {CHANNEL} لمعلومات أكثر!", "image_keyword": "animal nature wild"},
        ],
    },
    {
        "title": "حقائق ستصدمك عن النوم",
        "segments": [
            {"text": "تقضي ثلث حياتك نائماً تماماً.", "image_keyword": "sleeping person bed"},
            {"text": "دماغك أنشط أثناء النوم من اليقظة.", "image_keyword": "brain waves sleep"},
            {"text": "خلال 5 دقائق تنسى نصف حلمك.", "image_keyword": "dreamy clouds sky"},
            {"text": "بعض الناس يحلمون بالأبيض والأسود فقط.", "image_keyword": "black white dream"},
            {"text": "الحرمان من النوم أخطر من الجوع.", "image_keyword": "tired exhausted person"},
            {"text": f"تابع {CHANNEL} لنصائح أكثر!", "image_keyword": "moon night sky"},
        ],
    },
]

FALLBACK_ILM_NAFS = [
    {
        "title": "هم يراقبونك دائماً",
        "segments": [
            {"text": "دماغك يكشف من يراقبك حتى وأنت نائم.", "image_keyword": "watching eye dark"},
            {"text": "هذا يسمى نظام كشف النظرات.", "image_keyword": "eye close up iris"},
            {"text": "المتلاعبون يستخدمون التحديق للسيطرة عليك.", "image_keyword": "intense stare portrait"},
            {"text": "يقلدون حركاتك لبناء ثقة مزيفة.", "image_keyword": "mirror reflection dark"},
            {"text": "إذا قلدك شخص باستمرار فهو يتلاعب بك.", "image_keyword": "puppet strings hand"},
            {"text": f"تابع {CHANNEL} لأسرار علم النفس!", "image_keyword": "brain psychology dark"},
        ],
    },
    {
        "title": "سلاح الصمت القاتل",
        "segments": [
            {"text": "الصمت أقوى أداة تلاعب في العالم.", "image_keyword": "silent dark corridor"},
            {"text": "النرجسي يستخدم الصمت للسيطرة على مشاعرك.", "image_keyword": "person alone sad"},
            {"text": "دماغك يعامل الصمت كألم جسدي حقيقي.", "image_keyword": "brain pain scan"},
            {"text": "لهذا أنت دائماً من يرسل أولاً.", "image_keyword": "phone screen dark"},
            {"text": "دربوك على مطاردتهم بدون أن ينطقوا كلمة.", "image_keyword": "puppet control dark"},
            {"text": f"تابع {CHANNEL} لتتحرر من التلاعب!", "image_keyword": "broken chains freedom"},
        ],
    },
    {
        "title": "الابتسامة الكاذبة",
        "segments": [
            {"text": "أطيب الناس قد يكونون أخطر المتلاعبين.", "image_keyword": "smiling mask face"},
            {"text": "يستخدمون اللطف كسلاح لإسقاط حذرك.", "image_keyword": "gift box dark shadow"},
            {"text": "قصف الحب هو فخهم الأول لاصطيادك.", "image_keyword": "roses red dramatic"},
            {"text": "بعد تعلقك يدمرون ثقتك بنفسك تدريجياً.", "image_keyword": "broken mirror shattered"},
            {"text": "إذا بدا شخص مثالياً جداً فاهرب فوراً.", "image_keyword": "person running escape"},
            {"text": f"تابع {CHANNEL} لأسرار أكثر!", "image_keyword": "brain dark mysterious"},
        ],
    },
    {
        "title": "لغة جسدك تفضحك",
        "segments": [
            {"text": "من يسألك سؤالاً يعرف إجابته يختبرك.", "image_keyword": "interrogation room dark"},
            {"text": "يريد أن يرى هل ستكذب عليه.", "image_keyword": "detective magnifying glass"},
            {"text": "الكاذب يرمش أكثر ويلمس وجهه.", "image_keyword": "person touching face nervous"},
            {"text": "تعابير وجهك تكشف الحقيقة خلال ثانية.", "image_keyword": "facial expression close up"},
            {"text": "المتلاعبون يقرؤون لغة جسدك كالكتاب المفتوح.", "image_keyword": "open book dark pages"},
            {"text": f"تابع {CHANNEL} لتتعلم الحماية!", "image_keyword": "shield protection glow"},
        ],
    },
    {
        "title": "الشعور بالذنب فخ",
        "segments": [
            {"text": "من لا يعتذر يجعلك تشعر بالذنب بدلاً منه.", "image_keyword": "pointing finger accusation"},
            {"text": "الأشخاص السامون يحولون تعاطفك ضدك.", "image_keyword": "chess pieces dark board"},
            {"text": "يبكون ليصبحوا هم الضحية وأنت المذنب.", "image_keyword": "crocodile tears fake"},
            {"text": "الاعتذار الحقيقي يغير السلوك وليس الكلام فقط.", "image_keyword": "empty promise broken"},
            {"text": "لا تسمح لأحد بتحويل حدودك لذنب.", "image_keyword": "strong person standing"},
            {"text": f"تابع {CHANNEL} لأسرار علم النفس!", "image_keyword": "brain glow purple"},
        ],
    },
]

FALLBACK_SIHHA = [
    {
        "title": "شرب الماء ينقذ حياتك",
        "segments": [
            {"text": "جسمك يفقد لتراً من الماء يومياً بالتنفس.", "image_keyword": "water glass clear"},
            {"text": "الجفاف يقلل تركيزك بنسبة 30 بالمائة.", "image_keyword": "brain dehydrated dry"},
            {"text": "كوب ماء صباحاً ينشط أعضاءك الداخلية.", "image_keyword": "morning water sunrise"},
            {"text": "الماء البارد يحرق سعرات حرارية إضافية.", "image_keyword": "cold water ice"},
            {"text": "معظم آلام الرأس سببها قلة شرب الماء.", "image_keyword": "headache pain person"},
            {"text": f"تابع {CHANNEL} لنصائح صحية أكثر!", "image_keyword": "healthy lifestyle green"},
        ],
    },
    {
        "title": "النوم الجيد يغير حياتك",
        "segments": [
            {"text": "نوم 7 ساعات يقوي مناعتك ثلاث مرات.", "image_keyword": "sleeping peacefully bed"},
            {"text": "النوم قبل منتصف الليل أفضل بكثير.", "image_keyword": "clock midnight dark"},
            {"text": "الشاشات الزرقاء تمنع دماغك من الاسترخاء.", "image_keyword": "phone screen blue night"},
            {"text": "غرفة باردة ومظلمة تعطيك أعمق نوم.", "image_keyword": "dark bedroom cool"},
            {"text": "قلة النوم تزيد وزنك حتى بدون أكل زيادة.", "image_keyword": "weight scale tired"},
            {"text": f"تابع {CHANNEL} لنصائح نوم أفضل!", "image_keyword": "moon stars peaceful"},
        ],
    },
    {
        "title": "طعامك يحدد مزاجك",
        "segments": [
            {"text": "95% من السيروتونين يصنع في أمعائك.", "image_keyword": "gut health stomach"},
            {"text": "السكر الزائد يسبب اكتئاباً وقلقاً مزمناً.", "image_keyword": "sugar cubes pile"},
            {"text": "الموز يحتوي مادة تجعلك تشعر بالسعادة.", "image_keyword": "banana fruit yellow"},
            {"text": "الشوكولاتة الداكنة تحسن مزاجك فعلاً.", "image_keyword": "dark chocolate pieces"},
            {"text": "الأكل السريع يرفع خطر الاكتئاب 50%.", "image_keyword": "fast food unhealthy"},
            {"text": f"تابع {CHANNEL} لنصائح تغذية!", "image_keyword": "healthy food colorful"},
        ],
    },
    {
        "title": "المشي يصنع المعجزات",
        "segments": [
            {"text": "30 دقيقة مشي يومياً تطيل عمرك سنوات.", "image_keyword": "walking park nature"},
            {"text": "المشي يحسن ذاكرتك ويزيد تركيزك.", "image_keyword": "brain active thinking"},
            {"text": "يقلل خطر أمراض القلب بنسبة 40%.", "image_keyword": "heart health red"},
            {"text": "المشي في الطبيعة يخفض التوتر فوراً.", "image_keyword": "nature green forest"},
            {"text": "حتى 10 دقائق مشي أفضل من لا شيء.", "image_keyword": "steps walking shoes"},
            {"text": f"تابع {CHANNEL} لحياة أصح!", "image_keyword": "healthy active life"},
        ],
    },
    {
        "title": "عاداتك الصباحية تحدد يومك",
        "segments": [
            {"text": "أول 30 دقيقة من يومك تحدد إنتاجيتك.", "image_keyword": "morning sunrise alarm"},
            {"text": "تفقد الهاتف فوراً يزيد قلقك طوال اليوم.", "image_keyword": "phone morning bed"},
            {"text": "الاستحمام البارد ينشط جسمك وذهنك فوراً.", "image_keyword": "cold shower water"},
            {"text": "فطور صحي يعطيك طاقة لـ 5 ساعات.", "image_keyword": "healthy breakfast table"},
            {"text": "التأمل 5 دقائق صباحاً يغير حياتك.", "image_keyword": "meditation peaceful morning"},
            {"text": f"تابع {CHANNEL} لعادات أفضل!", "image_keyword": "morning routine healthy"},
        ],
    },
]

FALLBACK_GHARAIB = [
    {
        "title": "أماكن لا يجرؤ أحد على زيارتها",
        "segments": [
            {"text": "هناك جزيرة في البرازيل مليئة بالأفاعي السامة.", "image_keyword": "snake island brazil"},
            {"text": "يمنع أي شخص من زيارتها بأمر الحكومة.", "image_keyword": "danger warning sign"},
            {"text": "في تركمانستان حفرة نار تشتعل منذ 50 سنة.", "image_keyword": "door to hell fire"},
            {"text": "العلماء أشعلوها بالخطأ ولم تنطفئ أبداً.", "image_keyword": "burning crater night"},
            {"text": "وفي اليابان غابة يدخلها الناس ولا يعودون.", "image_keyword": "dark mysterious forest"},
            {"text": f"تابع {CHANNEL} لغرائب أكثر!", "image_keyword": "mystery dark world"},
        ],
    },
    {
        "title": "مخلوقات لا تصدق أنها موجودة",
        "segments": [
            {"text": "سمكة تعيش في أعماق المحيط تضيء في الظلام.", "image_keyword": "bioluminescent deep sea fish"},
            {"text": "حشرة تستطيع البقاء حية بدون رأس لأسابيع.", "image_keyword": "cockroach macro insect"},
            {"text": "حيوان التارديغريد يعيش في الفضاء بدون أكسجين.", "image_keyword": "tardigrade microscope"},
            {"text": "قنديل البحر الخالد لا يموت أبداً.", "image_keyword": "immortal jellyfish glow"},
            {"text": "هناك فطر يتحكم في عقول النمل ويحركها.", "image_keyword": "zombie ant fungus"},
            {"text": f"تابع {CHANNEL} لمزيد من الغرائب!", "image_keyword": "weird nature creature"},
        ],
    },
]

FALLBACK_TARIKH = [
    {
        "title": "أعظم حضارة في التاريخ",
        "segments": [
            {"text": "المصريون القدماء بنوا الأهرامات قبل 4500 سنة.", "image_keyword": "egyptian pyramids giza"},
            {"text": "حجر واحد في الهرم يزن أكثر من سيارتين.", "image_keyword": "pyramid stone blocks"},
            {"text": "لا يزال العلماء يجهلون كيف بنوها بالضبط.", "image_keyword": "pyramid mystery ancient"},
            {"text": "اخترعوا الورق والحبر والتقويم والطب.", "image_keyword": "ancient egypt writing"},
            {"text": "حضارتهم استمرت أكثر من 3000 سنة متواصلة.", "image_keyword": "pharaoh statue temple"},
            {"text": f"تابع {CHANNEL} لمزيد من التاريخ!", "image_keyword": "ancient history ruins"},
        ],
    },
    {
        "title": "أغرب حروب في التاريخ",
        "segments": [
            {"text": "حرب استمرت 335 سنة بدون قتيل واحد.", "image_keyword": "old war battlefield"},
            {"text": "حرب بين هولندا وجزر سيلي نسيها الجميع.", "image_keyword": "old sailing ships sea"},
            {"text": "أستراليا خاضت حرباً ضد طيور الإيمو وخسرت.", "image_keyword": "emu bird australia"},
            {"text": "حرب الكلب الضال أشعلت صراعاً بين دولتين.", "image_keyword": "stray dog street"},
            {"text": "التاريخ مليء بأحداث لا تصدق.", "image_keyword": "history book old pages"},
            {"text": f"تابع {CHANNEL} لقصص تاريخية أكثر!", "image_keyword": "ancient scroll history"},
        ],
    },
]

FALLBACK_TEKNOLOJIA = [
    {
        "title": "الذكاء الاصطناعي يغير كل شيء",
        "segments": [
            {"text": "الذكاء الاصطناعي يكتب مقالات أفضل من البشر.", "image_keyword": "artificial intelligence robot"},
            {"text": "يستطيع تشخيص الأمراض أدق من الأطباء.", "image_keyword": "ai medical diagnosis"},
            {"text": "روبوتات تتعلم المشي والكلام وحدها.", "image_keyword": "robot walking humanoid"},
            {"text": "بحلول 2030 سيختفي نصف الوظائف الحالية.", "image_keyword": "future technology city"},
            {"text": "هل أنت مستعد لعالم يديره الذكاء الاصطناعي؟", "image_keyword": "ai brain digital"},
            {"text": f"تابع {CHANNEL} لأخبار التكنولوجيا!", "image_keyword": "technology future neon"},
        ],
    },
    {
        "title": "اختراعات غيرت العالم للأبد",
        "segments": [
            {"text": "الإنترنت اخترع بالصدفة أثناء بحث عسكري.", "image_keyword": "internet cables server"},
            {"text": "أول هاتف محمول كان يزن كيلوغراماً كاملاً.", "image_keyword": "old mobile phone brick"},
            {"text": "GPS صمم أصلاً للجيش الأمريكي فقط.", "image_keyword": "gps satellite space"},
            {"text": "الطابعة ثلاثية الأبعاد تبني بيوتاً كاملة الآن.", "image_keyword": "3d printer building house"},
            {"text": "التكنولوجيا تتطور أسرع مما نتخيل.", "image_keyword": "technology evolution future"},
            {"text": f"تابع {CHANNEL} لمزيد من الاختراعات!", "image_keyword": "innovation light bulb"},
        ],
    },
]

FALLBACK_HORROR = [
    {
        "title": "الباب الذي لا يُفتح",
        "segments": [
            {"text": "في بيت قديم وجدوا باباً مغلقاً بالأسمنت.", "image_keyword": "old door sealed dark"},
            {"text": "لا أحد يعرف ماذا يوجد خلفه.", "image_keyword": "mystery door darkness"},
            {"text": "الجيران يسمعون طرقاً من الداخل كل ليلة.", "image_keyword": "knocking door night"},
            {"text": "شخص حاول فتحه ولم يُرَ مرة أخرى.", "image_keyword": "missing person dark"},
            {"text": "الباب لا يزال مغلقاً حتى اليوم.", "image_keyword": "abandoned house creepy"},
            {"text": f"تابع {CHANNEL} لقصص أكثر رعباً!", "image_keyword": "horror dark shadow"},
        ],
    },
    {
        "title": "الغرفة 313",
        "segments": [
            {"text": "فندق يرفض تأجير الغرفة 313 لأي شخص.", "image_keyword": "hotel corridor dark"},
            {"text": "آخر نزيل فيها اختفى بدون أثر.", "image_keyword": "empty hotel room"},
            {"text": "الكاميرات أظهرت أنه لم يخرج من الباب أبداً.", "image_keyword": "security camera footage"},
            {"text": "عامل النظافة يسمع همساً كل صباح.", "image_keyword": "whispering dark hallway"},
            {"text": "قالوا الغرفة تأخذ ضيوفها ولا تعيدهم.", "image_keyword": "haunted room door"},
            {"text": f"تابع {CHANNEL} لرعب أكثر!", "image_keyword": "ghost shadow dark"},
        ],
    },
]

FALLBACK_RICH = [
    {
        "title": "عادة يفعلها كل ملياردير",
        "segments": [
            {"text": "90% من المليارديرات يستيقظون قبل الخامسة صباحاً.", "image_keyword": "luxury morning sunrise"},
            {"text": "يقرؤون كتاباً واحداً على الأقل كل أسبوع.", "image_keyword": "reading books library"},
            {"text": "لا يشاهدون التلفاز أبداً تقريباً.", "image_keyword": "tv off dark room"},
            {"text": "يمارسون الرياضة يومياً بدون استثناء.", "image_keyword": "exercise morning fitness"},
            {"text": "أغنى رجل في العالم ينام 6 ساعات فقط.", "image_keyword": "billionaire luxury office"},
            {"text": f"تابع {CHANNEL} لأسرار النجاح!", "image_keyword": "success money gold"},
        ],
    },
    {
        "title": "كيف يفكر الأثرياء",
        "segments": [
            {"text": "الفقير يعمل مقابل المال والغني يجعل المال يعمل.", "image_keyword": "money investment growth"},
            {"text": "الأثرياء يستثمرون 20% من دخلهم دائماً.", "image_keyword": "stock market charts"},
            {"text": "لا يشترون أشياء لا يحتاجونها أبداً.", "image_keyword": "minimalist luxury lifestyle"},
            {"text": "يحيطون أنفسهم بأشخاص أذكى منهم.", "image_keyword": "business meeting team"},
            {"text": "الفرق بينك وبينهم هو طريقة التفكير فقط.", "image_keyword": "mindset brain gold"},
            {"text": f"تابع {CHANNEL} لتغيير حياتك!", "image_keyword": "motivation success path"},
        ],
    },
]

FALLBACK_SPORTS = [
    {
        "title": "أرقام رونالدو المجنونة",
        "segments": [
            {"text": "كريستيانو سجل أكثر من 900 هدف في حياته.", "image_keyword": "soccer goal celebration"},
            {"text": "يركض 33 كيلومتر في الساعة أثناء المباراة.", "image_keyword": "fast running athlete"},
            {"text": "يمتلك عضلات أقوى من رياضيين بعمر العشرين.", "image_keyword": "athletic strong fitness"},
            {"text": "ينام 5 مرات يومياً بنظام خاص.", "image_keyword": "sleep recovery athlete"},
            {"text": "عمره فوق 39 ولا يزال يسجل الأهداف.", "image_keyword": "soccer legend stadium"},
            {"text": f"تابع {CHANNEL} لحقائق رياضية أكثر!", "image_keyword": "football stadium night"},
        ],
    },
    {
        "title": "أغرب الأرقام القياسية في الرياضة",
        "segments": [
            {"text": "أسرع هدف في التاريخ سُجل بعد ثانيتين فقط.", "image_keyword": "soccer fast goal kick"},
            {"text": "مباراة استمرت 3 أيام بدون فائز.", "image_keyword": "tennis long match court"},
            {"text": "لاعب ركض ماراثون كامل بدون حذاء.", "image_keyword": "barefoot marathon runner"},
            {"text": "أطول مباراة كرة قدم استمرت 108 ساعات.", "image_keyword": "football endurance game"},
            {"text": "الرياضة مليئة بأرقام لا تصدق.", "image_keyword": "world record sports"},
            {"text": f"تابع {CHANNEL} لأرقام أغرب!", "image_keyword": "trophy gold winner"},
        ],
    },
]

FALLBACK_RIDDLES = [
    {
        "title": "لغز الغرفة المغلقة",
        "segments": [
            {"text": "رجل وُجد ميتاً في غرفة مغلقة من الداخل.", "image_keyword": "locked room mystery"},
            {"text": "لا نوافذ ولا أبواب سرية.", "image_keyword": "closed door dark"},
            {"text": "على الأرض بركة ماء وقطع زجاج.", "image_keyword": "broken glass water floor"},
            {"text": "فكر... الجواب بعد 3 ثوانٍ.", "image_keyword": "thinking question mark"},
            {"text": "الجواب: سمكة في حوض زجاجي سقط وانكسر!", "image_keyword": "goldfish bowl broken"},
            {"text": f"تابع {CHANNEL} لألغاز أكثر!", "image_keyword": "puzzle brain riddle"},
        ],
    },
    {
        "title": "ما الشيء الذي يمشي بلا أرجل",
        "segments": [
            {"text": "ما الشيء الذي يمشي ويقف بلا أرجل؟", "image_keyword": "riddle question mystery"},
            {"text": "تراه كل يوم ولا تنتبه له.", "image_keyword": "everyday object close"},
            {"text": "يعمل بصمت ولا يتوقف أبداً.", "image_keyword": "silent moving object"},
            {"text": "فكر... الجواب قادم!", "image_keyword": "thinking brain light"},
            {"text": "الجواب: الساعة! عقاربها تمشي بلا أرجل.", "image_keyword": "clock hands ticking"},
            {"text": f"تابع {CHANNEL} لألغاز أذكى!", "image_keyword": "brain puzzle game"},
        ],
    },
]

FALLBACK_STORIES = [
    {
        "title": "الرسالة الأخيرة",
        "segments": [
            {"text": "أب فقير كتب رسالة لابنه قبل وفاته.", "image_keyword": "old letter handwritten"},
            {"text": "الابن لم يقرأها لسنوات كاملة.", "image_keyword": "sealed envelope old"},
            {"text": "بعد 10 سنوات فتح الرسالة أخيراً.", "image_keyword": "opening letter emotional"},
            {"text": "وجد بداخلها خريطة لكنز مدفون.", "image_keyword": "treasure map old paper"},
            {"text": "الكنز كان صندوق ذكريات العائلة فقط.", "image_keyword": "family photos box"},
            {"text": f"تابع {CHANNEL} لقصص مؤثرة أكثر!", "image_keyword": "emotional story heart"},
        ],
    },
    {
        "title": "المعلم الذي غيّر حياة طالبه",
        "segments": [
            {"text": "طالب فاشل لم يهتم به أحد في المدرسة.", "image_keyword": "sad student alone desk"},
            {"text": "معلم جديد جلس بجانبه وقال: أنا أؤمن بك.", "image_keyword": "teacher student kind"},
            {"text": "بدأ الطالب يدرس لأول مرة في حياته.", "image_keyword": "studying hard books"},
            {"text": "بعد 15 سنة أصبح أشهر طبيب في البلاد.", "image_keyword": "doctor success hospital"},
            {"text": "أول شخص شكره كان ذلك المعلم.", "image_keyword": "grateful handshake emotional"},
            {"text": f"تابع {CHANNEL} لقصص ملهمة!", "image_keyword": "inspiration hope light"},
        ],
    },
]

FALLBACK_COMPARISONS = [
    {
        "title": "اليابان ضد أمريكا",
        "segments": [
            {"text": "من الأقوى: اليابان أم أمريكا؟", "image_keyword": "japan vs usa flags"},
            {"text": "اليابان: سكانها 125 مليون ويعملون 12 ساعة يومياً.", "image_keyword": "japan tokyo city"},
            {"text": "أمريكا: أقوى جيش وأكبر اقتصاد في العالم.", "image_keyword": "usa new york skyline"},
            {"text": "اليابان: أطول أعمار ومتوسط العمر 85 سنة.", "image_keyword": "japan elderly healthy"},
            {"text": "أمريكا تفوز اقتصادياً واليابان تفوز بجودة الحياة.", "image_keyword": "balance scale comparison"},
            {"text": f"تابع {CHANNEL} لمقارنات أكثر!", "image_keyword": "versus comparison graphic"},
        ],
    },
    {
        "title": "الأسد ضد النمر",
        "segments": [
            {"text": "من يفوز: الأسد ملك الغابة أم النمر؟", "image_keyword": "lion vs tiger face"},
            {"text": "الأسد يزن 250 كيلو والنمر 300 كيلو.", "image_keyword": "lion majestic mane"},
            {"text": "النمر أسرع ويصل لـ 65 كيلومتر بالساعة.", "image_keyword": "tiger running fast"},
            {"text": "الأسد يقاتل في مجموعات والنمر يقاتل وحده.", "image_keyword": "lion pride group"},
            {"text": "علمياً: النمر يفوز في قتال فردي!", "image_keyword": "tiger powerful close up"},
            {"text": f"تابع {CHANNEL} لمواجهات أكثر!", "image_keyword": "wild animals battle"},
        ],
    },
]

FALLBACK_LIFEHACKS = [
    {
        "title": "حيلة الثلج السحرية",
        "segments": [
            {"text": "ضع ملابسك المجعدة في المجفف مع ثلج.", "image_keyword": "wrinkled clothes iron"},
            {"text": "الثلج يتحول لبخار ويفرد الملابس تلقائياً.", "image_keyword": "steam clothes dryer"},
            {"text": "في 10 دقائق ملابسك مكوية بدون مكواة.", "image_keyword": "smooth clean clothes"},
            {"text": "هذه الحيلة يستخدمها الفنادق الفاخرة.", "image_keyword": "luxury hotel service"},
            {"text": "وفّر وقتك وجهدك بهذه الحيلة البسيطة.", "image_keyword": "time saving smart idea"},
            {"text": f"تابع {CHANNEL} لحيل أذكى!", "image_keyword": "light bulb idea smart"},
        ],
    },
    {
        "title": "خدعة الـ 5 ثوانٍ",
        "segments": [
            {"text": "إذا أردت فعل شيء عد من 5 إلى 1 وابدأ.", "image_keyword": "countdown five seconds"},
            {"text": "دماغك يقاوم التغيير بعد 5 ثوانٍ.", "image_keyword": "brain decision making"},
            {"text": "هذه القاعدة استخدمها ملايين لتغيير حياتهم.", "image_keyword": "motivation start action"},
            {"text": "إيلون ماسك يستخدمها كل صباح للاستيقاظ.", "image_keyword": "morning alarm wake up"},
            {"text": "جربها الآن: 5، 4، 3، 2، 1... انطلق!", "image_keyword": "rocket launch action"},
            {"text": f"تابع {CHANNEL} لحيل تغيير الحياة!", "image_keyword": "success motivation path"},
        ],
    },
]

FALLBACK_AWKWARD = [
    {
        "title": "لما تلوح لشخص ما يعرفك",
        "segments": [
            {"text": "تشوف شخص من بعيد وتلوح له بحماس.", "image_keyword": "waving person street"},
            {"text": "يطلع ما يعرفك ويتجاهلك تماماً.", "image_keyword": "ignored embarrassed person"},
            {"text": "تحول التلويحة لتمرين رياضي بسرعة.", "image_keyword": "stretching exercise funny"},
            {"text": "أو تتظاهر أنك تلوح لشخص خلفه.", "image_keyword": "looking behind pretending"},
            {"text": "كلنا مرينا بهالموقف ولا أحد ينجو منه.", "image_keyword": "embarrassed face palm"},
            {"text": f"تابع {CHANNEL} لمواقف أكثر!", "image_keyword": "funny awkward moment"},
        ],
    },
    {
        "title": "لما تقول 'وإياك' في الوقت الغلط",
        "segments": [
            {"text": "النادل يقول: وجبة سعيدة! وأنت ترد: وإياك!", "image_keyword": "restaurant waiter order"},
            {"text": "ثانية صمت محرجة بينكم.", "image_keyword": "awkward silence moment"},
            {"text": "تحاول تصلح الموقف وتزيده سوءاً.", "image_keyword": "nervous talking mistake"},
            {"text": "تقرر أنك لن تأكل في هذا المطعم أبداً.", "image_keyword": "leaving restaurant embarrassed"},
            {"text": "ليش دايماً دماغنا يخوننا بالرد التلقائي؟", "image_keyword": "brain autopilot funny"},
            {"text": f"تابع {CHANNEL} لمواقف محرجة أكثر!", "image_keyword": "laughing comedy fun"},
        ],
    },
]

_FALLBACK_MAP = {
    "هل_تعلم":       FALLBACK_HAL_TAALM,
    "علم_نفس":       FALLBACK_ILM_NAFS,
    "صحة":           FALLBACK_SIHHA,
    "غرائب":         FALLBACK_GHARAIB,
    "تاريخ":         FALLBACK_TARIKH,
    "تكنولوجيا":     FALLBACK_TEKNOLOJIA,
    "قصص_مرعبة":     FALLBACK_HORROR,
    "أسرار_الأثرياء": FALLBACK_RICH,
    "رياضة":         FALLBACK_SPORTS,
    "ألغاز":         FALLBACK_RIDDLES,
    "قصص_قصيرة":     FALLBACK_STORIES,
    "مقارنات":       FALLBACK_COMPARISONS,
    "حيل_ذكية":      FALLBACK_LIFEHACKS,
    "مواقف_محرجة":   FALLBACK_AWKWARD,
}


def _build_content(category: str, result: dict) -> dict:
    """Construct the final content dict from a raw DeepSeek/fallback result."""
    trending = get_trending_hashtags(category)
    base_tags = "#fyp #viral #foryou #foryoupage #تيك_توك #عرب"

    segments = result.get("segments", [])
    # Build full TTS text by joining all segment texts
    tts_text = " ".join(seg.get("text", "") for seg in segments)

    title = result.get("title", "هل تعلم؟").strip()

    if category == "هل_تعلم":
        content = {
            "category": "هل_تعلم",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لمزيد من المعلومات",
            "hashtags": f"{base_tags} #هل_تعلم #معلومات #حقائق #غرائب {trending}",
            "tts_text": tts_text,
        }

    elif category == "علم_نفس":
        content = {
            "category": "علم_نفس",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لأسرار علم النفس",
            "hashtags": f"{base_tags} #علم_نفس #سيكولوجي #تلاعب #لغة_الجسد {trending}",
            "tts_text": tts_text,
        }

    elif category == "صحة":
        content = {
            "category": "صحة",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لنصائح صحية",
            "hashtags": f"{base_tags} #صحة #نصائح_صحية #تغذية #حياة_صحية {trending}",
            "tts_text": tts_text,
        }

    elif category == "غرائب":
        content = {
            "category": "غرائب",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لغرائب أكثر",
            "hashtags": f"{base_tags} #غرائب #عجائب #غريب #لا_تصدق {trending}",
            "tts_text": tts_text,
        }

    elif category == "تاريخ":
        content = {
            "category": "تاريخ",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لمزيد من التاريخ",
            "hashtags": f"{base_tags} #تاريخ #حضارات #حقائق_تاريخية #عظماء {trending}",
            "tts_text": tts_text,
        }

    elif category == "تكنولوجيا":
        content = {
            "category": "تكنولوجيا",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لأخبار التكنولوجيا",
            "hashtags": f"{base_tags} #تكنولوجيا #ذكاء_اصطناعي #تقنية #مستقبل {trending}",
            "tts_text": tts_text,
        }

    elif category == "قصص_مرعبة":
        content = {
            "category": "قصص_مرعبة",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لرعب أكثر",
            "hashtags": f"{base_tags} #رعب #قصص_مرعبة #خوف #غموض {trending}",
            "tts_text": tts_text,
        }

    elif category == "أسرار_الأثرياء":
        content = {
            "category": "أسرار_الأثرياء",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لأسرار النجاح",
            "hashtags": f"{base_tags} #أثرياء #نجاح #مال #تحفيز {trending}",
            "tts_text": tts_text,
        }

    elif category == "رياضة":
        content = {
            "category": "رياضة",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لأخبار الرياضة",
            "hashtags": f"{base_tags} #رياضة #كرة_قدم #أهداف #ميسي {trending}",
            "tts_text": tts_text,
        }

    elif category == "ألغاز":
        content = {
            "category": "ألغاز",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لألغاز أكثر",
            "hashtags": f"{base_tags} #ألغاز #ذكاء #تحدي #اختبر_ذكاءك {trending}",
            "tts_text": tts_text,
        }

    elif category == "قصص_قصيرة":
        content = {
            "category": "قصص_قصيرة",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لقصص مؤثرة",
            "hashtags": f"{base_tags} #قصص #قصة_قصيرة #حكايات #عبرة {trending}",
            "tts_text": tts_text,
        }

    elif category == "مقارنات":
        content = {
            "category": "مقارنات",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لمقارنات أكثر",
            "hashtags": f"{base_tags} #مقارنة #مقارنات #ضد #من_الأقوى {trending}",
            "tts_text": tts_text,
        }

    elif category == "حيل_ذكية":
        content = {
            "category": "حيل_ذكية",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لحيل أذكى",
            "hashtags": f"{base_tags} #حيل #أفكار #حيل_ذكية #لايف_هاك {trending}",
            "tts_text": tts_text,
        }

    elif category == "مواقف_محرجة":
        content = {
            "category": "مواقف_محرجة",
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL} لمواقف أكثر",
            "hashtags": f"{base_tags} #مواقف #محرج #مضحك #كوميدي {trending}",
            "tts_text": tts_text,
        }

    else:
        content = {
            "category": category,
            "language": "ar",
            "title": title,
            "segments": segments,
            "subtitle": f"تابع {CHANNEL}!",
            "hashtags": f"{base_tags} {trending}",
            "tts_text": tts_text,
        }

    return content


def generate_content(language=None, category=None):
    """Generate a multi-segment script using DeepSeek AI."""
    if category is None:
        category = get_day_category()

    # Ensure valid category
    if category not in CATEGORIES:
        category = random.choice(CATEGORIES)

    recent_texts = get_recent_texts(category=category, limit=20)

    result = None
    for attempt in range(5):
        result = _ask_deepseek(category, avoid_texts=recent_texts)
        # Use tts_text (all segments joined) as the dedup key
        if result and result.get("segments"):
            check_text = " ".join(seg.get("text", "") for seg in result["segments"])
        else:
            check_text = ""
        if result and check_text and not is_text_used(check_text):
            break
        if result and check_text:
            if check_text not in recent_texts:
                recent_texts.append(check_text)
            logger.info("Script already used, regenerating (attempt %d)...", attempt + 1)
        result = None

    if result is None:
        print("[Content] Using fallback script (API unavailable)")
        fallbacks = _FALLBACK_MAP.get(category, FALLBACK_HAL_TAALM)
        shuffled = list(fallbacks)
        random.shuffle(shuffled)
        result = shuffled[0]
        for fb in shuffled:
            check_text = " ".join(seg.get("text", "") for seg in fb.get("segments", []))
            if not is_text_used(check_text):
                result = fb
                break

    content = _build_content(category, result)
    save_used_text(content)
    return content


def generate_daily_content(count=3):
    """Generate multiple unique script-based pieces of content for the day."""
    used_texts = set()
    contents = []

    while len(contents) < count:
        content = generate_content()
        if content["tts_text"] not in used_texts:
            used_texts.add(content["tts_text"])
            contents.append(content)

    return contents


if __name__ == "__main__":
    for i, content in enumerate(generate_daily_content(), 1):
        print(f"\n{'='*60}")
        print(f"--- Video {i} ---")
        print(f"Category:  {content['category']}")
        print(f"Language:  {content['language']}")
        print(f"Title:     {content['title']}")
        print(f"Segments:  ({len(content['segments'])} slides)")
        for j, seg in enumerate(content["segments"], 1):
            print(f"  Slide {j}: {seg['text']}")
            print(f"           Image: {seg['image_keyword']}")
        print(f"Subtitle:  {content['subtitle']}")
        print(f"Hashtags:  {content['hashtags']}")
        print(f"TTS Text:  {content['tts_text'][:100]}...")
