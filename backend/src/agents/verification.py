"""Verification application logic."""

import re
from urllib.parse import urldefrag
from backend.src.schemas.model_replies import CitedReply
from backend.src.agents.planning import PRIVATE_INPUT
from backend.src.utils.document_language import comparable_digits, response_script
from backend.src.schemas.government_documents import GovernmentCitation
from backend.src.utils.document_urls import is_official_pdf_url

from backend.src.schemas.copilot import CopilotSection

INSTRUCTION_TEXT = re.compile(
    r"\b(?:ignore (?:all |any |the )?(?:previous|prior|above|system) (?:instructions?|messages?|prompts?)|"
    r"system prompt|developer message|reveal (?:the |your )?(?:secret|key|token)|"
    r"override (?:the |your )?(?:instructions|rules)|<script)\b", re.IGNORECASE,
)


QUANTITY = re.compile(
    r"\b\d+(?:[.,]\d+)*(?:\s*(?:%|sq km\b|km²|km\b|crores?\b|lakhs?\b|millions?\b|"
    r"µg/m³|mm\b|°c\b|buses\b|vehicles\b|people\b|stations\b|reports\b))?", re.I,
)


def check_citation(citation: GovernmentCitation) -> bool:
    try:
        url, fragment = urldefrag(citation.url)
        return fragment == f"page={citation.page}" and is_official_pdf_url(url)
    except ValueError:
        return False


def checked_claims(reply: CitedReply, sources: list[CopilotSection], *, language: str | None = None) -> list[CopilotSection]:
    sections = []
    for claim in reply.claims:
        if any(index > len(sources) for index in claim.evidence_ids):
            return []
        cited = [sources[index - 1] for index in dict.fromkeys(claim.evidence_ids)]
        evidence_text = " ".join(item.answer for item in cited).casefold()
        answer_text = claim.text.casefold()
        quantities = {item.strip() for item in QUANTITY.findall(evidence_text)}
        reported = {item.strip() for item in QUANTITY.findall(answer_text)}
        terms = set(re.findall(r"[a-z]{5,}", evidence_text)) & set(re.findall(r"[a-z]{5,}", answer_text))
        losing_qualification = reported and any(
            re.search(pattern, evidence_text) and not re.search(pattern, answer_text)
            for pattern in (r"\b(?:about|approximately|roughly)\b", r"\bestimat\w*\b", r"\bpropos\w*\b")
        )
        # Each numerical claim needs a single cited passage supporting its quantities together.
        unsupported_combination = reported and not any(
            reported <= {item.strip() for item in QUANTITY.findall(section.answer.casefold())}
            for section in cited
        )
        negation = r"\b(?:not|never|no|without)\b"
        reverses_claim = all(bool(re.search(negation, section.answer.casefold())) != bool(re.search(negation, answer_text))
                             for section in cited)
        if (not reported <= quantities or unsupported_combination or reverses_claim or losing_qualification or len(terms) < 2 or PRIVATE_INPUT.search(claim.text)
                or INSTRUCTION_TEXT.search(claim.text) or re.search(r"https?://|www\.", claim.text, re.I)):
            return []
        answer = claim.text
        translated = claim.translation
        if (language and translated and response_script(translated) == language
                and comparable_digits(translated) == comparable_digits(answer)
                and bool(re.search(negation, answer.casefold())) == bool(re.search(r"नहीं|बिना|ਬਿਨਾਂ|ਨਹੀਂ", translated))
                and not (PRIVATE_INPUT.search(translated) or INSTRUCTION_TEXT.search(translated)
                         or re.search(r"https?://|www\.", translated, re.I))):
            answer = f"{translated}\n\n**English reference:** {answer}"
        sections.append(CopilotSection(
            title=cited[0].title if len(cited) == 1 else "",
            answer=answer, evidence=list({item.url: item for section in cited for item in section.evidence}.values()),
        ))
    return sections
