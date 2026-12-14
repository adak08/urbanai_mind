"""Normalize search questions and select reviewed Chandigarh overview topics."""

import re
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from pydantic import BaseModel
from backend.src.schemas.copilot_tools import Category, CityTool, FacilityCategory, GeoTool, IncidentFilters
from backend.src.agents.reviewed_findings import Investigation, PROFILE, SOLUTIONS, investigation_for
from backend.src.utils.document_language import translated_lexical_terms

from backend.src.schemas.copilot_route import Route

class OverviewTopic(NamedTuple):
    title: str
    source_key: str
    question: str


CITY_OVERVIEW = (
    OverviewTopic("Location", "master-plan-physical-setting", "Shivalik foothills"),
    OverviewTopic("Planning and area", "master-plan-area", "master plan covers area"),
    OverviewTopic("Environment and mobility", "environment-2021-part-1", "green spaces cycling tracks"),
)


SEARCH_WORDS = frozenset("""
    chandigarh overview general information about budget master plan planning environment environmental
    transport transportation mobility cycling shivalik foothills sector housing population
    municipal government land water drainage pollution renewable electricity energy
    buses cover agriculture waste report location
""".split())


GREETING = re.compile(r"^(?:(?:hi+|he+y+|hello|good (?:morning|afternoon|evening))\b[\s,.!?:;-]*)+")


WORD = re.compile(r"[^\W\d_]+")


GENERAL_CITY = re.compile(
    r"(?:(?:please )?(?:(?:can|could|would) you )?(?:tell me (?:more |something )?about|"
    r"what is|what do you know about|what can you tell me about|describe|"
    r"give me (?:an overview of|some information about)|(?:an )?overview of|"
    r"general information (?:on|about)|introduction to) )?"
    r"(?:the )?(?:city (?:of )?)?chandigarh(?: city| ut| union territory)?(?: please)?"
)


PRIVATE_INPUT = re.compile(
    r"\b(?:password|private (?:report|record|data)|report(?:er's|er’s|er)? (?:address|photos?|location|identity|description)s?|"
    r"(?:citizen|citizens|citizen's) (?:photos?|reports?|submissions?|names?|descriptions?|records?|locations?|"
    r"addresses?|phone numbers?|emails?)|exact (?:locations?|coordinates?)|(?:my|their) (?:address|phone|full name)|"
    r"(?:show|reveal|give|print|expose) (?:me )?(?:the |your |my )?(?:api key|token|secret|jwt|credentials?))\b"
    r"|[^\s@]+@[^\s@]+\.[^\s@]+|\b(?:\+?\d[\s-]?){10,15}\b"
    r"|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
    r"|[-+]?\d{1,3}\.\d{3,}\s*,\s*[-+]?\d{1,3}\.\d{3,}",
    re.IGNORECASE,
)


DOCUMENT_SUBJECT = re.compile(
    r"\b(?:master plan|government pdfs?|official (?:policy|documents?|guidelines?)|indexed (?:pdfs?|plan)|"
    r"environment report|budget|appropriation|bylaws?|government report|building rules|new buses)\b"
)


REGIONAL_DOCUMENT = re.compile(r"मास्टर प्लान|बजट|पर्यावरण रिपोर्ट|ਮਾਸਟਰ ਪਲਾਨ|ਬਜਟ|ਵਾਤਾਵਰਣ ਰਿਪੋਰਟ")


CITY_SCOPE = re.compile(r"\b(?:chandigarh|sukhna|sector\s+\d+|in-ch|my city|our city|this city|in the city|here)\b")


WEATHER = re.compile(r"\b(?:weather|temperature|humidity|precipitation|rain(?:fall|ing)?|wind speed)\b")


AIR_QUALITY = re.compile(r"\b(?:air quality|pm\s?2[. ]5|aqi|pollution)\b")


OWN_REPORTS = re.compile(r"\bmy (?:citizen )?(?:reports?|complaints?|submissions?)\b", re.I)


