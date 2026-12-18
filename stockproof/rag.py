"""Pure-engine Hybrid Multilingual RAG (Retrieval-Augmented Generation) over StockProof invoice and photo history.

Indexes all historical invoices, camera photos, opening counts, sales registers, supplier returns,
and GSTR-2B documents across Sealed Cases, Shop Ledgers, and Camera Scan Extractions.
Combines Okapi BM25 lexical scoring, character-trigram TF-IDF cosine similarity, cross-script
Indian retail query expansion, and exact entity boosting (invoice IDs, SKUs, dates, vendors)
with DPDP PII scrubbing before external LLM synthesis and a deterministic 13-language offline synthesizer.

Architecture rule 8.1: pure engine module - never imports store, sqlite3, or http.
"""

from collections import Counter
import json
import math
import re
import time
import unicodedata

from .documents import DocumentError
from .llm_assistant import (
    LANGUAGE_MAP,
    _build_text_llm_plan,
    _call_text_model,
    _clean_plain,
    normalize_language_code,
)
from .llm_vision import (
    _configured_providers,
    _is_fatal_auth_error,
    _scrub_secret,
)
from .redact import redact_pii

MAX_RAG_QUERY_CHARS = 1000
MAX_CHUNKS_INDEXED = 2500
PHOTO_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg"})

TOKEN_RE = re.compile(r"[0-9A-Za-z\u0900-\u0D7F\u0600-\u06FF]+(?:-[0-9A-Za-z]+)*")

STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "what", "which", "where", "when",
    "show", "find", "give", "list", "tell", "all", "any", "are", "was", "were", "have", "has",
    "into", "about", "please", "fetch", "get", "my", "our", "me", "in", "on", "of", "to", "is",
})

# Cross-script query expansion across Indian languages -> English/transliterated tokens
MULTILINGUAL_SYNONYMS = {
    "photo": ("photo", "photos", "image", "camera", "scan", "png", "jpg", "jpeg"),
    "photos": ("photo", "image", "camera", "scan", "png", "jpg", "jpeg"),
    "picture": ("photo", "image", "camera", "scan", "png", "jpg", "jpeg"),
    "फोटो": ("photo", "image", "scan", "png", "jpg"),
    "तस्वीर": ("photo", "image", "scan", "png", "jpg"),
    "स्कैन": ("scan", "photo", "image", "camera"),
    "ছবি": ("photo", "image", "scan", "png", "jpg"),
    "স্ক্যান": ("scan", "photo", "image"),
    "புகைப்படம்": ("photo", "image", "scan", "png", "jpg"),
    "ஸ்கேன்": ("scan", "photo", "image"),
    "ఫోటో": ("photo", "image", "scan", "png", "jpg"),
    "స్కాన్": ("scan", "photo", "image"),
    "ಫೋಟೋ": ("photo", "image", "scan", "png", "jpg"),
    "ഫോട്ടോ": ("photo", "image", "scan", "png", "jpg"),
    "ਫੋਟੋ": ("photo", "image", "scan", "png", "jpg"),
    "ଫଟୋ": ("photo", "image", "scan", "png", "jpg"),
    "ফটো": ("photo", "image", "scan", "png", "jpg"),
    "تصویر": ("photo", "image", "scan", "png", "jpg"),
    "فوٹو": ("photo", "image", "scan", "png", "jpg"),
    "बिल": ("invoice", "purchase", "bill"),
    "इनवॉइस": ("invoice", "purchase", "bill"),
    "खरीद": ("invoice", "purchase"),
    "চালান": ("invoice", "purchase", "bill"),
    "বিল": ("invoice", "purchase", "bill"),
    "பில்": ("invoice", "purchase", "bill"),
    "இன்வாய்ஸ்": ("invoice", "purchase"),
    "బిల్లు": ("invoice", "purchase", "bill"),
    "بل": ("invoice", "purchase", "bill"),
    "रिटर्न": ("return", "returned", "ret"),
    "वापसी": ("return", "returned", "ret"),
    "ফেরত": ("return", "returned"),
    "திருப்பம்": ("return", "returned"),
    "రిటర్న్": ("return", "returned"),
    "واپسی": ("return", "returned"),
    "बिक्री": ("sale", "sales", "sold", "pos"),
    "सेल": ("sale", "sales", "pos"),
    "বিক্রি": ("sale", "sales"),
    "விற்பனை": ("sale", "sales"),
    "अम्मल": ("opening", "count"),
    "ओपनिंग": ("opening", "count"),
    "चाय": ("tea", "cardamom", "elaichi", "tea-250"),
    "इलायची": ("cardamom", "elaichi", "tea", "tea-250"),
    "elaichi": ("cardamom", "tea", "tea-250"),
    "চা": ("tea", "cardamom", "elaichi"),
    "தேயிலை": ("tea", "cardamom", "elaichi"),
    "ஏலக்காய்": ("cardamom", "elaichi", "tea"),
    "టీ": ("tea", "cardamom", "elaichi"),
    "چائے": ("tea", "cardamom", "elaichi"),
    "साबुन": ("soap", "lemon", "neem", "soap-100"),
    "नींबू": ("lemon", "nimbu", "soap", "soap-100"),
    "nimbu": ("lemon", "soap", "soap-100"),
    "সাবান": ("soap", "lemon", "neem"),
    "சோப்பு": ("soap", "lemon", "neem"),
    "సబ్బు": ("soap", "lemon", "neem"),
    "صابن": ("soap", "lemon", "neem"),
    "झाड़ू": ("broom", "coconut", "broom-01", "jh-bdl"),
    "झारू": ("broom", "coconut", "broom-01", "jh-bdl"),
    "jhadu": ("broom", "coconut", "broom-01", "jh-bdl"),
    "ঝাড়ু": ("broom", "coconut", "broom-01"),
    "துடைப்பம்": ("broom", "coconut", "broom-01"),
    "చీపురు": ("broom", "coconut", "broom-01"),
    "جھاڑو": ("broom", "coconut", "broom-01"),
    "तेल": ("oil", "mustard", "sunflower"),
    "चावल": ("rice", "basmati"),
    "आटा": ("atta", "flour", "wheat"),
    "मसाला": ("masala", "spice", "turmeric", "haldi"),
    "बिस्कुट": ("biscuit", "cookie"),
}

