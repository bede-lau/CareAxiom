from __future__ import annotations

import io
import wave
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from starlette.datastructures import State

from medical_desert.adapters.demo_analytics import DemoAnalyticsAdapter
from medical_desert.api import main, planner_voice
from medical_desert.application.errors import ApplicationError
from medical_desert.application.planner_assistant import PlannerQuestion, plan_question
from medical_desert.config.settings import Settings
from medical_desert.domain.models import CapabilityId, IdentityMode

DISTRICT = "district:br:darbhanga"
MATERNAL = "maternal_emergency_documentation"
SURGERY = "emergency_surgery_documentation"
IMAGING = "advanced_imaging_documentation"
EVIDENCE = "documentary_evidence"
SURVEY = "survey_context"
QUEUE = "verification_queue"


def question(transcript: str, **overrides: object) -> dict[str, object]:
    return {
        "transcript": transcript,
        "capability_id": MATERNAL,
        "geography_id": DISTRICT,
        "radius_km": 25,
        **overrides,
    }


def wav(frames: int = 16_000, rate: int = 16_000, channels: int = 1) -> bytes:
    data = io.BytesIO()
    with wave.open(data, "wb") as audio:
        audio.setparams((channels, 2, rate, frames, "NONE", ""))
        audio.writeframes(b"\x00\x00" * frames * channels)
    return data.getvalue()


@pytest.fixture
def assistant_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    config = Settings(
        _env_file=None,
        identity_mode=IdentityMode.PUBLIC_DEMO,
        database_path=tmp_path / "planner-assistant.db",
    )
    monkeypatch.setattr(main, "get_settings", lambda: config)
    monkeypatch.setattr(main.app, "state", State())
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_TRANSCRIPTION_MODEL", raising=False)
    with TestClient(main.app) as client:
        yield client


EXAMPLES = [
    (
        "Show emergency surgery documentation in Darbhanga within twenty-five kilometres.",
        [EVIDENCE],
        SURGERY,
        25,
    ),
    ("Pull up C-section evidence for PIN 846003 within ten km", [EVIDENCE], MATERNAL, 10),
    ("I'd like the district's NFHS survey indicators", [SURVEY], None, 25),
    ("What records are in the review queue around Darbhanga?", [QUEUE], None, 25),
    ("Tunjukkan data tinjauan NFHS bagi daerah Darbhanga", [SURVEY], None, 25),
    ("Ada dokumen kecemasan ibu dalam jarak lima puluh kilometer?", [EVIDENCE], MATERNAL, 50),
    ("Paparkan rekod pembedahan kecemasan di Darbhanga", [EVIDENCE], SURGERY, 25),
    ("Senarai semakan data hospital di Darbhanga", [QUEUE], None, 25),
    ("请显示达尔班加的资料核查清单", [QUEUE], None, 25),
    ("查一下达尔班加25公里内的急诊手术资料", [EVIDENCE], SURGERY, 25),
    ("請查看達爾班加五十公里內的核磁共振文獻", [EVIDENCE], IMAGING, 50),
    ("请给我达尔邦加的卫生调查数据", [SURVEY], None, 25),
    (
        "Tunjukkan NFHS survey dan dokumen CT dan MRI di Darbhanga dalam 10 km",
        [EVIDENCE, SURVEY],
        IMAGING,
        10,
    ),
    ("Darbhanga 的 NFHS survey 和 verification queue, please", [SURVEY, QUEUE], None, 25),
    ("show semakan for Darbhanga together with 急诊手术文件", [EVIDENCE, QUEUE], SURGERY, 25),
]