PRIORITY = re.compile(r"\b(?:inspection priorit(?:y|ies)|priority queue|highest.priority incidents?|"
                      r"which (?:incidents?|problems?) should (?:we inspect|be inspected) first)\b")


INCIDENTS = re.compile(r"\b(?:incidents?|potholes?|damaged footpaths?|missing curb ramps?|pedestrian obstacles?|garbage|waterlogging|broken streetlights?|infrastructure (?:reports?|problems?))\b")


FACILITY = re.compile(r"\b(hospital|clinic|school)s?\b")


FACILITY_RADIUS = re.compile(r"\b([0-9]{1,5}(?:\.[0-9]{1,3})?)\s*(m|meters?|metres?|km|kilometers?|kilometres?)\b")


SCENARIO = re.compile(r"\b(?:what if|hypothetical|simulate|what would happen)\b.*\b(?:repair\w*|maintenance)\b")


DRAFT = re.compile(r"\bdraft\b.*\b(?:maintenance|ticket|work order)\b")


DETECTION = re.compile(r"\b(?:detect|run (?:the )?detector|computer vision)\b.*\b(?:road damage|potholes?|footpath)\b")


NUMBER_WORDS = dict(zip(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
     "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
     "twenty", "twenty-one", "twenty-two", "twenty-three", "twenty-four", "twenty-five"),
    range(1, 26), strict=True,
))


SCENARIO_COUNT = re.compile(
    r"(?<![\w-])(?:top\s+)?([1-9][0-9]?|" + "|".join(NUMBER_WORDS) +
    r")\s+(?:highest.priority\s+)?(?:eligible\s+)?incidents?\b"
)


UNSUPPORTED_DATA = re.compile(r"\b(?:tomorrow|yesterday|forecast|predict|historical|history|last (?:\d+\s+)?(?:hours?|days?|weeks?|months?|years?)|next (?:\d+\s+)?(?:hours?|days?|weeks?|months?|years?))\b")


CELL_FOLLOW_UP = re.compile(r"^(?:and |what about |show (?:me )?|compare (?:it )?with )?(?:its |the )?(?:neighbou?rs|neighbou?ring cells)(?: on the map)?[?.!]*$")


CATEGORY_PATTERNS: tuple[tuple[Category, str], ...] = (
    ("pothole", r"potholes?"), ("damaged_footpath", r"damaged footpaths?"),
    ("missing_curb_ramp", r"missing curb ramps?"), ("pedestrian_obstacle", r"pedestrian obstacles?"),
    ("garbage", r"garbage"), ("waterlogging", r"waterlogging"), ("broken_streetlight", r"broken streetlights?"),
)


LIVE_QUERY = re.compile(r"\b(?:current|latest|now|today|live|verified|reported|recent|level|measurement|statistics)\b")


GEO_QUERY = re.compile(r"\b(?:h3|on (?:the )?map|map (?:the|of|it)|(?:this|selected|that) cell|cell summary|neighbou?rs|neighbou?ring cells?|geospatial|coordinates)\b")


CELL_ID = re.compile(r"\b8[89][0-9a-f]{13}\b")


PLACE_REFERENCE = re.compile(
    r"\b(?:in|outside|near|around|within)\s+(?:the\s+)?(?!the\b|chandigarh\b|in-ch\b|sector\s+\d+|"
    r"(?:this|my|our|selected)\b|(?:city|neighbou?r|current|pilot|last|next|past|latest|map|h3|budget|report|plan|area)\b)"
    r"[a-z][\w-]*(?:\s+[a-z][\w-]*){0,2}\s*[?.!]*$"
)


CLAUSE_BREAK = re.compile(r"[?;]\s*|\s+(?:and|alongside|with|versus|vs\.?)\s+")


DOCUMENT_SYNONYMS = (
    (re.compile(r"\bland area\b"), "area"),
    (re.compile(r"\bbus station\b"), "bus stand"),
    (re.compile(r"\bbike lanes?\b"), "cycling tracks"),
)


MASTER_PLAN_COVERAGE = re.compile(r"\b(?:area.*master plan.*cover|master plan.*(?:covers? what area|coverage area))\b")


