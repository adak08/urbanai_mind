"""Reviewed public planning topics and bounded Chandigarh investigation routing."""

import re
from typing import Literal, NamedTuple


Investigation = Literal["environment", "accessibility", "infrastructure", "budget_comparison", "city_conditions"]


class ReviewedFinding(NamedTuple):
    heading: str
    source: str
    page: int
    keywords: str
    summary: str


ENVIRONMENT = (
    ReviewedFinding("Air pollution", "environment-2021-part-2", 29, "vehicular emissions road dust",
                    "The environment report identifies vehicles and road dust among possible sources of local air pollution."),
    ReviewedFinding("Water quality", "environment-2021-part-3", 39, "sukhna attawa untreated sewage",
                    "The report found elevated biochemical oxygen demand in Sukhna and Attawa choes. It describes untreated sewage as a possible contributor."),
    ReviewedFinding("Stormwater", "environment-2021-part-5", 28, "storm water drainage increased load",
                    "The report describes insufficient stormwater drainage capacity for increased runoff and links waterlogging with water-quality risk."),
)
ACCESSIBILITY = (
    ReviewedFinding("Street design context", "environment-statistical-handbook-2021", 13, "cycle tracks green spaces",
                    "The handbook describes V-8 cycle tracks through green spaces. It does not establish present footpath accessibility."),
)
INFRASTRUCTURE = (
    ReviewedFinding("Road and transport", "budget-2026-27-demand-53", 3, "new buses replacement",
                    "The 2026–27 budget provides for new and replacement buses and bus-stand upgrades."),
    ReviewedFinding("Urban works", "budget-2026-27-demand-53", 3, "urban roads storm water drainage",
                    "The urban-development provision includes urban roads and stormwater drainage."),
    ReviewedFinding("Environmental policy context", "environment-2021-part-1", 4, "green spaces cycling tracks",
                    "The environment report discusses green spaces, cycling tracks, and renewable energy as local initiatives."),
)
COMPARISON = (
    ReviewedFinding("2025–26 road and transport", "budget-2025-26-demand-53", 3, "new buses replacement",
                    "This year's transport provision includes new and replacement buses and bus-stand upgrades."),
    INFRASTRUCTURE[0],
)

FINDINGS: dict[Investigation, tuple[ReviewedFinding, ...]] = {
    "environment": ENVIRONMENT, "accessibility": ACCESSIBILITY,
    "infrastructure": INFRASTRUCTURE, "budget_comparison": COMPARISON,
    "city_conditions": (*ENVIRONMENT, *ACCESSIBILITY, *INFRASTRUCTURE[:2]),
}
REVIEWED_VERSIONS = {
    "environment-2021-part-1": "f2282410b01329447b0f37c864b1824864c2e6d2861fba2577ecb0440969bbd3",
    "environment-2021-part-2": "005b202b92e00bf60bb845494b23c17c2e5d0b8cae49713a9c83aad3a86c3698",
    "environment-2021-part-3": "79d4082f7434153dbb7be0a8ff51798f9a2668ee1fdf687c0978f747881f8806",
    "environment-2021-part-5": "02a57d52d5e20548dbdf9c49141d3cf6206f334b111ccd5ba5000628135e8cf1",
    "environment-statistical-handbook-2021": "0a7f5ae597bed2f3eac0cb65c978904bdfc716e92f725cd0917d8e8e3ef62af9",
    "budget-2025-26-demand-53": "a9382e9c28740be49c394bf2bfcccfc0b093736f3c6e9c5bc24513daeb6af71a",
    "budget-2026-27-demand-53": "ad9a35e5b8ed254fcccddf23e3547510246c9300032461f621af1684d8088079",
}

PROFILE = re.compile(
    r"\b(?:what (?:can|do) you (?:do|know|access)(?=[?.!]*$)|what(?:'s| is) (?:urbanmind(?: ai)?|this copilot)|"
    r"tell me about urbanmind(?: ai)?|how does urbanmind(?: ai)? work|(?:your|urbanmind(?: ai)?'s) "
    r"(?:data sources|datasets|tools|limitations|capabilities)|what (?:data|datasets|sources|tools) (?:are available|do you use|do you have))\b"
)
LOCAL = re.compile(r"\b(?:chandigarh|our city|this city|the pilot|chandigar[ah]+)\b")
ENVIRONMENT_QUESTION = re.compile(r"\b(?:environment(?:al)?|ecological)\s+(?:issues?|problems?|challenges?|risks?|concerns?)\b")
ACCESS_QUESTION = re.compile(r"\b(?:accessibility|accessible|walkability|footpaths?|sidewalks?|curb ramps?)\b")
PRIORITY_QUESTION = re.compile(r"\b(?:infrastructure|transport(?:ation)?|urban development|government|city)\b.*"
                               r"\b(?:priorities|priority|investment|issues? and solutions?)\b")
SOLUTIONS = re.compile(r"\b(?:solutions?|recommendations?|what can be done|how (?:can|could) (?:we|it|chandigarh) improve)\b")
UNSUPPORTED_HISTORIC = re.compile(r"\b(?:in (?:19|20)\d{2}|between (?:19|20)\d{2}|last (?:\d+ )?(?:days|months|years))\b")


def investigation_for(question: str, has_cell: bool = False) -> Investigation | None:
    if ("budget" in question and re.search(r"\bcompar", question) and
            re.search(r"\b2025[-–](?:20)?26\b", question) and re.search(r"\b2026[-–](?:20)?27\b", question)
            and re.search(r"\b(?:bus|buses|transport)\b", question)):
        return "budget_comparison"
    if UNSUPPORTED_HISTORIC.search(question):
        return None
    if LOCAL.search(question) and re.search(r"\b(?:investigate|analy[sz]e|issues?|problems?|priorities|solutions?)\b", question):
        environmental = re.search(r"\b(?:environment\w*|air pollution|water quality|stormwater)\b", question)
        infrastructure = re.search(r"\b(?:infrastructure|transport\w*|government priorities)\b", question)
        if sum(bool(topic) for topic in (environmental, infrastructure, ACCESS_QUESTION.search(question))) == 3:
            return "city_conditions"
    if ACCESS_QUESTION.search(question) and (has_cell or LOCAL.search(question) or "accessibility" in question):
        if not re.search(r"\b(?:detect|my reports?|priority queue|construct|assign|simulate|todays?)\b", question):
            return "accessibility"
    if not LOCAL.search(question):
        return None
    if ENVIRONMENT_QUESTION.search(question):
        return "environment"
    if PRIORITY_QUESTION.search(question) and not re.search(r"\b(?:inspection|verified incidents?|draft|queue)\b", question):
        return "infrastructure"
    return None


NEXT_STEPS = {
    "Air pollution": "Review station coverage and compare like-for-like periods before choosing a monitoring or emissions study.",
    "Water quality": "Check recent upstream and downstream samples and verify any suspected discharge in the field.",
    "Stormwater": "Inspect known waterlogging sites and drainage inlets before prioritizing repairs.",
    "Street design context": "Field-check curb ramps, surface continuity, and obstacles on the routes people need to use.",
    "Road and transport": "Compare the budget provision with procurement and service records before assessing delivery.",
    "Urban works": "Use verified location and condition evidence to rank drainage and road inspections.",
}
