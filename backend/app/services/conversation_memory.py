"""Conversation memory for the RE:STORE voice operator.

Facts recorded here are labelled with provenance:

- USER_STATED          the household said it in the conversation
- AI_INFERRED          the model guessed it; never treat as verified
- EVIDENCE_SUPPORTED   an uploaded evidence record corroborates the value
- UNKNOWN              recorded but not yet established

Nothing in this module submits anything, contacts anyone, or fabricates
official procedure details.
"""

import re
from datetime import datetime, timezone
from uuid import uuid4

PROVENANCE_UNKNOWN = "UNKNOWN"
PROVENANCE_AI_INFERRED = "AI_INFERRED"
PROVENANCE_USER_STATED = "USER_STATED"
PROVENANCE_EVIDENCE_SUPPORTED = "EVIDENCE_SUPPORTED"

PROVENANCE_RANK = {
    PROVENANCE_UNKNOWN: 0,
    PROVENANCE_AI_INFERRED: 1,
    PROVENANCE_USER_STATED: 2,
    PROVENANCE_EVIDENCE_SUPPORTED: 3,
}

PROVENANCE_LEGEND = {
    PROVENANCE_USER_STATED: "Said by the household during the conversation. Not independently verified.",
    PROVENANCE_AI_INFERRED: "Inferred by the model. Must never be presented as confirmed.",
    PROVENANCE_EVIDENCE_SUPPORTED: "Corroborated by an uploaded evidence record. Still not authenticated.",
    PROVENANCE_UNKNOWN: "Not established yet.",
}

LANGUAGE_HI = "hi-IN"
LANGUAGE_EN = "en-IN"
LANGUAGE_HINGLISH = "hinglish"
LANGUAGE_UNKNOWN = "unknown"

CLARITY_CLEAR = "clear"
CLARITY_UNCERTAIN = "uncertain"

DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
LATIN_RE = re.compile(r"[A-Za-z]")

UNCERTAINTY_MARKERS = (
    "[inaudible]",
    "[unclear]",
    "�",
    "???",
    "###",
)

# Exact-match acknowledgements that are valid confirmed speech despite being
# shorter than three letters or absent from RECOGNITION_VOCAB.
SHORT_ACKS = frozenset(
    {
        "हाँ",
        "हां",
        "हूँ",
        "हम्म",
        "जी",
        "अच्छा",
        "ठीक है",
        "बिल्कुल",
        "yes",
        "yeah",
        "yep",
        "ok",
        "okay",
        "sure",
        "hmm",
        "haan",
        "ji",
        "acha",
        "theek hai",
        "bilkul",
    }
)

QUESTION_STARTERS_EN = (
    "what",
    "which",
    "when",
    "where",
    "who",
    "why",
    "how",
    "is",
    "are",
    "do",
    "does",
    "did",
    "can",
    "could",
    "would",
    "will",
    "should",
    "have",
    "has",
    "please tell",
)

QUESTION_STARTERS_HI = (
    "क्या",
    "कौन",
    "कब",
    "कहाँ",
    "कहाँ",
    "क्यों",
    "कैसे",
    "किस",
    "कितने",
    "बताइए",
    "बताओ",
)