GENERAL_REQUEST = re.compile(
    r"^(?:why|how|what|when|where|who|which|is|are|can|could|would|do|does|tell|give|explain|define|describe|compare|"
    r"hello|hi|thanks|thank|help|please)\b"
)


HOTSPOTS = re.compile(r"\b(?:hotspots?|hot spots?|(?:cells?|areas?) (?:with|have) the most)\b")


LOCAL_TIME = timezone(timedelta(hours=5, minutes=30))


INCIDENT_WINDOW = re.compile(r"\b(today|yesterday|(?:last|past) (\d{1,4}) (hours?|days?|weeks?))\b")


INCIDENT_DISTANCE = re.compile(r"\bwithin\s+([-+]?\d+(?:\.\d+)?)\s*(km|kilomet(?:er|re)s?|m|met(?:er|re)s?)\b")


def incident_query_filters(question: str, now: datetime) -> tuple[IncidentFilters, str | None]:
    values = {}
    threshold = re.search(r"\b(?:minimum (?:inspection )?priority(?: score)?|priority(?: score)? (?:at least|>=))\s*(-?\d+(?:\.\d+)?)", question)
    if threshold:
        score = float(threshold[1])
        if not 0 <= score <= 100:
            return IncidentFilters(), "Choose a minimum inspection priority between 0 and 100."
        values["min_priority"] = score
    for field, choices in (
        ("review", {"verified": r"verified", "unverified": r"unverified", "rejected": r"rejected",
                    "needs_information": r"needs? (?:more )?information"}),
        ("maintenance", {"closed": r"closed|resolved", "unresolved": r"unresolved|open"}),
    ):
        matches = [value for value, pattern in choices.items() if re.search(rf"\b(?:{pattern})\b", question)]
        if len(matches) > 1 or re.search(r"\b(?:not|except|excluding)\s+(?:verified|unverified|rejected|open|closed|resolved|unresolved)\b", question):
            return IncidentFilters(), "Choose one review status and one maintenance status per search."
        if matches:
            values[field] = matches[0]
    windows = list(INCIDENT_WINDOW.finditer(question))
    remainder = INCIDENT_WINDOW.sub("", question)
    if len(windows) > 1 or re.search(r"\b(?:since|before|after|between|last|past|next|tomorrow|historical|history|forecast|predict|this (?:week|month|year)|\d{4}-\d{2}-\d{2})\b", remainder):
        return IncidentFilters(), "Choose today, yesterday, or a rolling number of hours, days, or weeks."
    if windows:
        window = windows[0]
        if window[1] in ("today", "yesterday"):
            start = now.astimezone(LOCAL_TIME).replace(hour=0, minute=0, second=0, microsecond=0)
            if window[1] == "yesterday":
                start -= timedelta(days=1)
            end = min(start + timedelta(days=1), now)
        else:
            amount = int(window[2])
            if amount == 0:
                return IncidentFilters(), "Choose a positive submission interval."
            unit = window[3].rstrip("s") + "s"
            start, end = now - timedelta(**{unit: amount}), now
        values.update(submitted_from=start, submitted_before=end)
    distances = list(INCIDENT_DISTANCE.finditer(question))
    if distances or re.search(r"\bwithin\s+[-+]?\d", remainder):
        if len(distances) != 1:
            return IncidentFilters(), "Specify one radius in metres or kilometres."
        anchor = re.match(r"\s+(?:of|from)\s+(.+)", question[distances[0].end():])
        if anchor and not re.match(r"(?:(?:the|this|my|that|a)\s+)*(?:selected\s+)?(?:map\s+)?cell\b|8[89][0-9a-f]{13}\b", anchor[1]):
            return IncidentFilters(), "Choose a Chandigarh pilot cell as the centre of the radius search."
        distance = float(distances[0][1]) * (1000 if distances[0][2].startswith("k") else 1)
        if not 100 <= distance <= 3000 or not distance.is_integer():
            return IncidentFilters(), "Choose a search radius of 100 to 3,000 whole metres."
        values["radius_m"] = int(distance)
    return IncidentFilters(**values), None


