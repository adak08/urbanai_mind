"""Controlled lexical expansion for reviewed Hindi, Punjabi and English document topics."""

import re
from unicodedata import decimal, normalize


def response_script(text: str) -> str | None:
    hindi = sum(character.isalpha() and "\u0900" <= character <= "\u097f" for character in text)
    punjabi = sum(character.isalpha() and "\u0a00" <= character <= "\u0a7f" for character in text)
    return "Hindi" if hindi > punjabi else "Punjabi" if punjabi > hindi else None


def comparable_digits(text: str) -> list[str]:
    ascii_digits = "".join(str(decimal(character)) if character.isdecimal() else character for character in text)
    return sorted(re.findall(r"[0-9]+(?:[.,][0-9]+)*", ascii_digits))


DOCUMENT_ALIASES = (
    (r"पर्यावरण (?:रिपोर्ट|प्रतिवेदन)|ਵਾਤਾਵਰਣ ਰਿਪੋਰਟ", "environment report"),
    (r"मास्टर प्लान|ਮਾਸਟਰ ਪਲਾਨ", "master plan"),
    (r"भूमि उपयोग|ज़मीन का उपयोग|ਜ਼ਮੀਨ ਦੀ ਵਰਤੋਂ|ਭੂਮੀ ਵਰਤੋਂ", "land use"),
    (r"आवासीय क्षेत्र|ਰਿਹਾਇਸ਼ੀ ਖੇਤਰ", "residential area"),
    (r"ठोस कचरा|ਠੋਸ ਕੂੜਾ", "solid waste"),
    (r"जल गुणवत्ता|पानी की गुणवत्ता|ਪਾਣੀ ਦੀ ਗੁਣਵੱਤਾ", "water quality"),
    (r"वर्षा जल|ਮੀਂਹ ਦਾ ਪਾਣੀ", "stormwater"),
    (r"साइकिल ट्रैक|ਸਾਈਕਲ ਟਰੈਕ", "cycling tracks"),
)


def multilingual_document_terms(question: str) -> str | None:
    value = normalize("NFC", question)
    if not any(re.search(pattern, value) for pattern, _ in DOCUMENT_ALIASES[:2]):
        return None
    topics = [english for pattern, english in DOCUMENT_ALIASES[2:] if re.search(pattern, value)]
    if not topics or re.search(r"\d|कितन|कब|कहाँ|नहीं|कौन|ਕੀਮਤ|ਕਿੰਨ|ਕਦੋਂ|ਕਿੱਥੇ|ਨਹੀਂ|ਕਿਹੜ", value):
        return None
    return " ".join(topics)


FINANCIAL_YEAR = re.compile(r"\b(20\d{2})\s*[-–/]\s*(?:20)?(\d{2})\b")


def requested_financial_year(question: str) -> str | None:
    matches = {(start, end) for start, end in FINANCIAL_YEAR.findall(question)
               if (int(start) + 1) % 100 == int(end)}
    return "-".join(next(iter(matches))) if len(matches) == 1 else None


def without_fiscal_year(question: str) -> str:
    return FINANCIAL_YEAR.sub(" ", question)


def expand_hindi_document_question(question: str) -> str:
    value = normalize("NFC", question)
    if "मास्टर प्लान" in value and ("क्षेत्रफल" in value or ("कितना" in value and "क्षेत्र" in value)):
        return value + " master plan covers area"
    if "बजट" in value and any(item in value for item in ("नई बस", "नयी बस", "नई बसें")):
        return value + " budget provides new buses"
    if ("साइकिल ट्रैक" in value or "साइकिल मार्ग" in value) and any(
        item in value for item in ("हरित क्षेत्र", "हरे-भरे क्षेत्र", "हरित स्थान")
    ):
        return value + " environment report green spaces cycling tracks"
    return value


def translated_lexical_terms(question: str) -> str | None:
    expanded = expand_hindi_document_question(question)
    original = normalize("NFC", question)
    if any(word in original for word in ("लागत", "कीमत", "कितनी बस", "कितने पैसे", "बिजली की बस", "इलेक्ट्रिक बस",
                                         "ਕੀਮਤ", "ਲਾਗਤ", "ਕਿੰਨੀਆਂ ਬੱਸ", "ਇਲੈਕਟ੍ਰਿਕ ਬੱਸ")):
        return None
    if any(word in original for word in ("सौर शहर", "सोलर सिटी", "ਸੂਰਜੀ ਸ਼ਹਿਰ", "ਸੋਲਰ ਸਿਟੀ")) and any(
        word in original for word in ("बजट", "ਬਜਟ")
    ):
        return "model solar city"
    if any(word in original for word in ("शिवालिक", "ਸ਼ਿਵਾਲਿਕ")) and any(
        word in original for word in ("तलहटी", "पहाड़ियों", "ਪਹਾੜੀਆਂ")
    ):
        return "Shivalik foothills"
    if expanded == original:
        if "ਮਾਸਟਰ ਪਲਾਨ" in original and any(item in original for item in ("ਖੇਤਰਫਲ", "ਕਿੰਨਾ ਖੇਤਰ")):
            return "master plan covers area"
        if "ਬਜਟ" in original and any(item in original for item in ("ਨਵੀਆਂ ਬੱਸਾਂ", "ਨਵੀਂ ਬੱਸ")):
            return "new buses"
        if "ਸਾਈਕਲ" in original and any(item in original for item in ("ਹਰੇ ਖੇਤਰ", "ਹਰੀਆਂ ਥਾਵਾਂ")):
            return "green spaces cycling tracks"
        return None
    terms = expanded[len(original):].strip()
    return {
        "master plan covers area": "master plan covers area",
        "budget provides new buses": "new buses",
        "environment report green spaces cycling tracks": "green spaces cycling tracks",
    }[terms]


def document_lexical_terms(question: str) -> str | None:
    if translated := translated_lexical_terms(question):
        return translated
    if regional := multilingual_document_terms(question):
        return regional
    value = normalize("NFC", question).casefold()
    if ("budget" in value and re.search(r"\b(?:replac(?:e|es|ed|ement|ing)|buy|buying|purchas(?:e|ing)|procure|procurement)\b", value)
            and re.search(r"\b(?:bus|buses)\b", value)
            and not re.search(r"\b(?:cost|how much|amount|allocation|figures?|price|number|how many|electric|ev|"
                              r"diesel|routes?|installed|delivered|in service)\b", value)):
        return "new buses replacement"
    return None