RAG_TEMPLATES = {
    "en-IN": {
        "empty_vault": "No invoices, documents, or photos are stored in the local vault yet. Scan an invoice with the camera, save a sealed case, or upload shop ledger files first.",
        "no_match": "No stored invoices or photos matched '{query}' across {docs} archived document(s) ({photos} photo(s)). Try an invoice ID, supplier name, product, SKU, or date.",
        "head": "Found {citations} matching document(s) ({photo_hits} photo(s)) across {docs} total historical record(s):",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): date {date}, supplier {issuer}{total_part} | Source: {origins} | Match: {snippet}",
        "non_advice": "Note: Every citation links directly to its SHA-256 verified original file or photo on this device. Quantities and invoice costs are evidence for review, not a coverage decision.",
    },
    "hi-IN": {
        "empty_vault": "लोकल वॉल्ट में अभी कोई बिल, दस्तावेज या फोटो सेव नहीं है। पहले कैमरा से बिल स्कैन करें या केस सेव करें।",
        "no_match": "कुल {docs} संग्रहीत दस्तावेजों ({photos} फोटो) में '{query}' से मेल खाता कोई बिल या फोटो नहीं मिला। बिल नंबर, सप्लायर, प्रोडक्ट या तारीख से खोजें।",
        "head": "कुल {docs} ऐतिहासिक रिकॉर्ड में से {citations} मेल खाते दस्तावेज ({photo_hits} फोटो) मिले:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): तारीख {date}, सप्लायर {issuer}{total_part} | स्रोत: {origins} | अंश: {snippet}",
        "non_advice": "नोट: प्रत्येक उद्धरण सीधे आपके डिवाइस पर SHA-256 सत्यापित मूल फाइल या फोटो से जुड़ा है। बीमा कवर का निर्णय बीमा कंपनी करती है।",
    },
    "bn-IN": {
        "empty_vault": "লোকাল ভল্টে এখনও কোনো চালান বা ছবি সংরক্ষিত নেই। প্রথমে ক্যামেরা দিয়ে স্ক্যান করুন বা কেস সেভ করুন।",
        "no_match": "{docs} টি সংরক্ষিত নথির ({photos} টি ছবি) মধ্যে '{query}' এর সাথে কোনো মিল পাওয়া যায়নি।",
        "head": "মোট {docs} টি ঐতিহাসিক রেকর্ডের মধ্যে {citations} টি নথি ({photo_hits} টি ছবি) পাওয়া গেছে:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): তারিখ {date}, সরবরাহকারী {issuer}{total_part} | উৎস: {origins} | অংশ: {snippet}",
        "non_advice": "দ্রষ্টব্য: প্রতিটি সূত্র সরাসরি SHA-256 যাচাইকৃত মূল ফাইল বা ছবির সাথে যুক্ত।",
    },
    "te-IN": {
        "empty_vault": "లోకల్ వాల్ట్ లో ఇంకా ఎలాంటి బిల్లులు లేదా ఫోటోలు నిల్వ లేవు. కెమెరాతో స్కాన్ చేయండి లేదా కేసు సేవ్ చేయండి.",
        "no_match": "{docs} నిల్వ పత్రాలలో ({photos} ఫోటోలు) '{query}' కి సరిపోయే రికార్డు కనుగొనబడలేదు.",
        "head": "మొత్తం {docs} చారిత్రక రికార్డులలో {citations} సరిపోలిన పత్రాలు ({photo_hits} ఫోటోలు) దొరికాయి:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): తేదీ {date}, సరఫరాదారు {issuer}{total_part} | మూలం: {origins} | వివరాలు: {snippet}",
        "non_advice": "గమనిక: ప్రతి ఆధారం మీ పరికరంలోని SHA-256 ధృవీకరించిన అసలు ఫైల్ లేదా ఫోటోకు లింక్ చేయబడింది.",
    },
    "mr-IN": {
        "empty_vault": "लोकल व्हॉल्टमध्ये अद्याप कोणतीही बिले किंवा फोटो जतन केलेले नाहीत. प्रथम कॅमेरा स्कॅन किंवा केस सेव्ह करा.",
        "no_match": "{docs} संग्रहित कागदपत्रांमध्ये ({photos} फोटो) '{query}' शी जुळणारे कोणतेही बिल किंवा फोटो आढळले नाही.",
        "head": "एकूण {docs} ऐतिहासिक नोंदींमधून {citations} जुळणारी कागदपत्रे ({photo_hits} फोटो) सापडली:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): तारीख {date}, पुरवठादार {issuer}{total_part} | स्रोत: {origins} | तपशील: {snippet}",
        "non_advice": "टीप: प्रत्येक संदर्भ थेट SHA-256 सत्यापित मूळ फाइल किंवा फोटोशी जोडलेला आहे.",
    },
    "ta-IN": {
        "empty_vault": "உள்ளூர் வால்ட்டில் இன்னும் பில்கள் அல்லது புகைப்படங்கள் எதுவும் சேமிக்கப்படவில்லை.",
        "no_match": "{docs} ஆவணங்களில் ({photos} புகைப்படங்கள்) '{query}' உடன் பொருந்தும் பில் அல்லது புகைப்படம் எதுவும் கிடைக்கவில்லை.",
        "head": "மொத்தம் {docs} வரலாற்றுப் பதிவுகளில் {citations} பொருந்தும் ஆவணங்கள் ({photo_hits} புகைப்படங்கள்) கண்டறியப்பட்டன:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): தேதி {date}, சப்ளையர் {issuer}{total_part} | மூலம்: {origins} | விவரம்: {snippet}",
        "non_advice": "குறிப்பு: ஒவ்வொரு சான்றும் உங்கள் சாதனத்தில் உள்ள SHA-256 சரிபார்க்கப்பட்ட அசல் கோப்பு அல்லது புகைப்படத்துடன் இணைக்கப்பட்டுள்ளது.",
    },
    "gu-IN": {
        "empty_vault": "લોકલ વોલ્ટમાં હજુ સુધી કોઈ બિલ કે ફોટા સેવ થયા નથી.",
        "no_match": "{docs} દસ્તાવેજો ({photos} ફોટા) માં '{query}' સાથે મેળ ખાતું કોઈ બિલ કે ફોટો મળ્યો નથી.",
        "head": "કુલ {docs} ઐતિહાસિક રેકોર્ડમાંથી {citations} મેળ ખાતા દસ્તાવેજો ({photo_hits} ફોટા) મળ્યા:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): તારીખ {date}, સપ્લાયર {issuer}{total_part} | સ્ત્રોત: {origins} | વિગત: {snippet}",
        "non_advice": "નોંધ: દરેક સંદર્ભ સીધો SHA-256 ચકાસાયેલ મૂળ ફાઇલ અથવા ફોટા સાથે જોડાયેલ છે.",
    },
    "kn-IN": {
        "empty_vault": "ಸ್ಥಳೀಯ ವಾಲ್ಟ್ ನಲ್ಲಿ ಇನ್ನೂ ಯಾವುದೇ ಬಿಲ್ ಅಥವಾ ಫೋಟೋಗಳು ಉಳಿಸಲ್ಪಟ್ಟಿಲ್ಲ.",
        "no_match": "{docs} ದಾಖಲೆಗಳಲ್ಲಿ ({photos} ಫೋಟೋಗಳು) '{query}' ಗೆ ಹೊಂದಿಕೆಯಾಗುವ ಯಾವುದೇ ಬಿಲ್ ಅಥವಾ ಫೋಟೋ ಕಂಡುಬಂದಿಲ್ಲ.",
        "head": "ಒಟ್ಟು {docs} ಐತಿಹಾಸಿಕ ದಾಖಲೆಗಳಲ್ಲಿ {citations} ಹೊಂದಾಣಿಕೆಯ ದಾಖಲೆಗಳು ({photo_hits} ಫೋಟೋಗಳು) ಸಿಕ್ಕಿವೆ:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): ದಿನಾಂಕ {date}, ಪೂರೈಕೆದಾರ {issuer}{total_part} | ಮೂಲ: {origins} | ವಿವರ: {snippet}",
        "non_advice": "ಗಮನಿಸಿ: ಪ್ರತಿಯೊಂದು ಉಲ್ಲೇಖವೂ SHA-256 ಪರಿಶೀಲಿಸಿದ ಮೂಲ ಫೈಲ್ ಅಥವಾ ಫೋಟೋಗೆ ನೇರವಾಗಿ ಲಿಂಕ್ ಆಗಿದೆ.",
    },
    "ml-IN": {
        "empty_vault": "ലോക്കൽ വോൾട്ടിൽ ഇതുവരെ ബില്ലുകളോ ഫോട്ടോകളോ സേവ് ചെയ്തിട്ടില്ല.",
        "no_match": "{docs} രേഖകളിൽ ({photos} ഫോട്ടോകൾ) '{query}' എന്നതുമായി പൊരുത്തപ്പെടുന്ന ബില്ലുകളോ ഫോട്ടോകളോ കണ്ടെത്തിയില്ല.",
        "head": "ആകെ {docs} ചരിത്ര രേഖകളിൽ നിന്ന് {citations} രേഖകൾ ({photo_hits} ഫോട്ടോകൾ) കണ്ടെത്തി:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): തീയതി {date}, വിതരണക്കാരൻ {issuer}{total_part} | ഉറവിടം: {origins} | വിവരണം: {snippet}",
        "non_advice": "ശ്രദ്ധിക്കുക: ഓരോ സൂചനയും SHA-256 പരിശോധിച്ച യഥാർത്ഥ ഫയലുമായോ ഫോട്ടോയുമായോ നേരിട്ട് ബന്ധിപ്പിച്ചിരിക്കുന്നു.",
    },
    "pa-IN": {
        "empty_vault": "ਲੋਕਲ ਵਾਲਟ ਵਿੱਚ ਅਜੇ ਕੋਈ ਬਿੱਲ ਜਾਂ ਫੋਟੋ ਸੇਵ ਨਹੀਂ ਹੈ।",
        "no_match": "{docs} ਦਸਤਾਵੇਜ਼ਾਂ ({photos} ਫੋਟੋਆਂ) ਵਿੱਚ '{query}' ਨਾਲ ਮਿਲਦਾ ਕੋਈ ਬਿੱਲ ਜਾਂ ਫੋਟੋ ਨਹੀਂ ਮਿਲਿਆ।",
        "head": "ਕੁੱਲ {docs} ਇਤਿਹਾਸਕ ਰਿਕਾਰਡਾਂ ਵਿੱਚੋਂ {citations} ਮਿਲਦੇ ਦਸਤਾਵੇਜ਼ ({photo_hits} ਫੋਟੋਆਂ) ਮਿਲੇ:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): ਤਾਰੀਖ {date}, ਸਪਲਾਇਰ {issuer}{total_part} | ਸਰੋਤ: {origins} | ਵੇਰਵਾ: {snippet}",
        "non_advice": "ਨੋਟ: ਹਰ ਹਵਾਲਾ ਸਿੱਧਾ ਤੁਹਾਡੇ ਡਿਵਾਈਸ ਤੇ SHA-256 ਪ੍ਰਮਾਣਿਤ ਅਸਲ ਫਾਈਲ ਜਾਂ ਫੋਟੋ ਨਾਲ ਜੁੜਿਆ ਹੈ।",
    },
    "or-IN": {
        "empty_vault": "ଲୋକାଲ୍ ଭଲ୍ଟରେ ଏପର୍ଯ୍ୟନ୍ତ କୌଣସି ବିଲ୍ କିମ୍ବା ଫଟୋ ସେଭ୍ ହୋଇନାହିଁ।",
        "no_match": "{docs} ଦସ୍ତାବିଜ ({photos} ଫଟୋ) ମଧ୍ୟରେ '{query}' ସହ ମେଳ ଖାଉଥିବା କୌଣସି ରେକର୍ଡ ମିଳିଲା ନାହିଁ।",
        "head": "ମୋଟ {docs} ଐତିହାସିକ ରେକର୍ଡରୁ {citations} ଟି ମେଳ ଖାଉଥିବା ଦସ୍ତାବିଜ ({photo_hits} ଫଟୋ) ମିଳିଲା:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): ତାରିଖ {date}, ଯୋଗାଣକାରୀ {issuer}{total_part} | ଉତ୍ସ: {origins} | ବିବରଣୀ: {snippet}",
        "non_advice": "ସୂଚନା: ପ୍ରତ୍ୟେକ ପ୍ରମାଣ ସିଧାସଳଖ SHA-256 ଯାଞ୍ଚ ହୋଇଥିବା ମୂଳ ଫାଇଲ୍ କିମ୍ବା ଫଟୋ ସହ ସଂଯୁକ୍ତ।",
    },
    "as-IN": {
        "empty_vault": "লোকেল ভল্টত এতিয়ালৈকে কোনো বিল বা ফটো সংৰক্ষিত নাই।",
        "no_match": "{docs} খন নথিপত্ৰৰ ({photos} খন ফটো) ভিতৰত '{query}' ৰ সৈতে মিল থকা কোনো বিল বা ফটো পোৱা নগ'ল।",
        "head": "মুঠ {docs} টা ঐতিহাসিক ৰেকৰ্ডৰ ভিতৰত {citations} খন মিল থকা নথিপত্ৰ ({photo_hits} খন ফটো) পোৱা গৈছে:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): তাৰিখ {date}, যোগানকাৰী {issuer}{total_part} | উৎস: {origins} | বিৱৰণ: {snippet}",
        "non_advice": "টোকা: প্ৰতিটো উদ্ধৃতি পোনে পোনে SHA-256 সত্যাপিত মূল ফাইল বা ফটোৰ সৈতে সংযুক্ত।",
    },
    "ur-IN": {
        "empty_vault": "لوکل والٹ میں ابھی تک کوئی بل یا فوٹو محفوظ نہیں ہے۔ پہلے کیمرے سے اسکین کریں یا کیس محفوظ کریں۔",
        "no_match": "{docs} محفوظ دستاویزات ({photos} فوٹو) میں '{query}' سے مطابقت رکھنے والا کوئی بل یا فوٹو نہیں ملا۔",
        "head": "کل {docs} تاریخی ریکارڈز میں سے {citations} مماثل دستاویزات ({photo_hits} فوٹو) ملیں:",
        "cite_line": "- [{kind_tag}] {title} ({file_name}{photo_tag}): تاریخ {date}، سپلائر {issuer}{total_part} | ماخذ: {origins} | تفصیل: {snippet}",
        "non_advice": "نوٹ: ہر حوالہ براہ راست آپ کے آلے پر SHA-256 تصدیق شدہ اصل فائل یا تصویر سے منسلک ہے۔",
    },
}