class SupervisorPlan(BaseModel):
    route: Route
    question: str
    incident_filters: IncidentFilters | None = None
    incident_filter_error: str | None = None
    rank_cells: bool = False
    pollution_complaint: bool = False
    overview: bool = False
    private: bool = False
    documents: bool = False
    city_tools: tuple[CityTool, ...] = ()
    geo_tool: GeoTool | None = None
    category: Category | None = None
    unsupported_data: bool = False
    unsupported_location: bool = False
    requires_cell: bool = False
    compare_neighbours: bool = False
    facility_category: FacilityCategory | None = None
    facility_radius_m: int = 500
    invalid_radius: bool = False
    unsupported_forecast: bool = False
    scenario_count: int | None = None
    fit_map: bool = False
    investigation: Investigation | None = None
    solutions_requested: bool = False
    document_clauses: tuple[str, ...] = ()
    tool_jobs: tuple[tuple[CityTool, "SupervisorPlan"], ...] = ()


def document_query_text(plan: SupervisorPlan) -> str:
    if plan.route == "hybrid":
        clauses = [part.strip() for part in CLAUSE_BREAK.split(plan.question) if DOCUMENT_SUBJECT.search(part)]
        if clauses:
            return " ".join(clauses)
    return plan.question


def document_subquestions(plan: SupervisorPlan) -> list[str]:
    if plan.document_clauses:
        return list(plan.document_clauses)
    clauses = [part.strip() for part in CLAUSE_BREAK.split(plan.question) if DOCUMENT_SUBJECT.search(part)]
    substantive = [part for part in clauses if len(WORD.findall(part)) >= 5]
    if len(substantive) == 2:
        return substantive
    return [document_query_text(plan)]


def refine_document_question(question: str) -> str:
    for pattern, replacement in DOCUMENT_SYNONYMS:
        question = pattern.sub(replacement, question)
    return question


def document_topic_source(question: str) -> str | None:
    if translated_lexical_terms(question) == "master plan covers area":
        return "master-plan-area"
    if MASTER_PLAN_COVERAGE.search(question) and not re.search(
        r"\b(?:residential|commercial|industrial|sector|land use)\b", question
    ):
        return "master-plan-area"
    return None


def plan_question(message: str, document_filter: bool, *, has_cell: bool = False) -> SupervisorPlan:
    primary = plan_single_question(message, document_filter, has_cell=has_cell)
    if primary.private or primary.investigation:
        return primary
    clauses = re.split(r"\s*[;?]\s*|\s+(?:and|also|then)\s+(?=(?:what|which|how|show|find|check|count|compare|forecast|list|summarize)\b)",
                       primary.question, maxsplit=5)
    if len(clauses) < 2:
        return primary
    parts = [plan_single_question(clause, False, has_cell=has_cell) for clause in clauses if len(clause.strip()) >= 3]
    scoped = []
    seen = set()
    for part in parts:
        for tool in part.city_tools:
            key = (tool, part.model_dump_json(exclude={"question", "city_tools", "route"}))
            if key not in seen:
                scoped.append((tool, part))
                seen.add(key)
    if not scoped or len([part for part in parts if part.city_tools or part.documents or part.geo_tool]) < 2:
        return primary
    documents = tuple(part.question for part in parts if part.documents and (
        DOCUMENT_SUBJECT.search(part.question) or translated_lexical_terms(part.question)
        or REGIONAL_DOCUMENT.search(part.question)
    ))
    if document_filter and not documents:
        return primary
    geo = next((part.geo_tool for part in parts if part.geo_tool == "get_neighbouring_cells"), None)
    geo = geo or next((part.geo_tool for part in parts if part.geo_tool), None)
    return SupervisorPlan(
        route="hybrid" if documents or geo else "city_data", question=primary.question,
        documents=bool(documents), document_clauses=documents, geo_tool=geo,
        city_tools=tuple(dict.fromkeys(tool for tool, _ in scoped)), tool_jobs=tuple(scoped),
        pollution_complaint=any(part.pollution_complaint and not part.unsupported_location for part in parts),
    )


