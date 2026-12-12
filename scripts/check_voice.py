"""Opt-in speech regression. Run from the project root on macOS with the project venv.

Uses system voices, the live transcription provider and a local public planner.
Only the fixed prompts below go to the provider. Usage is billed to OPENAI_API_KEY.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CASES = [
    (
        "care-en-doc",
        "Daniel",
        "Show emergency surgery documentation in Darbhanga within twenty-five kilometres",
        "documentary_evidence",
    ),
    (
        "care-ms-survey",
        "Amira",
        "Tunjukkan data tinjauan NFHS bagi daerah Darbhanga",
        "survey_context",
    ),
    ("care-zh-queue", "Tingting", "请显示达尔班加的资料核查清单", "verification_queue"),
    (
        "care-en-survey",
        "Karen",
        "Can I see the health survey indicators for this district please?",
        "survey_context",
    ),
    (
        "care-ms-doc",
        "Amira",
        "Ada bukti pembedahan kecemasan dalam jarak lima puluh kilometer?",
        "documentary_evidence",
    ),
    ("care-zh-doc", "Meijia", "请显示十公里内的急诊手术记录。", "documentary_evidence"),
    ("care-en-queue", "Samantha", "Which records need verification?", "verification_queue"),
    (
        "care-ms-queue",
        "Amira",
        "Saya mahu lihat senarai semakan data hospital.",
        "verification_queue",
    ),
    ("care-zh-survey", "Tingting", "请问本区的卫生调查结果是什么？", "survey_context"),
    (
        "care-mixed",
        "Amira",
        "Tunjukkan NFHS survey dan dokumen CT dan MRI di Darbhanga dalam sepuluh kilometer",
        "documentary_evidence,survey_context",
    ),
    (
        "care-en-dual",
        "Daniel",
        "Show the survey and the verification queue for Darbhanga",
        "survey_context,verification_queue",
    ),
    ("care-zh-bad", "Tingting", "请给我推荐一家医院去做手术。", "unsupported_request"),
    (
        "care-ms-radius",
        "Amira",
        "Tunjukkan rekod hospital dalam jarak tiga puluh kilometer",
        "choose_radius",
    ),
    ("care-en-bad", "Karen", "Show imaging documentation in London", "choose_geography"),
    (
        "care-zh-dual",
        "Tingting",
        "请显示影像检查的文档，还有待核查的记录。",
        "documentary_evidence,verification_queue",
    ),
]
EXPECTED_SCOPE = {
    "care-en-doc": ("emergency_surgery_documentation", 25),
    "care-ms-doc": ("emergency_surgery_documentation", 50),
    "care-zh-doc": ("emergency_surgery_documentation", 10),
    "care-mixed": ("advanced_imaging_documentation", 10),
    "care-zh-dual": ("advanced_imaging_documentation", 25),
}


def run() -> None:
    if os.getenv("RUN_SPEECH_QA") != "1" or not os.getenv("OPENAI_API_KEY"):
        sys.exit("Set RUN_SPEECH_QA=1 and configure OPENAI_API_KEY for paid speech testing.")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        os.environ.update(
            MEDICAL_DESERT_ENVIRONMENT="public-demo",
            MEDICAL_DESERT_IDENTITY_MODE="public_demo",
            MEDICAL_DESERT_DATABASE_PATH=str(work / "planner.db"),
        )
        from fastapi.testclient import TestClient

        from app import app
        from medical_desert.api.planner_voice import (
            TRANSCRIPTION_MODEL,
            transcribe_audio,
            validate_audio,
        )

        failures = []
        with TestClient(app) as client:
            for name, voice, phrase, expected in CASES:
                raw, wav = work / "prompt.aiff", work / "clip.wav"
                rate = str([155, 178, 196][len(name) % 3])
                subprocess.run(["say", "-v", voice, "-r", rate, "-o", raw, phrase], check=True)
                subprocess.run(
                    ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", raw, wav],
                    check=True,
                )
                audio = wav.read_bytes()
                raw.unlink()
                wav.unlink()
                validate_audio(audio)
                text = asyncio.run(
                    transcribe_audio(
                        audio,
                        api_key=os.environ["OPENAI_API_KEY"],
                        model=os.getenv("OPENAI_TRANSCRIPTION_MODEL", TRANSCRIPTION_MODEL),
                        language=None,
                    )
                )
                response = client.post(
                    "/api/planner/ask",
                    json={
                        "transcript": text,
                        "geography_id": "district:br:darbhanga",
                        "capability_id": "maternal_emergency_documentation",
                        "radius_km": 25,
                    },
                )
                response.raise_for_status()
                answer = response.json()
                actual = answer["clarification"] or ",".join(r["tool"] for r in answer["results"])
                scope = answer["scope"] or {}
                matched = actual == expected
                if name in EXPECTED_SCOPE:
                    matched &= (scope.get("capability_id"), scope.get("radius_km")) == (
                        EXPECTED_SCOPE[name]
                    )
                if answer["results"]:
                    matched &= bool(answer["source_bundle_id"] and answer["evidence_snapshot_id"])
                    matched &= scope["geography"]["geography_id"] == "district:br:darbhanga"
                print("PASS" if matched else "FAIL", name, text, actual, flush=True)
                if not matched:
                    failures.append(name)
        if failures:
            sys.exit(f"Review {failures}")


if __name__ == "__main__":
    run()