def _normalize_digits(text):
    out = []
    for ch in unicodedata.normalize("NFKC", str(text or "")):
        if ch.isdigit():
            try:
                out.append(str(unicodedata.digit(ch)))
                continue
            except (TypeError, ValueError):
                pass
        out.append(ch)
    return "".join(out)


def _tokenize(text, *, expand_synonyms=False):
    norm = _normalize_digits(text).lower()
    raw_tokens = [tok for tok in TOKEN_RE.findall(norm) if len(tok) >= 2 and tok not in STOPWORDS]
    expanded = list(raw_tokens)
    for tok in raw_tokens:
        if "-" in tok:
            for sub in tok.split("-"):
                if len(sub) >= 2 and sub not in STOPWORDS:
                    expanded.append(sub)
        if expand_synonyms and tok in MULTILINGUAL_SYNONYMS:
            expanded.extend(MULTILINGUAL_SYNONYMS[tok])
    return expanded


def _char_trigrams(text):
    norm = re.sub(r"\s+", " ", _normalize_digits(text).lower()).strip()
    if len(norm) < 3:
        return Counter([norm]) if norm else Counter()
    padded = f" {norm[:600]} "
    return Counter(padded[i : i + 3] for i in range(len(padded) - 2))


def _cosine_counters(a, b):
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = sum(val * b.get(k, 0) for k, val in a.items())
    if dot <= 0:
        return 0.0
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a <= 0 or norm_b <= 0:
        return 0.0
    return dot / (norm_a * norm_b)