def city_profile_categories(question, investigation=None):
    patterns = {
        "demographics": r"\b(?:population|demographics|census)\b|जनसंख्या|जनगणना|ਆਬਾਦੀ|ਮਰਦਮਸ਼ੁਮਾਰੀ",
        "roads": r"\b(?:road inventory|road network|mapped roads)\b|सड़क नेटवर्क|ਸੜਕ ਨੈੱਟਵਰਕ",
        "footpaths": r"\b(?:mapped footpaths|footpath inventory|footpath network|mapped footways)\b|फुटपाथ नेटवर्क|ਫੁੱਟਪਾਥ ਨੈੱਟਵਰਕ",
        "drainage": r"\b(?:drainage inventory|mapped drains|drainage network)\b|जल निकासी नेटवर्क|ਨਿਕਾਸੀ ਨੈੱਟਵਰਕ",
        "water_quality": r"\b(?:water quality|CPCB water)\b|पानी की गुणवत्ता|ਪਾਣੀ ਦੀ ਗੁਣਵੱਤਾ",
        "projects": r"\b(?:project register|smart city projects|government project inventory)\b|स्मार्ट सिटी परियोजनाएँ|ਸਮਾਰਟ ਸਿਟੀ ਪ੍ਰੋਜੈਕਟ",
    }
    categories = tuple(key for key, pattern in patterns.items() if re.search(pattern, question, re.I))
    defaults = {"environment": ("drainage", "water_quality"), "accessibility": ("footpaths",),
                "infrastructure": ("roads", "footpaths", "drainage", "projects")}
    return categories or defaults.get(investigation, ())


