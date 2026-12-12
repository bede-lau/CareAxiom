from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Literal, cast

from pydantic import Field, StringConstraints

from medical_desert.application.services import MedicalDesertService
from medical_desert.domain.models import (
    APIModel,
    CapabilityId,
    DocumentaryQuery,
    DocumentaryQueryResult,
    Geography,
    SurveyContext,
    VerificationItem,
)

VoiceLanguage = Literal["en", "ms", "zh"]
Radius = Literal[10, 25, 50]
Tool = Literal["documentary_evidence", "survey_context", "verification_queue"]
Clarification = Literal[
    "unsupported_request",
    "choose_capability",
    "choose_geography",
    "choose_radius",
]


class PlannerQuestion(APIModel):
    transcript: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)
    ]
    language: VoiceLanguage | None = None
    geography_id: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    capability_id: CapabilityId
    radius_km: Radius


class PlannerScope(APIModel):
    geography: Geography
    capability_id: CapabilityId | None
    radius_km: Radius


class DocumentaryRead(APIModel):
    tool: Literal["documentary_evidence"] = "documentary_evidence"
    data: DocumentaryQueryResult


class SurveyRead(APIModel):
    tool: Literal["survey_context"] = "survey_context"
    district_id: str
    data: SurveyContext | None


class QueueEntry(APIModel):
    item_id: str
    facility_id: str
    question: str
    recommended_action: str
    status: str


class VerificationRead(APIModel):
    tool: Literal["verification_queue"] = "verification_queue"
    data: list[QueueEntry]
    count: int


class PlannerAnswer(APIModel):
    scope: PlannerScope | None = None
    clarification: Clarification | None = None
    source_bundle_id: str | None = None
    evidence_snapshot_id: str | None = None
    coverage: Literal["archived_fixture", "connected_catalog"] | None = None
    results: list[DocumentaryRead | SurveyRead | VerificationRead] = Field(default_factory=list)


