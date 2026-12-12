import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { AudioLines, ChevronDown, Mic, Square } from "lucide-react";
import {
  apiClient,
  facilityLabel,
  type PlannerAnswer,
  type PlannerClarification,
  type PlannerQuestion,
  type PlannerResult,
  type VoiceLanguage,
} from "../api/client";
import type { CapabilityId } from "../types";
import { MAX_AUDIO_SECONDS, MAX_LOCAL_AUDIO_BYTES, prepareVoiceAudio } from "./voiceAudio";

const capabilities: Record<CapabilityId, string> = {
  maternal_emergency_documentation: "Maternal emergency",
  emergency_surgery_documentation: "Emergency surgery",
  advanced_imaging_documentation: "Advanced imaging",
};

const clarifications: Record<PlannerClarification, string> = {
  unsupported_request:
    "Ask about facility documentation, the district’s NFHS-5 survey, or the verification queue. For personal or urgent care, contact a local healthcare provider or emergency service.",
  choose_capability: "Ask about one capability at a time. Choose maternal emergency, emergency surgery, or advanced imaging.",
  choose_geography: "Choose an available geography in the planner or name a supported district or postal PIN in your question.",
  choose_radius: "Use a straight-line planning radius of 10, 25, or 50 km.",
};

type Props = Omit<PlannerQuestion, "transcript" | "language"> & {
  onApply: (scope: NonNullable<PlannerAnswer["scope"]>) => void;
};

function describeError(error: unknown) {
  return error instanceof Error ? error.message : "Try again or type your question.";
}

export function PlannerAssistant({ onApply, ...filters }: Props) {
  const hintId = useId();
  const [language, setLanguage] = useState<VoiceLanguage | "">("");
  const [note, setNote] = useState<{ file: Blob; name: string } | null>(null);
  const [preview, setPreview] = useState("");
  const [transcript, setTranscript] = useState("");
  const [answer, setAnswer] = useState<PlannerAnswer | null>(null);
  const [error, setError] = useState("");
  const [activity, setActivity] = useState<"capture" | "recording" | "transcribing" | "asking" | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stopAt = useRef<number | null>(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (stopAt.current !== null) window.clearTimeout(stopAt.current);
      const current = recorder.current;
      if (current?.state === "recording") current.stop();
      current?.stream.getTracks().forEach((track) => track.stop());
    };
  }, []);

  useEffect(() => {
    if (!note) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(note.file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [note]);

  async function record() {
    setError("");
    setActivity("capture");
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("Microphone recording is unavailable. Upload a voice note or type your question.");
      setActivity(null);
      return;
    }
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const capture = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.current = capture;
      capture.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      capture.onstop = () => {
        if (stopAt.current !== null) window.clearTimeout(stopAt.current);
        capture.stream.getTracks().forEach((track) => track.stop());
        recorder.current = null;
        if (!mounted.current) return;
        const file = new Blob(chunks, { type: capture.mimeType });
        if (file.size) setNote({ file, name: "Recorded voice note" });
        else setError("No audio was captured. Try recording again.");
        setActivity(null);
      };
      capture.onerror = () => {
        if (stopAt.current !== null) window.clearTimeout(stopAt.current);
        capture.stream.getTracks().forEach((track) => track.stop());
        recorder.current = null;
        if (!mounted.current) return;
        setError("Recording stopped unexpectedly. Try again or upload a voice note.");
        setActivity(null);
      };
      capture.start();
      stopAt.current = window.setTimeout(() => {
        if (capture.state === "recording") capture.stop();
      }, (MAX_AUDIO_SECONDS - 1) * 1000);
      setActivity("recording");
    } catch {
      stream?.getTracks().forEach((track) => track.stop());
      recorder.current = null;
      if (mounted.current) {
        setError("CareAxiom could not access the microphone. Upload a voice note or type your question.");
        setActivity(null);
      }
    }
  }

  async function transcribe() {
    if (!note) return;
    setActivity("transcribing");
    setError("");
    setAnswer(null);
    try {
      const wav = await prepareVoiceAudio(note.file);
      const response = await apiClient.transcribePlannerNote(wav, language || undefined);
      setTranscript(response.transcript);
    } catch (issue) {
      setError(describeError(issue));
    } finally {
      setActivity(null);
    }
  }

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!transcript.trim() || activity !== null) return;
    setActivity("asking");
    setError("");
    setAnswer(null);
    try {
      setAnswer(await apiClient.askPlanner({
        ...filters,
        transcript: transcript.trim(),
        language: language || undefined,
      }));
    } catch (issue) {
      setError(describeError(issue));
    } finally {
      setActivity(null);
    }
  }

  return (
    <details className="planner-assistant">
      <summary>
        <span className="assistant-icon"><AudioLines size={19} aria-hidden="true" /></span>
        <span>
          <strong>Ask CareAxiom</strong>
          <small>Voice notes and text in English, Bahasa Melayu, or Mandarin</small>
        </span>
        <ChevronDown className="assistant-chevron" size={18} aria-hidden="true" />
      </summary>
      <form onSubmit={ask} className="assistant-body">
        <div className="assistant-inputs">
          <label className="field">
            <span>Audio language</span>
            <select value={language} disabled={activity !== null} onChange={(event) => {
              setLanguage(event.target.value as VoiceLanguage | "");
            }}>
              <option value="">Detect automatically</option>
              <option value="en">English</option>
              <option value="ms">Bahasa Melayu</option>
              <option value="zh">普通话 (Mandarin)</option>
            </select>
          </label>
          <label className="field">
            <span>Upload a voice note</span>
            <input
              type="file"
              accept="audio/*,.mp4,.m4a,.webm,.ogg"
              disabled={activity !== null}
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                event.currentTarget.value = "";
                if (!file) return;
                if (!file.size || file.size > MAX_LOCAL_AUDIO_BYTES) {
                  setError("Choose a nonempty audio file smaller than 24 MB.");
                  return;
                }
                setError("");
                setNote({ file, name: file.name });
              }}
            />
          </label>
          {activity === "recording" ? (
            <button type="button" className="secondary-button" onClick={() => recorder.current?.stop()}>
              <Square size={15} aria-hidden="true" /> Stop recording
            </button>
          ) : (
            <button type="button" className="secondary-button" disabled={activity !== null} onClick={record}>
              <Mic size={15} aria-hidden="true" />
              {activity === "capture" ? "Opening microphone…" : "Record"}
            </button>
          )}
        </div>
        <p className="assistant-note" id={hintId}>
          Keep voice notes under one minute. Audio is sent to OpenAI only when you choose Transcribe.
          Leave out patient names and identifying details.
        </p>
        {note && (
          <div className="assistant-preview">
            <span>{note.name}</span>
            {preview && <audio controls src={preview} aria-label="Preview voice note" />}
            <button type="button" className="secondary-button" onClick={transcribe} disabled={activity !== null}>
              {activity === "transcribing" ? "Transcribing…" : "Transcribe"}
            </button>
            <button type="button" className="secondary-button" onClick={() => setNote(null)} disabled={activity !== null}>
              Remove
            </button>
          </div>
        )}
        <label className="field">
          <span>Question or transcript</span>
          <textarea
            rows={2}
            maxLength={1200}
            aria-describedby={hintId}
            placeholder="Show emergency surgery documentation in Darbhanga within 25 km."
            value={transcript}
            disabled={activity === "transcribing" || activity === "asking"}
            onChange={(event) => {
              setTranscript(event.target.value);
              setAnswer(null);
            }}
          />
        </label>
        <div className="assistant-actions">
          <button type="submit" className="primary-button" disabled={!transcript.trim() || activity !== null}>
            {activity === "asking" ? "Checking records…" : "Ask planner"}
          </button>
          {activity === "recording" && <span role="status">Recording…</span>}
          {activity === "transcribing" && <span role="status">Transcribing voice note…</span>}
        </div>
        {error && <p role="alert" className="assistant-error">{error}</p>}
        {answer?.clarification && <p role="status" className="assistant-error">{clarifications[answer.clarification]}</p>}
        {answer?.scope && (
          <div className="assistant-results" aria-live="polite">
            <div className="assistant-result-heading">
              <strong>{answer.scope.geography.name}{answer.scope.capability_id && ` · ${capabilities[answer.scope.capability_id]}`}</strong>
              {answer.results.some((result) => result.tool === "documentary_evidence") && (
                <button type="button" className="secondary-button" onClick={() => answer.scope && onApply(answer.scope)}>
                  Use these planner filters
                </button>
              )}
            </div>
            {answer.results.map((result) => <ResultCard key={result.tool} result={result} />)}
            <p className="assistant-note">
              {answer.coverage === "archived_fixture"
                ? "Archived Darbhanga dataset · Illustrative records"
                : "Connected evidence catalog"}
            </p>
          </div>
        )}
      </form>
    </details>
  );
}