def build_rag_chunks(history_records):
    """Build fine-grained, citation-linked RAG chunks across all unified invoice and photo records."""
    if not isinstance(history_records, list):
        return []
    chunks = []
    for rec in history_records:
        if not isinstance(rec, dict) or not rec.get("file_hash"):
            continue
        if len(chunks) >= MAX_CHUNKS_INDEXED:
            break
        fhash = str(rec["file_hash"])
        fname = str(rec.get("file_name") or "document")
        kind = str(rec.get("document_kind") or "document")
        is_photo = bool(rec.get("is_photo"))
        media_type = str(rec.get("media_type") or "application/octet-stream")
        doc_id = str(rec.get("document_id") or "")
        doc_date = str(rec.get("document_date") or "")
        issuer = str(rec.get("issuer") or "")
        gstin = str(rec.get("issuer_gstin") or "")
        inv_total = rec.get("invoice_total")
        origins = [str(o) for o in (rec.get("origins") or []) if o]
        items = [it for it in (rec.get("items") or []) if isinstance(it, dict)]

        photo_words = "camera photo image scan picture" if is_photo else "digital document file"
        item_names = ", ".join(
            f"{it.get('item') or it.get('name') or ''} ({it.get('sku') or ''}) qty {it.get('quantity') or ''} {it.get('unit') or ''}".strip()
            for it in items[:15]
        )
        total_str = f"INR {inv_total}" if inv_total is not None else ""
        header_text = " | ".join(
            part
            for part in (
                f"{kind} {photo_words}",
                f"File: {fname}",
                f"ID: {doc_id}" if doc_id else "",
                f"Date: {doc_date}" if doc_date else "",
                f"Supplier/Issuer: {issuer}" if issuer else "",
                f"GSTIN: {gstin}" if gstin else "",
                f"Total: {total_str}" if total_str else "",
                f"Origins: {', '.join(origins)}" if origins else "",
                f"Items: {item_names}" if item_names else "",
            )
            if part
        )
        base_meta = {
            "file_hash": fhash,
            "file_name": fname,
            "media_type": media_type,
            "is_photo": is_photo,
            "document_kind": kind,
            "document_id": doc_id,
            "document_date": doc_date,
            "issuer": issuer,
            "issuer_gstin": gstin,
            "invoice_total": inv_total,
            "origins": origins,
            "size_bytes": rec.get("size_bytes", 0),
            "last_seen_at": rec.get("last_seen_at", ""),
        }
        chunks.append({
            **base_meta,
            "chunk_id": f"{fhash[:12]}:header",
            "chunk_type": "header",
            "line_ref": "Document summary",
            "text": header_text[:900],
        })

        for idx, it in enumerate(items[:40], start=1):
            if len(chunks) >= MAX_CHUNKS_INDEXED:
                break
            it_name = str(it.get("item") or it.get("name") or "")
            it_sku = str(it.get("sku") or "")
            it_qty = str(it.get("quantity") or "")
            it_unit = str(it.get("unit") or "")
            it_factor = str(it.get("factor") or it.get("units_per_pack") or "")
            it_cost = str(it.get("unit_cost") or "")
            it_exc = str(it.get("excerpt") or it.get("source_excerpt") or "")
            line_no = it.get("line") or idx
            factor_part = f" x {it_factor}" if it_factor and it_factor != "1" else ""
            cost_part = f" @ INR {it_cost}" if it_cost else ""
            line_text = (
                f"{doc_id or fname} ({doc_date or kind}, {issuer or 'source'}): "
                f"{it_name} [{it_sku}] - {it_qty} {it_unit}{factor_part}{cost_part}"
                + (f" | Excerpt: {it_exc}" if it_exc else "")
            )
            chunks.append({
                **base_meta,
                "chunk_id": f"{fhash[:12]}:item:{idx}",
                "chunk_type": "line_item",
                "line_ref": f"Line {line_no}",
                "text": line_text[:700],
            })

        excerpts = []
        if isinstance(rec.get("ocr_text"), str) and rec["ocr_text"].strip():
            lines = [ln.strip() for ln in rec["ocr_text"].splitlines() if ln.strip()]
            for start in range(0, min(len(lines), 48), 6):
                block = " / ".join(lines[start : start + 6])
                if block:
                    excerpts.append((f"OCR lines {start + 1}-{min(start + 6, len(lines))}", block))
        for idx, exc_line in enumerate((rec.get("excerpts") or [])[:12], start=1):
            if isinstance(exc_line, str) and exc_line.strip():
                excerpts.append((f"Excerpt {idx}", exc_line.strip()))

        for idx, (ref_label, block_text) in enumerate(excerpts[:10], start=1):
            if len(chunks) >= MAX_CHUNKS_INDEXED:
                break
            chunks.append({
                **base_meta,
                "chunk_id": f"{fhash[:12]}:ocr:{idx}",
                "chunk_type": "ocr_excerpt",
                "line_ref": ref_label,
                "text": f"{doc_id or fname} ({issuer or kind}, {doc_date}): {block_text}"[:700],
            })
    return chunks