CAPABILITIES = {
    CapabilityId.MATERNAL_EMERGENCY: (
        "maternal emergency",
        "maternal care",
        "obstetrics",
        "obstetric",
        "c section",
        "cesarean",
        "caesarean",
        "bersalin",
        "kecemasan ibu",
        "obstetrik",
        "bedah caesar",
        "pembedahan caesarean",
        "产科",
        "產科",
        "剖腹产",
        "剖腹產",
        "剖宫产",
        "剖宮產",
    ),
    CapabilityId.EMERGENCY_SURGERY: (
        "emergency surgery",
        "emergency operations",
        "general surgery",
        "pembedahan kecemasan",
        "pembedahan am",
        "bedah kecemasan",
        "bedah am",
        "急诊手术",
        "急診手術",
        "急救手术",
        "急救手術",
        "紧急手术",
        "緊急手術",
        "普通外科",
        "急诊外科",
        "急診外科",
        "外科急诊",
        "外科急診",
    ),
    CapabilityId.ADVANCED_IMAGING: (
        "advanced imaging",
        "imaging",
        "radiology",
        "mri",
        "ct",
        "tomography",
        "pengimejan",
        "imbasan",
        "pengimbasan",
        "radiologi",
        "先进影像",
        "高階影像",
        "影像",
        "成像",
        "核磁共振",
        "磁共振",
        "断层扫描",
        "斷層掃描",
    ),
}
TOOL_TERMS: dict[Tool, tuple[str, ...]] = {
    "documentary_evidence": (
        "documentary",
        "documentation",
        "documented",
        "facility records",
        "facility evidence",
        "hospital records",
        "planning evidence",
        "dokumen",
        "dokumentasi",
        "bukti",
        "direkodkan",
        "rekod hospital",
        "rekord hospital",
        "rekord fasiliti",
        "rekod fasiliti",
        "文献",
        "文獻",
        "文档",
        "文檔",
        "医院记录",
        "醫院記錄",
        "证据",
        "證據",
        "文件",
    ),
    "survey_context": (
        "nfhs",
        "nfhs 5",
        "n f h s",
        "survey",
        "survey indicators",
        "survey statistics",
        "tinjauan",
        "kajian",
        "indikator kesihatan",
        "调查",
        "調查",
        "普查",
        "卫生调查",
        "衛生調查",
    ),
    "verification_queue": (
        "verification",
        "review queue",
        "review backlog",
        "flagged records",
        "flagged facilities",
        "quality issues",
        "records to check",
        "data conflicts",
        "semakan",
        "pengesahan",
        "sahkan",
        "percanggahan",
        "konflik data",
        "disemak",
        "semak data",
        "semak rekod",
        "核查",
        "核实",
        "核實",
        "审核",
        "審核",
        "复核",
        "複核",
        "待核",
        "待查",
        "驗證",
        "验证",
        "数据冲突",
        "資料衝突",
    ),
}
PLACE_ALIASES = {
    "darbhanga": (
        "达尔班加",
        "達爾班加",
        "达尔邦加",
        "達爾邦加",
        "达尔班嘎",
        "达尔彭加",
        "dar banga",
    ),
    "bihar": ("比哈尔", "比哈爾"),
}
CLINICAL_OR_ACTION_TERMS = (
    "ambulance",
    "diagnose",
    "diagnosis",
    "prescribe",
    "prescription",
    "dosage",
    "open now",
    "right now",
    "available now",
    "available today",
    "current availability",
    "call emergency",
    "dispatch",
    "save scenario",
    "export",
    "delete",
    "update",
    "approve",
    "ambulans",
    "diagnos",
    "ubat",
    "dos",
    "buka sekarang",
    "sedang buka",
    "ada sekarang",
    "simpan senario",
    "padam",
    "luluskan",
    "救护车",
    "救護車",
    "诊断",
    "診斷",
    "开药",
    "開藥",
    "剂量",
    "劑量",
    "现在有",
    "現在有",
    "目前有",
    "现在开放",
    "現在開放",
    "实时",
    "即時",
    "删除",
    "刪除",
    "导出",
    "匯出",
    "批准",
)
RADIUS_WORDS: dict[str, Radius] = {
    "ten": 10,
    "sepuluh": 10,
    "十": 10,
    "twenty five": 25,
    "dua puluh lima": 25,
    "二十五": 25,
    "fifty": 50,
    "lima puluh": 50,
    "五十": 50,
}
RADIUS_PATTERN = re.compile(
    r"(?<![\da-z.])(?P<number>\d+(?:[.,]\d+)?)\s*(?:km\b|kilomet(?:er|re)s?\b|公里|千米)"
    r"|(?<![a-z])(?P<words>twenty five|dua puluh lima|lima puluh|sepuluh|fifty|ten)"
    r"\s*(?:km\b|kilomet(?:er|re)s?\b)"
    r"|(?P<han>[零〇一二两兩三四五六七八九十百半]+)\s*(?:公里|千米)",
)
UNKNOWN_DISTANCE = re.compile(
    r"\b(?:km|kilomet(?:er|re)s?|miles?|batu)\b|公里|千米|英里",
)
UNKNOWN_PLACE = re.compile(
    r"\b(?:in|near|around|for|across|at|from|di|bagi|sekitar|berhampiran|untuk) "
    r"(?:the |daerah |district of )?(?P<place>[\w]+)"
)
NON_PLACES = {
    "a",
    "an",
    "area",
    "advanced",
    "context",
    "data",
    "district",
    "documentation",
    "emergency",
    "evidence",
    "facilities",
    "facility",
    "fasiliti",
    "this",
    "selected",
    "our",
    "here",
    "region",
    "the",
    "other",
    "review",
    "survey",
    "that",
    "maternal",
    "hospital",
    "rekod",
    "kesihatan",
    "kawasan",
    "radius",
    "jarak",
    "mri",
    "ct",
    "nfhs",
    "semakan",
    "pembedahan",
    "ibu",
    "pengimejan",
    "tinjauan",
    "ray",
    "radiusnya",
    "obstetrics",
    "verification",
    "imaging",
    "health",
    "records",
    "now",
    "me",
    "saya",
    "ten",
    "twenty",
    "fifty",
    "sepuluh",
    "dua",
    "lima",
    "checking",
    "theatre",
    "today",
    "policy",
    "births",
    "women",
    "kajian",
    "maklumat",
    "current",
    "pemeriksaan",
    "pemerhati",
    "hospitalisasi",
    "state",
    "wilayah",
    "negeri",
    "bandar",
    "postal",
    "pin",
}


def normalize(value: str) -> str:
    return " ".join(
        re.sub(r"[^\w.]+", " ", unicodedata.normalize("NFKC", value).casefold()).split()
    ).strip(".")


def includes(text: str, phrase: str) -> bool:
    if not phrase.isascii():
        return phrase in text
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def pick_geography(text: str, available: list[Geography], selected_id: str) -> Geography | None:
    names = {
        item.geography_id: (normalize(item.name), *PLACE_ALIASES.get(normalize(item.name), ()))
        for item in available
    }
    place_text = text
    named = []
    for item in available:
        used = [term for term in names[item.geography_id] if includes(text, term)]
        if used:
            named.append(item)
        for term in used:
            place_text = re.sub(
                r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", "here", place_text
            )
    if any(
        place not in NON_PLACES and not place.isdigit()
        for place in (match["place"] for match in UNKNOWN_PLACE.finditer(place_text))
    ):
        return None
    pins = [item for item in named if item.pin and includes(text, item.pin)]
    districts = [item for item in named if item.geography_type == "district"]
    matches = pins or districts or named
    if len(matches) == 1 and matches[0].selectable:
        return matches[0]
    if matches or re.search(r"(?<!\d)\d{6}(?!\d)", text):
        return None
    if re.search(r"(?:在|附近|周边|周邊|全境|某地).{0,12}(?:地区|地區|医院|醫院|的|附近)", text):
        return None
    return next(
        (item for item in available if item.geography_id == selected_id and item.selectable),
        None,
    )