function ResultCard({ result }: { result: PlannerResult }) {
  if (result.tool === "documentary_evidence") {
    const data = result.data;
    return (
      <section className="assistant-result">
        <h3>Documentary evidence</h3>
        <p>{data.classification_label}</p>
        <p>{data.qualifying_facilities} qualifying / {data.distinct_observed_facilities} observed facilities · {data.radius_km} km straight-line radius</p>
        {data.facilities.length > 0 && (
          <details>
            <summary>Observed facility records</summary>
            <ul>
              {data.facilities.map((facility) => (
                <li key={facility.facility_id}>{facility.name} · {facility.contribution_reason}</li>
              ))}
            </ul>
          </details>
        )}
      </section>
    );
  }

  if (result.tool === "survey_context") {
    return (
      <section className="assistant-result">
        <h3>NFHS-5 district survey</h3>
        {result.data ? (
          <>
            <p>{result.data.district} district · {result.data.indicators[0]?.survey_period ?? "NFHS-5"}</p>
            <ul>
              {result.data.indicators.map((indicator) => (
                <li key={indicator.label}>{indicator.label} · {indicator.raw_value}{indicator.numeric_value !== null && indicator.unit === "percent" ? "%" : ""}</li>
              ))}
            </ul>
            <p>District survey estimates are shown separately from facility evidence.</p>
          </>
        ) : <p>No district survey estimates were retrieved for this geography.</p>}
      </section>
    );
  }

  return (
    <section className="assistant-result">
      <h3>Verification queue</h3>
      <p>{result.count ? `${result.count} records match this scope.` : "No verification records match this scope."}</p>
      {result.data.length > 0 && (
        <ul>
          {result.data.map((item) => (
            <li key={item.item_id}>
              <strong>{facilityLabel(item.facility_id)}</strong> · {item.question}
              <small>{item.status.replaceAll("_", " ")} · {item.recommended_action}</small>
            </li>
          ))}
        </ul>
      )}
      {result.count > result.data.length && <p>Showing the first {result.data.length} matching records.</p>}
    </section>
  );
}