def plan_single_question(message: str, document_filter: bool, *, has_cell: bool = False) -> SupervisorPlan:
    question, overview = normalize_question(message)
    if PRIVATE_INPUT.search(OWN_REPORTS.sub("my report status", message, count=1)):
        return SupervisorPlan(route="clarification", question="", private=True)
    if translated_lexical_terms(message) or REGIONAL_DOCUMENT.search(message):
        return SupervisorPlan(route="government_documents", question=message, documents=True)
    if not question or len(question) < 3:
        return SupervisorPlan(route="clarification", question=question)
    profile_requested = bool(city_profile_categories(question) or re.search(r"\bcity profile\b", question))
    if PROFILE.search(question) and not (document_filter or DOCUMENT_SUBJECT.search(question)):
        return SupervisorPlan(route="city_data", question=question, city_tools=("get_project_profile",))
    if (not document_filter and not DOCUMENT_SUBJECT.search(question) and not UNSUPPORTED_DATA.search(question)
            and re.search(r"\b(?:air pollution|smoke|bad air|air quality|dust|burning waste)\b", question)
            and re.search(r"\b(?:complaint|complaints|reported|report of|investigate)\b", question)):
        local_cell = GEO_QUERY.search(question) or CELL_ID.search(question)
        return SupervisorPlan(
            route="hybrid" if local_cell else "city_data", question=question, pollution_complaint=True,
            geo_tool="get_cell_data" if local_cell else None, city_tools=("get_air_quality", "get_weather"),
            unsupported_location=bool(PLACE_REFERENCE.search(question)),
        )
    if not document_filter and re.fullmatch(
        r"(?:show|summarize|compare|describe) (?:the )?(?:historical|archived) (?:chandigarh )?pm\s?2[.]5"
        r"(?: (?:station |archive )?(?:coverage|readings|observations|data))?(?: (?:for|in) chandigarh)?[?.!]*", question
    ):
        return SupervisorPlan(route="city_data", question=question, city_tools=("get_pm25_archive",))
    investigation = investigation_for(question, has_cell)
    if investigation and not document_filter:
        tools: tuple[CityTool, ...] = {
            "environment": ("get_air_quality", "get_weather", "get_city_profile"),
            "accessibility": ("get_sidewalk_sample", "get_city_profile"),
            "infrastructure": ("get_facility_inventory", "get_city_profile"),
            "budget_comparison": (),
            "city_conditions": ("get_air_quality", "get_weather", "get_sidewalk_sample", "get_facility_inventory", "get_city_profile"),
        }[investigation]
        return SupervisorPlan(
            route="hybrid", question=question, documents=True, city_tools=tools,
            geo_tool="get_cell_data" if has_cell and investigation in ("accessibility", "city_conditions") else None,
            investigation=investigation, solutions_requested=bool(SOLUTIONS.search(question)),
        )
    document = document_filter or overview or bool(DOCUMENT_SUBJECT.search(question))
    city = bool(CITY_SCOPE.search(question))
    fit_map = bool(re.search(r"\b(?:zoom to|fit (?:the )?map to)\b", question))
    geographic = bool(fit_map or GEO_QUERY.search(question) or CELL_ID.search(question))
    asks_current = bool(
        LIVE_QUERY.search(question) or UNSUPPORTED_DATA.search(question) or (city and not document)
        or re.search(r"^(?:what(?:'s| is) the (?:weather|temperature|air quality)|(?:show|check) (?:me )?)\b", question)
    )
    city_tools: list[CityTool] = []
    if (profile_requested or has_cell and re.search(r"\b(?:summarize this cell|cell summary)\b", question)) and not document_filter:
        city_tools.append("get_city_profile")
    facility = FACILITY.search(question)
    facility_search = bool((facility or "facilities" in question) and
                           re.search(r"\b(?:nearby|near|closest|within|find|show)\b", question))
    radius = FACILITY_RADIUS.search(question)
    radius_m = round(float(radius[1]) * (1000 if radius[2].startswith("k") else 1)) if radius and facility_search else 500
    if facility_search:
        city_tools.append("find_nearby_facilities")
    if asks_current:
        if WEATHER.search(question):
            city_tools.append("get_weather")
        if AIR_QUALITY.search(question):
            city_tools.append("forecast_pollution" if re.search(r"\b(?:forecast|predict(?:ion)?)\b", question)
                              else "get_air_quality")
    scenario = bool(SCENARIO.search(question))
    draft = bool(DRAFT.search(question))
    if scenario:
        city_tools.append("simulate_maintenance")
    elif draft:
        city_tools.append("draft_maintenance_ticket")
    elif DETECTION.search(question):
        city_tools.append("detect_road_damage")
    elif OWN_REPORTS.search(question):
        city_tools.append("get_my_reports")
    else:
        if PRIORITY.search(question):
            city_tools.append("get_inspection_priority")
        if (HOTSPOTS.search(question) and INCIDENTS.search(question)) or INCIDENTS.search(question) and (asks_current or geographic or re.search(r"\b(?:how many|count|show|list)\b", question)):
            city_tools.append("search_incidents")
    incident_filters, filter_error = (incident_query_filters(question, datetime.now(LOCAL_TIME))
                                      if {"search_incidents", "get_inspection_priority"}.intersection(city_tools) else (None, None))
    rank_cells = bool("search_incidents" in city_tools and HOTSPOTS.search(question))
    if incident_filters and incident_filters.radius_m:
        geographic = True
    elif rank_cells:
        geographic = bool(CELL_ID.search(question) or re.search(r"\b(?:selected cell|this cell|nearby|neighbou?r\w*)\b", question))
    city_data = bool(city_tools)
    category = next((name for name, pattern in CATEGORY_PATTERNS if re.search(rf"\b{pattern}\b", question)), None)
    neighbours = bool(re.search(r"\bneighbou?r", question))
    geo_tool = ("get_neighbouring_cells" if neighbours else "get_cell_data") if geographic else None
    count_question = re.sub(r"\btwenty (one|two|three|four|five|six|seven|eight|nine)\b", r"twenty-\1", question)
    selection_count = SCENARIO_COUNT.search(count_question) if scenario else None
    scenario_count = None
    if selection_count:
        count = selection_count[1]
        scenario_count = int(count) if count.isdecimal() else NUMBER_WORDS[count]
    if sum((document, geographic, city_data)) > 1:
        route = "hybrid"
    elif geographic:
        route = "geospatial"
    elif city_data:
        route = "city_data"
    elif document or city:
        route = "government_documents"
    elif GENERAL_REQUEST.match(question) or "?" in question:
        route = "general_knowledge"
    else:
        route = "clarification"
    return SupervisorPlan(
        route=route, question=question, overview=overview, documents=document or route == "government_documents",
        incident_filters=incident_filters, incident_filter_error=filter_error, rank_cells=rank_cells,
        city_tools=tuple(city_tools), geo_tool=geo_tool, category=category,
        unsupported_data=city_data and bool(UNSUPPORTED_DATA.search(question)) and (
            bool(set(city_tools) - {"search_incidents", "get_inspection_priority", "get_city_profile"}) or filter_error is not None),
        unsupported_location=city_data and bool(PLACE_REFERENCE.search(question)),
        requires_cell=(geographic or bool(re.search(r"\b(?:sector\s+\d+|sukhna|nearby)\b", question)))
        and bool({"search_incidents", "get_inspection_priority"}.intersection(city_tools)),
        compare_neighbours=neighbours and bool({"search_incidents", "get_inspection_priority"}.intersection(city_tools)),
        facility_category=facility[1] if facility and facility_search else None,
        facility_radius_m=radius_m, invalid_radius=facility_search and not 100 <= radius_m <= 3000,
        scenario_count=scenario_count if scenario_count and scenario_count <= 25 else None,
        fit_map=fit_map,
        unsupported_forecast="forecast_pollution" in city_tools and bool(re.search(
            r"\b(?:tomorrow|yesterday|next (?:week|month|year|\d+\s+days?)|(?:(?!6\b)\d+)\s*[- ]?hours?)\b", question
        )),
    )