def retrieve_rag(query, chunks, *, top_k=8, kind_filter="", photos_only=False):
    """Run Hybrid BM25 + Character-Trigram Cosine + Exact Entity RAG retrieval over indexed chunks."""
    if not isinstance(chunks, list) or not chunks:
        return []
    kind_clean = str(kind_filter or "").strip().lower()
    filtered = [
        ch
        for ch in chunks
        if (not photos_only or ch.get("is_photo"))
        and (not kind_clean or str(ch.get("document_kind") or "").lower() == kind_clean)
    ]
    if not filtered:
        return []

    clean_q = _clean_plain(query, MAX_RAG_QUERY_CHARS)
    if not clean_q:
        # Empty query with filters returns most recent header chunks
        headers = [ch for ch in filtered if ch.get("chunk_type") == "header"] or filtered
        return [{**ch, "score": 1.0, "matched_terms": []} for ch in headers[: max(1, min(int(top_k), 25))]]

    q_norm = _normalize_digits(clean_q).lower()
    q_tokens = _tokenize(clean_q, expand_synonyms=True)
    q_raw_tokens = set(_tokenize(clean_q, expand_synonyms=False))
    q_trigrams = _char_trigrams(" ".join(q_tokens) if q_tokens else clean_q)
    wants_photo = any(t in {"photo", "photos", "image", "camera", "png", "jpg", "jpeg"} for t in q_tokens)

    # Precompute BM25 corpus statistics
    doc_tokens = [_tokenize(ch.get("text", ""), expand_synonyms=False) for ch in filtered]
    n_docs = len(filtered)
    avgdl = max(1.0, sum(len(toks) for toks in doc_tokens) / n_docs)
    df = Counter()
    for toks in doc_tokens:
        for uniq in set(toks):
            df[uniq] += 1

    k1 = 1.5
    b = 0.75
    scored = []
    for idx, ch in enumerate(filtered):
        toks = doc_tokens[idx]
        tf = Counter(toks)
        dl = len(toks)
        bm25 = 0.0
        matched = []
        for qt in dict.fromkeys(q_tokens):
            freq = tf.get(qt, 0)
            if freq > 0:
                matched.append(qt)
                idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
                bm25 += idf * ((freq * (k1 + 1.0)) / max(denom, 1e-6))

        tri_sim = _cosine_counters(q_trigrams, _char_trigrams(ch.get("text", "")))

        # Exact entity & field boosts
        entity_boost = 0.0
        doc_id_low = str(ch.get("document_id") or "").lower()
        issuer_low = str(ch.get("issuer") or "").lower()
        fname_low = str(ch.get("file_name") or "").lower()
        date_low = str(ch.get("document_date") or "").lower()
        text_low = _normalize_digits(ch.get("text") or "").lower()

        if doc_id_low and len(doc_id_low) >= 3 and doc_id_low in q_norm:
            entity_boost += 4.5
            matched.append(doc_id_low)
        if date_low and date_low in q_norm:
            entity_boost += 3.0
            matched.append(date_low)
        if issuer_low:
            for part in issuer_low.split():
                if len(part) >= 4 and part in q_norm:
                    entity_boost += 2.2
                    matched.append(part)
        if fname_low and len(fname_low) >= 4 and fname_low in q_norm:
            entity_boost += 2.5
        if wants_photo and ch.get("is_photo"):
            entity_boost += 1.4

        # Guard against ungrounded noise matches when neither tokens nor strong fuzzy trigrams match
        has_raw_overlap = bool(q_raw_tokens & set(toks))
        has_syn_overlap = len(matched) > 0
        if not has_raw_overlap and not has_syn_overlap and entity_boost == 0.0 and tri_sim < 0.20:
            continue
        if not has_raw_overlap and not has_syn_overlap and entity_boost == 0.0 and q_raw_tokens:
            # Verify at least one >=4-char prefix/substring fuzzily overlaps so random gibberish abstains
            fuzzy_hit = any(
                len(qt) >= 4 and (qt[:4] in text_low or qt[-4:] in text_low)
                for qt in q_raw_tokens
            )
            if not fuzzy_hit and tri_sim < 0.34:
                continue

        combined = bm25 + (tri_sim * 3.2) + entity_boost
        if ch.get("chunk_type") == "line_item" and bm25 > 0:
            combined += 0.35
        if combined > 0.15:
            scored.append((combined, idx, list(dict.fromkeys(matched))[:8]))

    if not scored:
        return []

    scored.sort(key=lambda item: (-item[0], item[1]))
    top_raw = scored[0][0]
    limit = max(1, min(int(top_k), 25))
    results = []
    per_doc_counts = Counter()
    for raw_score, idx, matched in scored:
        ch = filtered[idx]
        fhash = ch["file_hash"]
        if per_doc_counts[fhash] >= 3:
            continue
        per_doc_counts[fhash] += 1
        norm_score = round(min(1.0, raw_score / max(top_raw, 1.0)), 3)
        results.append({
            **ch,
            "score": norm_score,
            "raw_score": round(raw_score, 3),
            "matched_terms": matched,
        })
        if len(results) >= limit:
            break
    return results