# Each topic maps to how a household *answers* it and how the assistant
# *asks* it, across Hindi, English and Hinglish spellings.
TOPIC_REGISTRY: dict[str, dict] = {
    "disaster_type": {
        "label": "Disaster type (आपदा का प्रकार)",
        "priority": 10,
        "answer_keywords": [
            "flood",
            "flooding",
            "baadh",
            "baadhi",
            "बाढ़",
            "बाढ",
            "fire",
            "आग",
            "aag",
            "cyclone",
            "toofan",
            "तूफान",
            "earthquake",
            "bhukamp",
            "भूकंप",
            "landslide",
            "storm",
            "hailstorm",
            "ओलावृष्टि",
            "disaster",
            "आपदा",
            "tsunami",
            "सुनामी",
        ],
        "question_keywords": [
            "disaster",
            "what happened",
            "which disaster",
            "what kind of disaster",
            "type of disaster",
            "kya hua",
            "kya huaa",
            "kaun si aapda",
            "क्या हुआ",
            "कौन सी आपदा",
            "किस तरह की आपदा",
            "प्राकृतिक आपदा",
        ],
    },
    "household_safety": {
        "label": "Household safety (घर की सुरक्षा)",
        "priority": 20,
        "answer_keywords": [
            "safe",
            "safely",
            "safety",
            "सुरक्षित",
            "surakshit",
            "shelter",
            "relief camp",
            "राहत शिविर",
            "evacuated",
            "बच गए",
            "bach gaye",
            "injured",
            "घायल",
            "ghayal",
            "harmed",
            "no one hurt",
            "koi chot",
            "कोई चोट",
            "not safe",
            "unsafe",
        ],
        "question_keywords": [
            "safe",
            "safety",
            "everyone safe",
            "family safe",
            "are you safe",
            "सुरक्षित",
            "क्या आप सुरक्षित",
            "shelter",
            "आपके घर",
        ],
    },
    "damaged_documents": {
        "label": "Damaged or lost documents (नष्ट/खोए दस्तावेज)",
        "priority": 30,
        "answer_keywords": [
            "document",
            "documents",
            "दस्तावेज",
            "कागजात",
            "kagajat",
            "id card",
            "aadhaar",
            "आधार",
            "ration card",
            "राशन कार्ड",
            "passport",
            "पासपोर्ट",
            "certificate",
            "प्रमाणपत्र",
            "passbook",
            "lost",
            "खो गए",
            "gone",
            "gayab",
            "गायब",
            "बर्बाद",
            "tabaah",
            "नष्ट",
            "destroyed",
            "damaged",
        ],
        "question_keywords": [
            "which document",
            "what documents",
            "documents",
            "दस्तावेज",
            "कागजात",
            "kaun se kagaz",
            "kaun se document",
            "aadhaar card",
            "क्या कागज",
        ],
    },
    "available_evidence": {
        "label": "Available evidence (उपलब्ध प्रमाण)",
        "priority": 40,
        "answer_keywords": [
            "photo",
            "photos",
            "फोटो",
            "picture",
            "copy",
            "photocopy",
            "सील कॉपी",
            "xerox",
            "screenshot",
            "स्क्रीनशॉट",
            "proof",
            "प्रमाण",
            "सबूत",
            "evidence",
            "record",
            "voucher",
            "receipt",
            "रसीद",
            "scan",
        ],
        "question_keywords": [
            "evidence",
            "any proof",
            "any photo",
            "any copy",
            "photocopy",
            "प्रमाण",
            "फोटो",
            "कोई कॉपी",
            "सबूत",
        ],
    },
    "recovery_priority": {
        "label": "Recovery priority (रिकवरी की प्राथमिकता)",
        "priority": 50,
        "answer_keywords": [
            "first",
            "priority",
            "urgent",
            "सबसे जरूरी",
            "sabse zaroori",
            "पहले",
            "pehle",
            "most important",
            "immediately",
            "तुरंत",
            "turant",
            "most urgent",
        ],
        "question_keywords": [
            "priority",
            "most important",
            "what first",
            "which one first",
            "सबसे जरूरी",
            "पहले क्या",
            "क्या पहले",
        ],
    },
    "household_location": {
        "label": "Household location (स्थान)",
        "priority": 60,
        "answer_keywords": [
            "i live in",
            "we live in",
            "my city",
            "our village",
            "हमारा गांव",
            "हमारा शहर",
            "मेरा शहर",
            "मैं रहता",
            "मैं रहती",
            "रहते हैं",
            "pin code",
            "pincode",
            "पिन कोड",
            "address",
            "पता",
        ],
        "question_keywords": [
            "where do you live",
            "your location",
            "your address",
            "which city",
            "village",
            "आप कहाँ रहते",
            "आपका पता",
            "कौन सा शहर",
        ],
    },
    "family_situation": {
        "label": "Family situation (परिवार की स्थिति)",
        "priority": 70,
        "answer_keywords": [
            "family",
            "परिवार",
            "parivar",
            "members",
            "children",
            "बच्चे",
            "bachche",
            "elderly",
            "बुजुर्ग",
            "husband",
            "wife",
            "पति",
            "पत्नी",
            "son",
            "daughter",
            "बेटा",
            "बेटी",
        ],
        "question_keywords": [
            "family members",
            "how many people",
            "any children",
            "elderly",
            "परिवार में",
            "कितने लोग",
            "बच्चे हैं",
        ],
    },
}

# Ordered topics the operator should work through when nothing is known yet.
TOPIC_ORDER = sorted(
    TOPIC_REGISTRY,
    key=lambda topic: TOPIC_REGISTRY[topic]["priority"],
)

DOC_CANONICAL_NAMES: list[tuple[str, tuple[str, ...]]] = [
    ("Aadhaar card", ("aadhaar", "aadhar", "आधार")),
    ("Ration card", ("ration card", "राशन कार्ड", "ration")),
    ("Passport", ("passport", "पासपोर्ट")),
    ("Voter ID", ("voter id", "voter card", "मतदाता पहचान", "election card")),
    ("Driving licence", ("driving licence", "driving license", "ड्राइविंग लाइसेंस")),
    ("PAN card", ("pan card", "पैन कार्ड")),
    ("Bank passbook", ("passbook", "pass book", "पासबुक")),
    ("Insurance policy", ("insurance", "बीमा")),
    ("Property papers", ("property paper", "property document", "संपत्ति कागज", "नामांतरण")),
    ("Caste certificate", ("caste certificate", "जाति प्रमाणपत्र")),
    ("Birth certificate", ("birth certificate", "जन्म प्रमाणपत्र")),
    ("Marriage certificate", ("marriage certificate", "विवाह प्रमाणपत्र")),
    ("School certificate", ("school certificate", "marksheet", "मार्कशीट", "report card")),
    ("Electricity bill", ("electricity bill", "बिजली बिल")),
    ("Water bill", ("water bill", "पानी बिल")),
    ("Agriculture records", ("khasra", "khatauni", "खसरा", "खतौनी")),
]

DAMAGE_CONTEXT_KEYWORDS = (
    "lost",
    "lose",
    "missing",
    "gone",
    "damaged",
    "destroyed",
    "washed",
    "burnt",
    "burned",
    "soaked",
    "wet",
    "torn",
    "gayab",
    "khoye",
    "khoya",
    "tabaah",
        "barbaad",
        "nashth",
        "dudd",
        "dhul",
        "gayaa",
        "behad",
        "doob",
        "बर्बाद",
        "नष्ट",
        "खो",
        "गायब",
        "धुल",
        "बह",
        "जल",
        "उड़",
        "टूट",
        "बिगड़",
        "डूब",
    )