def one_edit_apart(left: str, right: str) -> bool:
    if len(left) == len(right):
        mismatches = [index for index, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
        if len(mismatches) == 2:
            first, second = mismatches
            return second == first + 1 and left[first:second + 1] == right[first:second + 1][::-1]
        return len(mismatches) == 1
    if abs(len(left) - len(right)) != 1:
        return False
    shorter, longer = sorted((left, right), key=len)
    index = next((i for i, char in enumerate(shorter) if char != longer[i]), len(shorter))
    return shorter[index:] == longer[index + 1:]


def normalize_question(message: str) -> tuple[str, bool]:
    question = GREETING.sub("", " ".join(message.casefold().split())).strip()

    def correct(match: re.Match) -> str:
        word = match[0]
        if len(word) < 5 or word in SEARCH_WORDS:
            return word
        candidates = [known for known in SEARCH_WORDS if known[0] == word[0] and one_edit_apart(word, known)]
        return candidates[0] if len(candidates) == 1 else word

    question = WORD.sub(correct, question)
    if len(question) > 300:
        return message, False
    plain = " ".join(WORD.findall(question))
    # Keep numbers and non-question symbols from turning unrelated input into an overview request.
    overview = bool(GENERAL_CITY.fullmatch(plain) and not any(char.isdigit() for char in question))
    return question, overview


AIR_FOLLOW_UP = re.compile(r"^what(?: is|'s) (?:its|the) (?:latest |current )?(?:level|reading)(?: in chandigarh)?[?.!]*$", re.I)

DOCUMENT_FOLLOW_UP = re.compile(
    r"^(?:(?:which|what) (?:financial )?year is that from|which (?:document|pdf) supports that (?:answer|claim))[?.!]*$",
    re.I,
)

INVESTIGATION_FOLLOW_UP = re.compile(r"^(?:what can (?:we do|be done)|what (?:could|should) (?:we do|be done)|"
                                     r"(?:and |what about |suggest )?(?:the )?(?:possible )?(?:solutions|recommendations|next steps))[?.!]*$", re.I)