def build_rag_citations(retrieved_chunks, history_by_hash=None):
    """Collapse retrieved chunks into deduplicated, rank-ordered document/photo citation cards."""
    citations = []
    seen = {}
    lookup = history_by_hash if isinstance(history_by_hash, dict) else {}
    for ch in retrieved_chunks or []:
        fhash = ch.get("file_hash")
        if not fhash:
            continue
        if fhash not in seen:
            full = lookup.get(fhash) or {}
            entry = {
                "file_hash": fhash,
                "file_name": ch.get("file_name", ""),
                "media_type": ch.get("media_type", "application/octet-stream"),
                "is_photo": bool(ch.get("is_photo")),
                "blob_url": f"/api/history/blob/{fhash}",
                "document_kind": ch.get("document_kind", "document"),
                "document_id": ch.get("document_id") or "",
                "document_date": ch.get("document_date") or "",
                "issuer": ch.get("issuer") or "",
                "invoice_total": ch.get("invoice_total"),
                "origins": list(ch.get("origins") or []),
                "size_bytes": ch.get("size_bytes") or full.get("size_bytes", 0),
                "item_count": len(full.get("items") or []),
                "items_preview": (full.get("items") or [])[:5],
                "score": ch.get("score", 0.0),
                "matched_terms": list(ch.get("matched_terms") or []),
                "snippets": [f"[{ch.get('line_ref', 'Source')}] {ch.get('text', '')}"],
            }
            seen[fhash] = entry
            citations.append(entry)
        else:
            existing = seen[fhash]
            if len(existing["snippets"]) < 3:
                existing["snippets"].append(f"[{ch.get('line_ref', 'Source')}] {ch.get('text', '')}")
            for term in ch.get("matched_terms") or []:
                if term not in existing["matched_terms"] and len(existing["matched_terms"]) < 10:
                    existing["matched_terms"].append(term)
    return citations