DISASTER_VALUE_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("flood", ("flood", "flooding", "baadh", "baadhi", "बाढ़", "बाढ")),
    ("fire", ("fire", "aag", "आग", "आगजनी", "blaze")),
    ("cyclone", ("cyclone", "toofan", "तूफान", "typhoon")),
    ("earthquake", ("earthquake", "bhukamp", "भूकंप")),
    ("landslide", ("landslide", "भूस्खलन")),
    ("hailstorm", ("hailstorm", "ओलावृष्टि", "olavrishti")),
    ("tsunami", ("tsunami", "सुनामी")),
    ("storm", ("storm", "thunderstorm", "आंधी")),
)

EVIDENCE_SUPPORT_KEYWORDS = (
    "photo",
    "photos",
    "picture",
    "copy",
    "photocopy",
    "xerox",
    "scan",
    "screenshot",
    "proof",
    "evidence",
    "receipt",
    "voucher",
    "फोटो",
    "कॉपी",
    "प्रमाण",
    "सबूत",
    "रसीद",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def merge_provenance(existing: str | None, incoming: str | None) -> str:
    """Strongest provenance wins; unknown incoming keeps whatever exists."""
    existing_rank = PROVENANCE_RANK.get(existing or PROVENANCE_UNKNOWN, 0)
    incoming_rank = PROVENANCE_RANK.get(incoming or PROVENANCE_UNKNOWN, 0)
    if incoming_rank >= existing_rank:
        return incoming or PROVENANCE_UNKNOWN
    return existing or PROVENANCE_UNKNOWN


def resolve_provenance(
    requested: str | None,
    *,
    transcript: str = "",
    value: str = "",
    evidence_ids: set[str] | None = None,
    source: str = "assistant",
) -> str:
    """Clamp a provenance claim so the model can never self-certify.

    The model may claim EVIDENCE_SUPPORTED only when a real evidence id is
    supplied, and may claim USER_STATED only when the value actually appears
    in what the household said (or, when no value is given, when there is a
    household transcript at all).
    """
    requested = (requested or "").strip().upper()
    if requested not in PROVENANCE_RANK:
        return PROVENANCE_AI_INFERRED

    if requested == PROVENANCE_EVIDENCE_SUPPORTED:
        if source == "evidence" and evidence_ids:
            return PROVENANCE_EVIDENCE_SUPPORTED
        return PROVENANCE_AI_INFERRED

    if requested == PROVENANCE_USER_STATED:
        if source == "user":
            return PROVENANCE_USER_STATED
        if value:
            needle = value.strip().lower()
            haystack = (transcript or "").strip().lower()
            if needle and needle in haystack:
                return PROVENANCE_USER_STATED
            return PROVENANCE_AI_INFERRED
        if transcript:
            return PROVENANCE_USER_STATED
        return PROVENANCE_AI_INFERRED

    return requested


# Common Hindi words in Latin script. Conservative on purpose: English-only
# text must keep detecting as English (no "the", "ha", "mat", "ho"…).
ROMANIZED_HINDI_MARKERS = frozenset(
    {
        "mera", "mere", "meri", "mujhe", "humein",
        "aap", "aapka", "aapki", "aapke", "tum", "tumhara",
        "kya", "kyun", "kaise", "kaisa", "kahan", "kaun", "kabhi",
        "hai", "hain", "hoon", "hoga", "hoge",
        "nahi", "nahin", "karo", "karunga", "karungi", "karna",
        "gaya", "gayi", "gaye",
        "ghar", "madad", "baadh", "pani", "paani", "zameen",
        "sarkar", "chahiye", "zarurat", "zaroorat",
        "bataiye", "batao", "haan", "theek", "dhanyavaad", "namaste",
        "bhai", "abhi", "phir", "yaar", "matlab", "bilkul", "sahi", "galat",
        "wahan", "yahan", "andar", "bahar",
    }
)


def _has_romanized_hindi(text: str) -> bool:
    words = set(re.findall(r"[a-z']+", text.lower()))
    return bool(words & ROMANIZED_HINDI_MARKERS)


# Common Devanagari words that appear in almost any real Hindi utterance.
DEVANAGARI_CORE_WORDS = frozenset(
    {
        "मदद", "चाहिए", "मुझे", "क्या", "कैसे", "नहीं", "करें", "करना",
        "गया", "गई", "हुआ", "हुई", "बताएं", "बताइए", "सकते", "सकता",
        "लिए", "पहले", "अभी", "यहाँ", "वहाँ", "मेरा", "मेरी", "मेरे",
        "आपका", "आपकी", "आपके", "होगा", "होगी", "कीजिए", "बात", "समय",
    }
)

# English filler/question words that keep ordinary English turns "clear".
ENGLISH_CORE_WORDS = frozenset(
    {
        "hello", "help", "please", "sorry", "thank", "house", "home",
        "family", "name", "number", "phone", "address", "city", "village",
        "water", "food", "money", "next", "first", "what", "where", "when",
        "which", "should", "need", "want", "english", "hindi", "answer",
        "again", "today", "tomorrow", "okay", "yes", "documents", "document",
    }
)


def _build_recognition_vocab() -> frozenset:
    """Words/phrases that prove a transcript is recognizable speech."""
    entries: set[str] = set()
    for topic in TOPIC_REGISTRY.values():
        for key in ("answer_keywords", "question_keywords"):
            for phrase in topic.get(key, ()):
                entries.add(phrase.strip().lower())
    entries.update(phrase.strip().lower() for phrase in EVIDENCE_SUPPORT_KEYWORDS)
    entries.update(phrase.strip().lower() for phrase in ROMANIZED_HINDI_MARKERS)
    entries.update(phrase.strip().lower() for phrase in DEVANAGARI_CORE_WORDS)
    entries.update(phrase.strip().lower() for phrase in ENGLISH_CORE_WORDS)
    # Drop 1-2 character entries: too prone to accidental substring matches.
    return frozenset(entry for entry in entries if len(entry) >= 3)


RECOGNITION_VOCAB = _build_recognition_vocab()


def _has_recognizable_content(text: str) -> bool:
    """Whether the transcript contains any known vocabulary.

    Catches well-formed gibberish (e.g. STT hallucinating a grammatical
    sentence from reversed/noise audio), which no marker or length check
    would flag.
    """
    lowered = text.lower()
    return any(entry in lowered for entry in RECOGNITION_VOCAB)


def detect_language(text: str) -> str:
    """Detect Hindi, English or Hinglish from a transcript."""
    if not text or not text.strip():
        return LANGUAGE_UNKNOWN

    devanagari = len(DEVANAGARI_RE.findall(text))
    latin = len(LATIN_RE.findall(text))

    if devanagari == 0 and latin == 0:
        return LANGUAGE_UNKNOWN
    if devanagari > 0 and latin == 0:
        return LANGUAGE_HI
    if latin > 0 and devanagari == 0:
        if _has_romanized_hindi(text):
            return LANGUAGE_HINGLISH
        return LANGUAGE_EN

    # Both scripts present: Hinglish when Latin still carries real weight.
    if latin >= 4 and devanagari >= 2:
        return LANGUAGE_HINGLISH
    if devanagari > latin:
        return LANGUAGE_HI
    return LANGUAGE_HINGLISH


def language_label(language: str) -> str:
    """Human-readable name for a detected language code."""
    if language == LANGUAGE_EN:
        return "English"
    if language == LANGUAGE_HINGLISH:
        return "Hinglish (a natural mix of Hindi and English)"
    if language == LANGUAGE_HI:
        return "Hindi"
    return "the conversation language"


def language_matches(reply_language: str, expected_language: str) -> bool:
    """Whether an assistant reply's language fits the conversation language.

    Script-based and conservative: an unreadable/unknown reply is not treated
    as a proven mismatch (no pointless retries), but a pure-English reply to a
    Hindi turn (or any Devanagari in an English turn) is.
    """
    if not expected_language or expected_language == LANGUAGE_UNKNOWN:
        return True
    if reply_language == LANGUAGE_UNKNOWN:
        return True
    if expected_language == LANGUAGE_EN:
        return reply_language == LANGUAGE_EN
    if expected_language == LANGUAGE_HI:
        # Natural Hindi replies may mix in English nouns (Hinglish by script).
        return reply_language in (LANGUAGE_HI, LANGUAGE_HINGLISH)
    if expected_language == LANGUAGE_HINGLISH:
        # Hinglish turns accept Hindi, English or mixed replies.
        return reply_language in (LANGUAGE_HINGLISH, LANGUAGE_HI, LANGUAGE_EN)
    return True


def assess_transcript_clarity(text: str) -> dict:
    """Flag speech-recognition output that should be confirmed before use."""
    stripped = (text or "").strip()
    if not stripped:
        return {"clarity": CLARITY_UNCERTAIN, "reason": "empty"}

    lowered = stripped.lower()

    # Short acknowledgements ("हाँ", "जी", "अच्छा", "ok") are real speech even
    # though they carry fewer than three letters or are missing from the
    # recognition vocabulary. Exact match only, so gibberish still fails.
    if lowered.strip(".?!।, ") in SHORT_ACKS:
        return {"clarity": CLARITY_CLEAR, "reason": "ack"}

    for marker in UNCERTAINTY_MARKERS:
        if marker in lowered:
            return {"clarity": CLARITY_UNCERTAIN, "reason": "uncertainty_marker"}

    letters = [ch for ch in stripped if ch.isalpha()]
    if len(letters) < 3:
        return {"clarity": CLARITY_UNCERTAIN, "reason": "too_short"}

    symbols = [
        ch
        for ch in stripped
        if not ch.isalnum() and not ch.isspace() and ch not in ".?!,;:'\"-()।"
    ]
    if stripped and len(symbols) / len(stripped) > 0.4:
        return {"clarity": CLARITY_UNCERTAIN, "reason": "symbol_heavy"}

    # Well-formed gibberish (STT hallucinating from noise or reversed audio)
    # carries no known words: never treat it as confirmed speech.
    if not _has_recognizable_content(stripped):
        return {"clarity": CLARITY_UNCERTAIN, "reason": "unrecognized_content"}

    return {"clarity": CLARITY_CLEAR, "reason": "ok"}


def _contains_any(text: str, keywords) -> str | None:
    lowered = text.lower()
    for keyword in keywords:
        if keyword.lower() in lowered:
            return keyword
    return None


def extract_disaster_type(text: str) -> str | None:
    lowered = text.lower()
    for canonical, aliases in DISASTER_VALUE_MAP:
        for alias in aliases:
            lowered_alias = alias.lower()
            if lowered_alias.isascii():
                # Word boundaries: "aage"/"ahead" must not match "aag" (fire).
                if re.search(rf"\b{re.escape(lowered_alias)}\b", lowered):
                    return canonical
            elif lowered_alias in lowered:
                return canonical
    return None


def extract_document_names(text: str) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    for canonical, aliases in DOC_CANONICAL_NAMES:
        for alias in aliases:
            if alias.lower() in lowered:
                if canonical not in found:
                    found.append(canonical)
                break
    return found


def extract_user_facts(text: str) -> list[dict]:
    """Deterministic, conservative fact extraction from a household utterance."""
    if not text or not text.strip():
        return []

    facts: list[dict] = []
    lowered = text.lower()

    disaster = extract_disaster_type(text)
    if disaster:
        facts.append({"key": "disaster_type", "value": disaster})

    documents = extract_document_names(text)
    if documents:
        damage_context = _contains_any(text, DAMAGE_CONTEXT_KEYWORDS)
        key = "damaged_documents" if damage_context else "documents_mentioned"
        facts.append({"key": key, "value": ", ".join(documents)})

    if _contains_any(text, EVIDENCE_SUPPORT_KEYWORDS):
        evidence_docs = extract_document_names(text)
        value = ", ".join(evidence_docs) if evidence_docs else "general evidence"
        facts.append({"key": "available_evidence", "value": value})

    safety_hit = _contains_any(text, TOPIC_REGISTRY["household_safety"]["answer_keywords"])
    if safety_hit:
        negated = any(
            marker in lowered
            for marker in ("not safe", "unsafe", "सुरक्षित नहीं", "नहीं सुरक्षित", "nahin surakshit")
        )
        facts.append(
            {
                "key": "household_safety",
                "value": "not safe" if negated else f"reported: {safety_hit}",
            }
        )

    priority_hit = _contains_any(text, TOPIC_REGISTRY["recovery_priority"]["answer_keywords"])
    if priority_hit:
        facts.append({"key": "recovery_priority", "value": f"reported: {priority_hit}"})

    location_match = re.search(
        r"(?:we live in|i live in|my city is|our village is|हमारा गांव|हमारा शहर|मेरा शहर)"
        r"\s*([A-Za-zऀ-ॿ][A-Za-zऀ-ॿ\s]{1,25})",
        text,
        flags=re.IGNORECASE,
    )
    if location_match:
        value = location_match.group(1).strip(" .,")
        if value:
            facts.append({"key": "household_location", "value": value[:80]})

    seen: set[str] = set()
    unique: list[dict] = []
    for fact in facts:
        if fact["key"] in seen:
            continue
        seen.add(fact["key"])
        unique.append(fact)
    return unique


def detect_answered_topics(text: str) -> list[str]:
    """Topics this utterance plausibly answers."""
    if not text or not text.strip():
        return []

    answered: list[str] = []
    for topic, spec in TOPIC_REGISTRY.items():
        if _contains_any(text, spec["answer_keywords"]):
            answered.append(topic)
    return answered


def _sentence_is_question(sentence: str) -> bool:
    stripped = sentence.strip()
    if not stripped:
        return False
    if "?" in stripped or "؟" in stripped:
        return True
    words = re.split(r"[\s,]+", stripped.lower())
    if not words:
        return False
    first = words[0].strip(".:;!")
    if first in QUESTION_STARTERS_EN or first in QUESTION_STARTERS_HI:
        return True
    return any(word in QUESTION_STARTERS_HI for word in words)


def _split_sentences(reply: str) -> list[str]:
    return [
        part.strip()
        for part in re.split(r"(?<=[.?!।!?])\s+", reply)
        if part.strip()
    ]


def _mentions_new_document(sentence: str, answer_summaries: dict | None) -> bool:
    """Whether the sentence names a document the recorded answers never covered.

    Lets a follow-up like "क्या राशन कार्ड भी नष्ट हुआ?" survive when only the
    Aadhaar card was answered earlier: same topic, new document.
    """
    if not answer_summaries:
        return False
    sentence_docs = set(extract_document_names(sentence))
    if not sentence_docs:
        return False
    known: set[str] = set()
    for summary in answer_summaries.values():
        known.update(extract_document_names(summary or ""))
    return bool(sentence_docs - known)


def filter_duplicate_questions(
    reply: str,
    answered_topics: set[str] | list[str],
    fallback: str | None = None,
    answer_summaries: dict | None = None,
) -> tuple[str, bool, list[str]]:
    """Drop question sentences that only re-ask already answered topics.

    A question is removed only when every topic it touches is already
    answered, and never when it names a document absent from the recorded
    answers (a partial-answer follow-up is new information, not a repeat).
    """
    answered = {topic for topic in answered_topics if topic in TOPIC_REGISTRY}
    if not reply or not answered:
        return reply, False, []

    removed: list[str] = []
    kept: list[str] = []
    for sentence in _split_sentences(reply):
        if not _sentence_is_question(sentence):
            kept.append(sentence)
            continue

        matched = {
            topic
            for topic, spec in TOPIC_REGISTRY.items()
            if _contains_any(sentence, spec["question_keywords"])
            or _contains_any(sentence, spec["answer_keywords"])
        }
        if matched and matched.issubset(answered):
            if _mentions_new_document(sentence, answer_summaries):
                kept.append(sentence)
                continue
            removed.append(sentence)
            continue
        kept.append(sentence)

    if not removed:
        return reply, False, []

    cleaned = " ".join(kept).strip()
    if not cleaned:
        cleaned = (
            fallback
            or "ठीक है, मैंने यह जानकारी दर्ज कर ली है। "
            "अब हम अगले कदम पर चलते हैं।"
        )
    return cleaned, True, removed


def record_questions_asked(connection, mission_id: str, reply: str, turn_id: str) -> list[str]:
    """Persist which topics the assistant asked about (only if still open)."""
    if not reply:
        return []

    now = utc_now_iso()
    asked: list[str] = []
    for sentence in _split_sentences(reply):
        if not _sentence_is_question(sentence):
            continue
        for topic, spec in TOPIC_REGISTRY.items():
            if topic in asked:
                continue
            hit = _contains_any(sentence, spec["question_keywords"]) or _contains_any(
                sentence, spec["answer_keywords"]
            )
            if not hit:
                continue
            row = connection.execute(
                "SELECT status FROM conversation_questions WHERE mission_id = ? AND topic = ?",
                (mission_id, topic),
            ).fetchone()
            if row is not None and row["status"] == "answered":
                continue
            if row is None:
                connection.execute(
                    """
                    INSERT INTO conversation_questions
                    (id, mission_id, topic, status, answer_summary, source_turn_id, asked_at, updated_at)
                    VALUES (?, ?, ?, 'asked', NULL, ?, ?, ?)
                    """,
                    (str(uuid4()), mission_id, topic, turn_id, now, now),
                )
            else:
                connection.execute(
                    """
                    UPDATE conversation_questions
                    SET status = 'asked', source_turn_id = ?, updated_at = ?
                    WHERE mission_id = ? AND topic = ? AND status != 'answered'
                    """,
                    (turn_id, now, mission_id, topic),
                )
            asked.append(topic)
    return asked


def _non_question_text(text: str) -> str:
    """Drop question fragments from an utterance.

    Asking about a topic is not answering it: without this, a user who asks
    "क्या राशन कार्ड भी नष्ट हुआ?" would have the topic marked answered and
    every later follow-up on it would be suppressed as a duplicate.
    """
    parts = re.split(r"(?<=[.?!।!?])\s+|\n|,", text or "")
    kept = [part.strip() for part in parts if part.strip() and not _sentence_is_question(part)]
    return " ".join(kept).strip()


def mark_topics_answered(
    connection,
    mission_id: str,
    transcript: str,
    turn_id: str | None = None,
) -> list[str]:
    answered = detect_answered_topics(_non_question_text(transcript))
    if not answered:
        return []

    now = utc_now_iso()
    summary = transcript.strip()[:200]
    for topic in answered:
        row = connection.execute(
            "SELECT id, status FROM conversation_questions WHERE mission_id = ? AND topic = ?",
            (mission_id, topic),
        ).fetchone()
        if row is None:
            connection.execute(
                """
                INSERT INTO conversation_questions
                (id, mission_id, topic, status, answer_summary, source_turn_id, asked_at, updated_at)
                VALUES (?, ?, ?, 'answered', ?, ?, ?, ?)
                """,
                (str(uuid4()), mission_id, topic, summary, turn_id, now, now),
            )
        else:
            connection.execute(
                """
                UPDATE conversation_questions
                SET status = 'answered', answer_summary = ?, source_turn_id = ?,
                    updated_at = ?
                WHERE mission_id = ? AND topic = ?
                """,
                (summary, turn_id, now, mission_id, topic),
            )
    return answered


def upsert_fact(
    connection,
    mission_id: str,
    key: str,
    value: str,
    provenance: str,
    source: str,
    source_ref: str | None = None,
) -> dict:
    key = key.strip()[:64]
    value = value.strip()[:500]
    if not key or not value:
        raise ValueError("fact key and value are required")

    if provenance not in PROVENANCE_RANK:
        provenance = PROVENANCE_AI_INFERRED
    if source == "assistant" and provenance == PROVENANCE_EVIDENCE_SUPPORTED:
        provenance = PROVENANCE_AI_INFERRED

    now = utc_now_iso()
    existing = connection.execute(
        "SELECT * FROM conversation_memory WHERE mission_id = ? AND fact_key = ?",
        (mission_id, key),
    ).fetchone()

    if existing is None:
        connection.execute(
            """
            INSERT INTO conversation_memory
            (id, mission_id, fact_key, fact_value, provenance, source, source_ref, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (str(uuid4()), mission_id, key, value, provenance, source, source_ref, now, now),
        )
        final_provenance = provenance
    else:
        final_provenance = merge_provenance(existing["provenance"], provenance)
        # A stronger provenance already on record keeps its value: an
        # AI restatement must never downgrade or replace it.
        keep_existing_value = PROVENANCE_RANK[final_provenance] > PROVENANCE_RANK.get(
            provenance, 0
        )
        connection.execute(
            """
            UPDATE conversation_memory
            SET fact_value = CASE WHEN ? THEN fact_value ELSE ? END,
                provenance = ?,
                source = ?,
                source_ref = ?,
                updated_at = ?
            WHERE mission_id = ? AND fact_key = ?
            """,
            (
                1 if keep_existing_value else 0,
                value,
                final_provenance,
                source,
                source_ref,
                now,
                mission_id,
                key,
            ),
        )

    row = connection.execute(
        "SELECT * FROM conversation_memory WHERE mission_id = ? AND fact_key = ?",
        (mission_id, key),
    ).fetchone()
    return dict(row) if row is not None else {}


def evidence_supports_value(connection, mission_id: str, value: str) -> str | None:
    """Return an evidence id whose filename or parsed claim contains the value."""
    needle = (value or "").strip().lower()
    if len(needle) < 4:
        return None

    rows = connection.execute(
        """
        SELECT id, original_filename FROM evidence_files
        WHERE mission_id = ?
        """,
        (mission_id,),
    ).fetchall()
    for row in rows:
        if needle in (row["original_filename"] or "").lower():
            return row["id"]

    claim_rows = connection.execute(
        """
        SELECT c.id AS claim_id, c.evidence_id, c.extracted_value
        FROM extracted_claims c
        WHERE c.mission_id = ?
        LIMIT 500
        """,
        (mission_id,),
    ).fetchall()
    for row in claim_rows:
        if needle in (row["extracted_value"] or "").lower():
            return row["evidence_id"]
    return None


def record_fact(
    connection,
    mission_id: str,
    key: str,
    value: str,
    *,
    provenance: str,
    source: str,
    source_ref: str | None = None,
    transcript: str = "",
) -> dict:
    """Record a fact, upgrading it to EVIDENCE_SUPPORTED when corroborated."""
    final_provenance = resolve_provenance(
        provenance,
        transcript=transcript,
        value=value,
        source=source,
    )
    evidence_id = None
    if final_provenance != PROVENANCE_EVIDENCE_SUPPORTED:
        evidence_id = evidence_supports_value(connection, mission_id, value)
        if evidence_id:
            final_provenance = PROVENANCE_EVIDENCE_SUPPORTED
            source = "evidence"
            source_ref = evidence_id

    return upsert_fact(
        connection,
        mission_id,
        key,
        value,
        final_provenance,
        source,
        source_ref,
    )


def load_facts(connection, mission_id: str, limit: int = 100) -> list[dict]:
    rows = connection.execute(
        """
        SELECT * FROM conversation_memory
        WHERE mission_id = ?
        ORDER BY
          CASE provenance
            WHEN 'EVIDENCE_SUPPORTED' THEN 0
            WHEN 'USER_STATED' THEN 1
            WHEN 'AI_INFERRED' THEN 2
            ELSE 3
          END,
          updated_at DESC
        LIMIT ?
        """,
        (mission_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def load_questions(connection, mission_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT * FROM conversation_questions
        WHERE mission_id = ?
        ORDER BY updated_at DESC
        """,
        (mission_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def answered_topics(connection, mission_id: str) -> set[str]:
    return {
        row["topic"]
        for row in connection.execute(
            "SELECT topic FROM conversation_questions WHERE mission_id = ? AND status = 'answered'",
            (mission_id,),
        ).fetchall()
    }


def answered_summaries(connection, mission_id: str) -> dict[str, str]:
    """Map each answered topic to its recorded answer summary."""
    return {
        row["topic"]: row["answer_summary"] or ""
        for row in connection.execute(
            """
            SELECT topic, answer_summary FROM conversation_questions
            WHERE mission_id = ? AND status = 'answered'
            """,
            (mission_id,),
        ).fetchall()
    }


def next_missing_topics(connection, mission_id: str, limit: int = 5) -> list[dict]:
    answered = answered_topics(connection, mission_id)
    return [
        {"topic": topic, "label": TOPIC_REGISTRY[topic]["label"]}
        for topic in TOPIC_ORDER
        if topic not in answered
    ][:limit]


def summarize_memory(connection, mission_id: str) -> dict:
    facts = load_facts(connection, mission_id)
    by_provenance = {provenance: 0 for provenance in PROVENANCE_RANK}
    for fact in facts:
        by_provenance[fact["provenance"]] = by_provenance.get(fact["provenance"], 0) + 1

    questions = load_questions(connection, mission_id)
    answered = [q for q in questions if q["status"] == "answered"]
    asked = [q for q in questions if q["status"] == "asked"]

    return {
        "fact_count": len(facts),
        "by_provenance": by_provenance,
        "facts": facts,
        "answered_questions": answered,
        "open_questions": asked,
        "missing_topics": next_missing_topics(connection, mission_id),
        "provenance_legend": PROVENANCE_LEGEND,
    }


def build_memory_block(connection, mission_id: str) -> str:
    """Compact, labelled context block injected into the voice LLM prompt."""
    facts = load_facts(connection, mission_id, limit=30)
    questions = load_questions(connection, mission_id)
    answered = [q for q in questions if q["status"] == "answered"]
    asked = [q for q in questions if q["status"] == "asked"]

    lines: list[str] = ["Conversation memory for this mission (authoritative recall):"]
    if facts:
        for fact in facts:
            lines.append(
                f"- {fact['fact_key']}: {fact['fact_value']} "
                f"[{fact['provenance']}]"
            )
    else:
        lines.append("- (no facts recorded yet)")

    if answered:
        lines.append(
            "Topics already answered — NEVER ask these again: "
            + ", ".join(sorted({q["topic"] for q in answered}))
        )
    else:
        lines.append("Topics already answered: none yet")

    if asked:
        lines.append(
            "Topics previously asked but still open (do not repeat verbatim): "
            + ", ".join(sorted({q["topic"] for q in asked}))
        )

    missing = next_missing_topics(connection, mission_id, limit=4)
    if missing:
        lines.append(
            "Ask about these only when needed, one at a time: "
            + ", ".join(item["topic"] for item in missing)
        )

    lines.append(
        "Provenance rules: USER_STATED = household said it; AI_INFERRED = your guess, "
        "never present it as confirmed; EVIDENCE_SUPPORTED = an evidence record matches; "
        "UNKNOWN = not established. Follow the user's language, switching between "
        "Hindi, English and Hinglish as they do."
    )
    return "\n".join(lines)


def record_llm_memory(
    connection,
    mission_id: str,
    args: dict,
    transcript: str,
    turn_id: str | None = None,
) -> dict:
    """Persist memory recorded by the model under strict provenance clamps."""
    recorded: list[dict] = []
    for entry in (args or {}).get("facts", []) or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key", "")).strip()
        value = str(entry.get("value", "")).strip()
        if not key or not value:
            continue
        provenance = resolve_provenance(
            str(entry.get("provenance", PROVENANCE_AI_INFERRED)),
            transcript=transcript,
            value=value,
            source="assistant",
        )
        fact = record_fact(
            connection,
            mission_id,
            key,
            value,
            provenance=provenance,
            source="assistant",
            source_ref=turn_id,
            transcript=transcript,
        )
        recorded.append(
            {
                "key": fact.get("fact_key", key),
                "value": fact.get("fact_value", value),
                "provenance": fact.get("provenance", PROVENANCE_AI_INFERRED),
            }
        )

    answered: list[str] = []
    for topic in (args or {}).get("answered_topics", []) or []:
        topic = str(topic).strip()
        if topic in TOPIC_REGISTRY:
            answered.extend(
                _mark_single_topic(connection, mission_id, topic, transcript, turn_id)
            )

    return {"recorded_facts": recorded, "answered_topics": answered}


def _mark_single_topic(
    connection,
    mission_id: str,
    topic: str,
    transcript: str,
    turn_id: str | None,
) -> list[str]:
    now = utc_now_iso()
    summary = (transcript or "").strip()[:200] or "recorded by operator"
    row = connection.execute(
        "SELECT status FROM conversation_questions WHERE mission_id = ? AND topic = ?",
        (mission_id, topic),
    ).fetchone()
    if row is None:
        connection.execute(
            """
            INSERT INTO conversation_questions
            (id, mission_id, topic, status, answer_summary, source_turn_id, asked_at, updated_at)
            VALUES (?, ?, ?, 'answered', ?, ?, ?, ?)
            """,
            (str(uuid4()), mission_id, topic, summary, turn_id, now, now),
        )
    elif row["status"] != "answered":
        connection.execute(
            """
            UPDATE conversation_questions
            SET status = 'answered', answer_summary = ?, source_turn_id = ?, updated_at = ?
            WHERE mission_id = ? AND topic = ?
            """,
            (summary, turn_id, now, mission_id, topic),
        )
    return [topic]


def record_llm_memory_for_transcript(
    connection,
    mission_id: str,
    args: dict,
    transcript: str,
    turn_id: str | None = None,
) -> dict:
    """Wrapper used by the voice service; keeps transcript-based clamping."""
    clamped: list[dict] = []
    for entry in (args or {}).get("facts", []) or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key", "")).strip()
        value = str(entry.get("value", "")).strip()
        if not key or not value:
            continue
        provenance = resolve_provenance(
            str(entry.get("provenance", PROVENANCE_AI_INFERRED)),
            transcript=transcript,
            value=value,
            source="assistant",
        )
        clamped.append({"key": key, "value": value, "provenance": provenance})
    return record_llm_memory(
        connection,
        mission_id,
        {"facts": clamped, "answered_topics": (args or {}).get("answered_topics", [])},
        transcript,
        turn_id,
    )


__all__ = [
    "CLARITY_CLEAR",
    "CLARITY_UNCERTAIN",
    "LANGUAGE_EN",
    "LANGUAGE_HINGLISH",
    "LANGUAGE_HI",
    "LANGUAGE_UNKNOWN",
    "PROVENANCE_AI_INFERRED",
    "PROVENANCE_EVIDENCE_SUPPORTED",
    "PROVENANCE_LEGEND",
    "PROVENANCE_RANK",
    "PROVENANCE_UNKNOWN",
    "PROVENANCE_USER_STATED",
    "TOPIC_ORDER",
    "TOPIC_REGISTRY",
    "answered_summaries",
    "answered_topics",
    "assess_transcript_clarity",
    "build_memory_block",
    "detect_answered_topics",
    "detect_language",
    "evidence_supports_value",
    "extract_document_names",
    "extract_user_facts",
    "filter_duplicate_questions",
    "language_label",
    "language_matches",
    "load_facts",
    "load_questions",
    "mark_topics_answered",
    "merge_provenance",
    "next_missing_topics",
    "record_fact",
    "record_llm_memory",
    "record_llm_memory_for_transcript",
    "record_questions_asked",
    "resolve_provenance",
    "summarize_memory",
    "upsert_fact",
]