def pick_radius(text: str, selected: Radius) -> Radius | None:
    numbers = {
        match["number"] or str(RADIUS_WORDS.get(match["words"] or match["han"]))
        for match in RADIUS_PATTERN.finditer(text)
    }
    if not numbers and not UNKNOWN_DISTANCE.search(text):
        return selected
    if len(numbers) != 1 or not numbers <= {"10", "25", "50"}:
        return None
    remainder = RADIUS_PATTERN.sub("", text)
    if UNKNOWN_DISTANCE.search(remainder):
        return None
    return cast(Radius, int(numbers.pop()))


def plan_question(
    request: PlannerQuestion, available: list[Geography]
) -> tuple[PlannerScope | None, tuple[Tool, ...], Clarification | None]:
    text = normalize(request.transcript)
    if any(includes(text, phrase) for phrase in CLINICAL_OR_ACTION_TERMS):
        return None, (), "unsupported_request"
    capabilities = [
        capability
        for capability, terms in CAPABILITIES.items()
        if any(includes(text, term) for term in terms)
    ]
    tools = tuple(
        tool for tool, terms in TOOL_TERMS.items() if any(includes(text, term) for term in terms)
    )
    if not tools and capabilities:
        tools = ("documentary_evidence",)
    if not tools:
        return None, (), "unsupported_request"
    if len(capabilities) > 1 and any(tool != "survey_context" for tool in tools):
        return None, (), "choose_capability"
    geography = pick_geography(text, available, request.geography_id)
    if geography is None:
        return None, (), "choose_geography"
    radius = pick_radius(text, request.radius_km)
    if radius is None:
        return None, (), "choose_radius"
    return (
        PlannerScope(
            geography=geography,
            capability_id=capabilities[0]
            if len(capabilities) == 1
            else (request.capability_id if "documentary_evidence" in tools else None),
            radius_km=radius,
        ),
        tools,
        None,
    )


def read_queue(items: list[VerificationItem], scope: PlannerScope) -> VerificationRead:
    matched = [
        item
        for item in items
        if scope.geography.geography_id in item.affected_region_ids
        and (scope.capability_id is None or item.capability_id == scope.capability_id)
    ]
    return VerificationRead(
        count=len(matched),
        data=[
            QueueEntry(
                item_id=item.item_id,
                facility_id=item.facility_id,
                question=item.question,
                recommended_action=item.recommended_action,
                status=item.status,
            )
            for item in matched[:10]
        ],
    )


def ask_planner(request: PlannerQuestion, service: MedicalDesertService) -> PlannerAnswer:
    analytics = service.analytics
    scope, tools, clarification = plan_question(request, analytics.list_geographies())
    if scope is None:
        return PlannerAnswer(clarification=clarification)

    results: list[DocumentaryRead | SurveyRead | VerificationRead] = []
    for tool in tools:
        if tool == "documentary_evidence":
            documentary = service.query(
                DocumentaryQuery(
                    geography_id=scope.geography.geography_id,
                    capability_id=scope.capability_id or request.capability_id,
                    radius_km=scope.radius_km,
                    include_facilities=True,
                ),
                include_survey=False,
            )
            results.append(DocumentaryRead(data=documentary))
        elif tool == "survey_context":
            district_id = analytics.survey_district_id
            district = analytics.get_geography(district_id)
            related_to_district = district is not None and (
                scope.geography.geography_id == district_id
                or (
                    (scope.geography.district, scope.geography.state)
                    == (district.name, district.state)
                )
            )
            results.append(
                SurveyRead(
                    district_id=district_id
                    if related_to_district
                    else scope.geography.geography_id,
                    data=analytics.get_survey_context(district_id) if related_to_district else None,
                )
            )
        elif tool == "verification_queue":
            results.append(read_queue(service.store.list_verification_items(), scope))

    return PlannerAnswer(
        scope=scope,
        source_bundle_id=analytics.source_bundle_id,
        evidence_snapshot_id=analytics.evidence_snapshot_id,
        coverage="connected_catalog" if service.settings.databricks_enabled else "archived_fixture",
        results=results,
    )
