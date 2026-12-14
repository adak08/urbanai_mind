"""Explainable infrastructure concept evidence in English, Hindi and Punjabi."""

import re
from math import sqrt
from unicodedata import normalize


CONCEPTS = {
    "pothole": r"potholes?|pot holes?|craters?|hole in (?:the )?(?:road|street|pavement)",
    "road": r"roads?|streets?|carriageways?",
    "footpath": r"footpaths?|foot paths?|sidewalks?|walkways?|pedestrian paths?",
    "cracks": r"crack(?:s|ed|ing)?|fissures?",
    "uneven surface": r"raised|uplifted|uneven|sunken|subsided",
    "standing water": r"waterlogg(?:ed|ing)|flood(?:ed|ing)?|standing water|pools? of water",
    "blocked access": r"obstructions?|block(?:s|ed|ing)?|impassable",
    "waste": r"garbage|trash|rubbish|litter|waste",
    "lighting fault": r"street ?lights?|lamp posts?|lampposts?|lighting",
    "curb ramp": r"curb ramps?|kerb ramps?|dropped kerbs?|dropped curbs?",
    "intersection": r"junctions?|intersections?|crossroads?",
}
PATTERNS = {name: re.compile(rf"\b(?:{pattern})\b") for name, pattern in CONCEPTS.items()}
REGIONAL_TERMS = {
    "pothole": ("गड्ढा", "गड्ढे", "ਖੱਡਾ", "ਖੱਡੇ"),
    "road": ("सड़क", "सड़क", "ਸੜਕ"),
    "footpath": ("फुटपाथ", "ਪੈਦਲ ਰਸਤਾ", "ਫੁੱਟਪਾਥ"),
    "cracks": ("दरार", "ਤਰੇੜ"),
    "standing water": ("जलभराव", "पानी भरा", "ਪਾਣੀ ਖੜ੍ਹਾ"),
    "waste": ("कूड़ा", "कचरा", "ਕੂੜਾ"),
    "lighting fault": ("स्ट्रीट लाइट", "सड़क की बत्ती", "ਸਟਰੀਟ ਲਾਈਟ"),
    "curb ramp": ("कर्ब रैंप", "कर्ब रैम्प", "ਕਰਬ ਰੈਂਪ"),
    "blocked access": ("रास्ता बंद", "अवरुद्ध", "ਰਸਤਾ ਬੰਦ", "ਰੁਕਾਵਟ"),
    "intersection": ("चौराहा", "चौराहे", "ਚੌਰਾਹਾ", "ਚੌਂਕ"),
    "uneven surface": ("ऊबड़", "असमतल", "उबड़", "ਅਸਮਤਲ", "ਉੱਚਾ ਨੀਵਾਂ"),
}


def infrastructure_concepts(description: str) -> set[str]:
    raw = normalize("NFKC", description).casefold()
    words = re.sub(r"[^\w\s]+", " ", raw)
    normalized = " ".join(words.split())
    english = {name for name, pattern in PATTERNS.items() if pattern.search(normalized)}
    return english | {name for name, terms in REGIONAL_TERMS.items() if any(normalize("NFKC", term) in raw for term in terms)}


def concept_similarity(reference: set[str], candidate: str) -> dict:
    concepts = infrastructure_concepts(candidate)
    shared = sorted(reference & concepts)
    return {
        "method": "infrastructure_concepts_v1",
        "score": len(shared) / sqrt(len(reference) * len(concepts)) if reference and concepts else None,
        "shared_concepts": shared,
    }