def build_offline_rag_reply(question, citations, total_docs, total_photos, *, lang_code="en-IN"):
    """Synthesize a deterministic, 100% grounded 13-language RAG reply from retrieved invoice/photo citations."""
    lang = normalize_language_code(lang_code)
    tpl = RAG_TEMPLATES.get(lang, RAG_TEMPLATES["en-IN"])
    if total_docs == 0:
        return tpl["empty_vault"]
    if not citations:
        return "\n".join([
            tpl["no_match"].format(query=_clean_plain(question, 120), docs=total_docs, photos=total_photos),
            tpl["non_advice"],
        ])
    photo_hits = sum(1 for c in citations if c.get("is_photo"))
    lines = [tpl["head"].format(citations=len(citations), photo_hits=photo_hits, docs=total_docs)]
    for cite in citations[:6]:
        title = cite.get("document_id") or cite.get("file_name") or "Document"
        photo_tag = ", Photo" if cite.get("is_photo") else ""
        tot = cite.get("invoice_total")
        total_part = f", INR {tot}" if tot is not None else ""
        origins = "; ".join(cite.get("origins") or ["Local vault"])
        raw_snip = (cite.get("snippets") or [""])[0]
        short_snip = raw_snip[:165] + ("..." if len(raw_snip) > 165 else "")
        lines.append(
            tpl["cite_line"].format(
                kind_tag=str(cite.get("document_kind") or "doc").upper(),
                title=title,
                file_name=cite.get("file_name", ""),
                photo_tag=photo_tag,
                date=cite.get("document_date") or "-",
                issuer=cite.get("issuer") or "-",
                total_part=total_part,
                origins=origins,
                snippet=short_snip,
            )
        )
    lines.append(tpl["non_advice"])
    return "\n".join(lines)


