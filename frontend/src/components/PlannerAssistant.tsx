import { useId, useState, type FormEvent } from "react";
import { ChevronDown, MessageCircleQuestion } from "lucide-react";
import {
  apiClient,
  facilityLabel,
  type PlannerAnswer,
  type PlannerClarification,
  type PlannerQuestion,
  type PlannerResult,
} from "../api/client";
import type { CapabilityId } from "../types";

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
  return error instanceof Error ? error.message : "Please try again.";
}

export function PlannerAssistant({ onApply, ...filters }: Props) {
  const hintId = useId();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<PlannerAnswer | null>(null);
  const [error, setError] = useState("");
  const [asking, setAsking] = useState(false);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim() || asking) return;
    setAsking(true);
    setError("");
    setAnswer(null);
    try {
      setAnswer(await apiClient.askPlanner({
        ...filters,
        transcript: question.trim(),
      }));
    } catch (issue) {
      setError(describeError(issue));
    } finally {
      setAsking(false);
    }
  }

  return (
    <details className="planner-assistant">
      <summary>
        <span className="assistant-icon"><MessageCircleQuestion size={19} aria-hidden="true" /></span>
        <span>
          <strong>Ask CareAxiom</strong>
          <small>Type a question in English, Bahasa Melayu, or Mandarin</small>
        </span>
        <ChevronDown className="assistant-chevron" size={18} aria-hidden="true" />
      </summary>
      <form onSubmit={ask} className="assistant-body">
        <label className="field">
          <span>Question</span>
          <textarea
            rows={2}
            maxLength={1200}
            aria-describedby={hintId}
            placeholder="Show emergency surgery documentation in Darbhanga within 25 km."
            value={question}
            disabled={asking}
            onChange={(event) => {
              setQuestion(event.target.value);
              setError("");
              setAnswer(null);
            }}
          />
        </label>
        <div className="assistant-actions">
          <button type="submit" className="primary-button" disabled={!question.trim() || asking}>
            {asking ? "Checking records…" : "Ask planner"}
          </button>
          <p className="assistant-note" id={hintId}>Leave out patient names and identifying details.</p>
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