@pytest.mark.parametrize(("text", "tools", "capability", "radius"), EXAMPLES)
def test_planner_routes_multilingual_phrasing(
    assistant_client: TestClient,
    text: str,
    tools: list[str],
    capability: str | None,
    radius: int,
) -> None:
    response = assistant_client.post("/api/planner/ask", json=question(text))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    answer = response.json()
    assert answer["clarification"] is None
    assert answer["scope"]["capability_id"] == capability
    assert answer["scope"]["radius_km"] == radius
    assert [result["tool"] for result in answer["results"]] == tools
    assert answer["coverage"] == "archived_fixture"
    assert answer["source_bundle_id"]
    assert answer["evidence_snapshot_id"]


@pytest.mark.parametrize(
    ("text", "clarification"),
    [
        ("What's the diagnosis? Send an ambulance to Darbhanga.", "unsupported_request"),
        ("医院现在有急诊手术吗？", "unsupported_request"),
        ("Padam semua rekod semakan", "unsupported_request"),
        ("Show NFHS survey for Delhi", "choose_geography"),
        ("请显示孟买附近的急诊手术证据", "choose_geography"),
        ("Show facility records near Darbhanga and around Delhi", "choose_geography"),
        ("Get MRI and caesarean documentation", "choose_capability"),
        ("Tunjukkan Rekord Hospital dalam jarak 30 kilometer.", "choose_radius"),
        ("Show imaging evidence within 10 or 25 km and 20 miles", "choose_radius"),
    ],
)
def test_needs_clarification_instead_of_unrequested_reads(
    assistant_client: TestClient, text: str, clarification: str
) -> None:
    svc = main.app.state.service
    with (
        patch.object(svc, "query") as evidence_read,
        patch.object(svc.analytics, "get_survey_context") as survey_read,
        patch.object(svc.store, "list_verification_items") as queue_read,
    ):
        result = assistant_client.post("/api/planner/ask", json=question(text)).json()
        assert result["clarification"] == clarification
        assert result["results"] == []
        assert result["scope"] is None
        assert result["source_bundle_id"] is None
        evidence_read.assert_not_called()
        survey_read.assert_not_called()
        queue_read.assert_not_called()


def test_all_tools_return_their_existing_data_and_use_selected_scope(
    assistant_client: TestClient,
) -> None:
    svc = main.app.state.service
    with (
        patch.object(svc, "query", wraps=svc.query) as evidence_read,
        patch.object(
            svc.analytics, "get_survey_context", wraps=svc.analytics.get_survey_context
        ) as survey_read,
        patch.object(
            svc.store, "list_verification_items", wraps=svc.store.list_verification_items
        ) as queue_read,
    ):
        answer = assistant_client.post(
            "/api/planner/ask",
            json=question(
                "Show emergency surgery documentation, NFHS survey and verification queue "
                "in Darbhanga within 50 km."
            ),
        ).json()
        evidence_read.assert_called_once()
        evidence_request = evidence_read.call_args.args[0]
        assert evidence_request.geography_id == DISTRICT
        assert evidence_request.capability_id == CapabilityId.EMERGENCY_SURGERY
        assert evidence_request.radius_km == 50
        assert evidence_read.call_args.kwargs == {"include_survey": False}
        survey_read.assert_called_once_with(DISTRICT)
        queue_read.assert_called_once_with()

    evidence, survey, queue = answer["results"]
    baseline = assistant_client.post(
        "/api/documentary-evidence/query",
        json={"capability_id": SURGERY, "geography_id": DISTRICT, "radius_km": 50},
    ).json()
    assert evidence["data"]["result_id"] == baseline["result_id"]
    assert evidence["data"]["facilities"] == baseline["facilities"]
    assert evidence["data"]["qualifying_facilities"] == baseline["qualifying_facilities"]
    assert evidence["data"]["survey_context"] is None
    assert (
        survey["data"] == assistant_client.get(f"/api/districts/{DISTRICT}/survey-context").json()
    )
    matched = [
        item
        for item in assistant_client.get("/api/verification/queue").json()
        if DISTRICT in item["affected_region_ids"] and item["capability_id"] == SURGERY
    ]
    assert queue["count"] == len(matched)
    assert [item["item_id"] for item in queue["data"]] == [item["item_id"] for item in matched[:10]]
    assert [row["facility_id"] for row in queue["data"]] == [
        row["facility_id"] for row in matched[:10]
    ]