def answer_history_rag(
    question,
    history_records,
    *,
    lang_code="en-IN",
    kind_filter="",
    photos_only=False,
    top_k=8,
    allow_llm=True,
    caller=None,
):
    """Execute full Hybrid Multilingual RAG over all historical invoices and photos."""
    clean_q = _clean_plain(question, MAX_RAG_QUERY_CHARS)
    if not clean_q:
        raise DocumentError("Enter or speak a search query for Invoice and Photo RAG.")
    lang = normalize_language_code(lang_code)
    lang_info = LANGUAGE_MAP[lang]
    records = history_records if isinstance(history_records, list) else []
    total_docs = len(records)
    total_photos = sum(1 for r in records if isinstance(r, dict) and r.get("is_photo"))
    history_by_hash = {r["file_hash"]: r for r in records if isinstance(r, dict) and r.get("file_hash")}

    chunks = build_rag_chunks(records)
    retrieved = retrieve_rag(
        clean_q,
        chunks,
        top_k=top_k,
        kind_filter=kind_filter,
        photos_only=photos_only,
    )
    citations = build_rag_citations(retrieved, history_by_hash)

    actions = [
        {"type": "set_view", "view": "history", "label": "Open Invoice & Photo History"},
    ]
    for cite in citations[:3]:
        label_id = cite.get("document_id") or cite.get("file_name") or cite["file_hash"][:8]
        actions.append({
            "type": "inspect_history",
            "file_hash": cite["file_hash"],
            "label": f"View {'Photo' if cite['is_photo'] else 'Doc'}: {label_id}",
        })

    # If vault is empty or zero chunks matched, abstain deterministically without calling external LLMs
    if not retrieved:
        offline_text = build_offline_rag_reply(clean_q, citations, total_docs, total_photos, lang_code=lang)
        return {
            "reply": offline_text,
            "citations": [],
            "retrieved_chunks": [],
            "stats": {
                "total_documents": total_docs,
                "total_photos": total_photos,
                "total_chunks_indexed": len(chunks),
                "matched_chunks": 0,
                "matched_documents": 0,
            },
            "language": lang,
            "language_name": lang_info["name"],
            "native_name": lang_info["native"],
            "rtl": lang_info["rtl"],
            "provider": "local_grounded",
            "model": "StockProof-Hybrid-RAG",
            "fallback_used": False,
            "actions": actions,
        }

    # Scrub PII from retrieved evidence chunks and merchant query before external cloud LLM synthesis
    scrubbed_evidence = []
    for rank_idx, ch in enumerate(retrieved, start=1):
        scrubbed_evidence.append({
            "rank": rank_idx,
            "file_name": redact_pii(ch.get("file_name", "")),
            "is_photo": ch.get("is_photo", False),
            "kind": ch.get("document_kind", ""),
            "document_id": redact_pii(ch.get("document_id", "")),
            "date": ch.get("document_date", ""),
            "supplier": redact_pii(ch.get("issuer", "")),
            "invoice_total": ch.get("invoice_total"),
            "origins": [redact_pii(o) for o in (ch.get("origins") or [])],
            "line_ref": ch.get("line_ref", ""),
            "text": redact_pii(ch.get("text", "")),
            "score": ch.get("score", 0.0),
        })

    system_prompt = (
        "You are StockProof Evidence RAG, a retrieval-augmented assistant over a merchant's local archive of invoices, stock records, and camera photos.\n"
        f"CRITICAL LANGUAGE RULE: Reply entirely in {lang_info['name']} ({lang_info['native']}, locale {lang}). "
        "Keep invoice IDs (e.g. VG-2048, NK-2026-118, RET-982), filenames, SKU codes (e.g. TEA-250), dates, and quantities/amounts in ASCII digits.\n"
        "STRICT GROUNDING & CITATION RULE: Answer ONLY using the Retrieved Evidence Chunks below. Cite the exact invoice/document ID, filename (noting if it is a camera photo), date, supplier, and item quantities. Never invent any document, item, or amount not present in the chunks.\n"
        "FORMAT RULE: Plain text only (concise bullet lines, under 170 words, TTS-friendly). No markdown tables, no em-dashes, no emojis. Include a short final clause noting that quantities and invoice costs are evidence for review while insurers decide claim payout.\n\n"
        f"Retrieved Evidence Chunks (Top {len(scrubbed_evidence)} of {len(chunks)} indexed chunks):\n"
        f"{json.dumps(scrubbed_evidence, ensure_ascii=False)[:12000]}"
    )
    user_messages = [{"role": "user", "content": redact_pii(clean_q)}]

    stats_payload = {
        "total_documents": total_docs,
        "total_photos": total_photos,
        "total_chunks_indexed": len(chunks),
        "matched_chunks": len(retrieved),
        "matched_documents": len(citations),
    }

    if caller is not None:
        t0 = time.perf_counter()
        custom_reply = _clean_plain(str(caller(system_prompt, user_messages, lang) or "").replace("\u2014", "-"), 4000)
        if custom_reply:
            return {
                "reply": custom_reply,
                "citations": citations,
                "retrieved_chunks": retrieved,
                "stats": stats_payload,
                "language": lang,
                "language_name": lang_info["name"],
                "native_name": lang_info["native"],
                "rtl": lang_info["rtl"],
                "provider": "custom",
                "model": "custom-rag-llm",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "fallback_used": False,
                "actions": actions,
            }

    if allow_llm:
        configured = _configured_providers()
        plan = _build_text_llm_plan(configured)
        dead_auth = set()
        chain = []
        for spec, model in plan:
            if spec["id"] in dead_auth:
                continue
            t0 = time.perf_counter()
            try:
                raw_reply = _call_text_model(spec, model, system_prompt, user_messages)
                cleaned_reply = _clean_plain(raw_reply.replace("\u2014", "-"), 4000)
                if not cleaned_reply:
                    raise ValueError("Empty RAG synthesis response.")
                latency = round((time.perf_counter() - t0) * 1000.0, 1)
                chain.append({"provider": spec["id"], "model": model, "ok": True, "latency_ms": latency})
                failed_before = [c["provider"] for c in chain[:-1] if not c["ok"]]
                return {
                    "reply": cleaned_reply,
                    "citations": citations,
                    "retrieved_chunks": retrieved,
                    "stats": stats_payload,
                    "language": lang,
                    "language_name": lang_info["name"],
                    "native_name": lang_info["native"],
                    "rtl": lang_info["rtl"],
                    "provider": spec["id"],
                    "model": model,
                    "latency_ms": latency,
                    "fallback_used": len(failed_before) > 0,
                    "failed_providers": list(dict.fromkeys(failed_before)),
                    "actions": actions,
                }
            except Exception as exc:
                latency = round((time.perf_counter() - t0) * 1000.0, 1)
                err_msg = _scrub_secret(exc, spec.get("api_key", ""))
                if _is_fatal_auth_error(err_msg):
                    dead_auth.add(spec["id"])
                chain.append({"provider": spec["id"], "model": model, "ok": False, "latency_ms": latency, "error": err_msg})

    offline_reply = build_offline_rag_reply(clean_q, citations, total_docs, total_photos, lang_code=lang)
    return {
        "reply": offline_reply,
        "citations": citations,
        "retrieved_chunks": retrieved,
        "stats": stats_payload,
        "language": lang,
        "language_name": lang_info["name"],
        "native_name": lang_info["native"],
        "rtl": lang_info["rtl"],
        "provider": "local_grounded",
        "model": "StockProof-Hybrid-RAG",
        "fallback_used": bool(allow_llm),
        "actions": actions,
    }