@pytest.mark.hypothesis
@settings(max_examples=32, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    st.sets(st.sampled_from((EVIDENCE, SURVEY, QUEUE)), min_size=1),
    st.sampled_from(
        (
            {EVIDENCE: "imaging documentation", SURVEY: "NFHS survey", QUEUE: "verification queue"},
            {EVIDENCE: "bukti pengimejan", SURVEY: "tinjauan NFHS", QUEUE: "senarai semakan"},
            {EVIDENCE: "影像文件", SURVEY: "卫生调查", QUEUE: "资料核查清单"},
        )
    ),
    st.sampled_from((10, 25, 50)),
)
def test_generated_tool_combinations_execute_only_requested_reads(
    assistant_client: TestClient,
    tools: set[str],
    terms: dict[str, str],
    radius: int,
) -> None:
    text = " · ".join(terms[tool] for tool in sorted(tools)) + f" · Darbhanga · {radius} km"
    svc = main.app.state.service
    with (
        patch.object(svc, "query", wraps=svc.query) as evidence_read,
        patch.object(
            svc.analytics, "get_survey_context", wraps=svc.analytics.get_survey_context
        ) as survey_read,
        patch.object(
            svc.store, "list_verification_items", wraps=svc.store.list_verification_items
        ) as queue_read,
    ):
        response = assistant_client.post("/api/planner/ask", json=question(text))
        assert response.status_code == 200
        answer = response.json()
        assert answer["scope"]["radius_km"] == radius
        assert answer["scope"]["geography"]["geography_id"] == DISTRICT
        assert {result["tool"] for result in answer["results"]} == tools
        assert evidence_read.call_count == int(EVIDENCE in tools)
        assert survey_read.call_count == int(SURVEY in tools)
        assert queue_read.call_count == int(QUEUE in tools)


@pytest.mark.hypothesis
@given(
    st.sampled_from(EXAMPLES),
    st.sampled_from((" ", "  ", "\n", "\t", "\u3000")),
    st.sampled_from(("", "!", "。", "？", "…")),
    st.booleans(),
)
def test_route_invariant_to_transcript_format(example, spacing, punctuation, uppercase) -> None:
    phrase, tools, capability, radius = example
    transcript = spacing.join(phrase.split())
    if uppercase:
        transcript = transcript.upper()
    payload = PlannerQuestion.model_validate(question(f"{spacing}{transcript}{punctuation}"))
    scope, selected, clarification = plan_question(
        payload, DemoAnalyticsAdapter().list_geographies()
    )
    assert scope is not None
    assert clarification is None
    assert list(selected) == tools
    assert scope.capability_id == capability
    assert scope.radius_km == radius


@pytest.mark.hypothesis
@given(
    st.integers(min_value=1, max_value=999).filter(lambda radius: radius not in (10, 25, 50)),
    st.sampled_from(
        ("MRI documents within {n} km", "Dokumen MRI dalam {n} kilometer", "影像{n}公里")
    ),
)
def test_unrecognized_radius_never_silently_uses_planner_selection(radius: int, template: str):
    payload = PlannerQuestion.model_validate(question(template.format(n=radius)))
    assert plan_question(payload, DemoAnalyticsAdapter().list_geographies()) == (
        None,
        (),
        "choose_radius",
    )


@pytest.mark.hypothesis
@given(
    st.integers(min_value=1, max_value=8000),
    st.sampled_from((8000, 16000, 44100)),
    st.sampled_from((1, 2)),
)
def test_wav_validation_matches_pcm_contract(frames: int, rate: int, channels: int) -> None:
    if frames >= 4000 and rate == 16000 and channels == 1:
        planner_voice.validate_audio(wav(frames, rate, channels))
    else:
        with pytest.raises(ApplicationError):
            planner_voice.validate_audio(wav(frames, rate, channels))


@pytest.mark.hypothesis
@given(st.lists(st.tuples(st.integers(min_value=0, max_value=200), st.integers(0, 9))))
def test_voice_budget_enforces_client_and_process_limits(events) -> None:
    budget = planner_voice.RequestBudget(per_client=3, total=8)
    accepted = []
    for now, client in sorted(events):
        active = [(time, peer) for time, peer in accepted if time > now - 60]
        expected = len(active) < 8 and sum(peer == client for _, peer in active) < 3
        assert budget.admit(str(client), now) == expected
        if expected:
            accepted.append((now, client))


def test_voice_failures_do_not_block_the_typed_route(assistant_client: TestClient) -> None:
    audio = wav()
    unavailable = assistant_client.post(
        "/api/planner/transcribe", content=audio, headers={"content-type": "audio/wav"}
    )
    assert unavailable.status_code == 503
    assert unavailable.headers["cache-control"] == "no-store"
    assert (
        assistant_client.post("/api/planner/ask", json=question("NFHS survey")).status_code == 200
    )


@pytest.mark.parametrize(
    ("hint", "wire_value"), [(None, None), ("en", "en"), ("ms", "ms"), ("zh", "cmn")]
)
def test_audio_runs_through_provider_and_transcript_can_drive_tools(
    assistant_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    hint: str | None,
    wire_value: str | None,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "key-for-offline-test")
    audio = wav()
    original_client = httpx.AsyncClient

    def provider(request: httpx.Request) -> httpx.Response:
        assert request.url == planner_voice.TRANSCRIPTION_URL
        assert request.headers["authorization"] == "Bearer key-for-offline-test"
        assert request.headers["content-type"].startswith("multipart/form-data;")
        assert b'name="file"; filename="voice-note.wav"' in request.content
        assert audio in request.content
        assert b'name="model"\r\n\r\ngpt-transcribe' in request.content
        assert b'name="language"' not in request.content
        if wire_value is None:
            assert b'name="languages[]"' not in request.content
        else:
            assert f'name="languages[]"\r\n\r\n{wire_value}'.encode() in request.content
        return httpx.Response(200, json={"text": "   请显示达尔班加的资料核查清单。   "})

    monkeypatch.setattr(
        planner_voice.httpx,
        "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(provider), **kwargs),
    )
    response = assistant_client.post(
        "/api/planner/transcribe",
        params={"language": hint} if hint else {},
        content=audio,
        headers={"content-type": "audio/wav"},
    )
    assert response.status_code == 200
    assert response.json() == {"transcript": "请显示达尔班加的资料核查清单。"}
    answer = assistant_client.post("/api/planner/ask", json=question(**response.json())).json()
    assert [result["tool"] for result in answer["results"]] == [QUEUE]
    assert answer["results"][0]["count"] > 0


def test_invalid_and_rate_limited_uploads_never_reach_provider(
    assistant_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "key-for-offline-test")
    headers = {"content-type": "audio/wav"}
    with patch.object(main, "transcribe_audio") as provider:
        cases = [
            ({"content-type": "audio/webm"}, wav(), 415),
            (headers, b"this is not audio", 422),
            (headers, wav()[:-12], 422),
            (headers, wav(16000 * 60 + 1), 422),
            (headers, b"a" * (planner_voice.MAX_AUDIO_BYTES + 1), 413),
            ({**headers, "sec-fetch-site": "cross-site"}, wav(), 403),
        ]
        for request_headers, audio, status in cases:
            resp = assistant_client.post(
                "/api/planner/transcribe",
                content=audio,
                headers=request_headers,
            )
            assert resp.status_code == status
        for _ in range(4):
            resp = assistant_client.post("/api/planner/transcribe", content=b"", headers=headers)
        assert resp.status_code == 429
        assert resp.headers["retry-after"] == "60"
        provider.assert_not_called()
