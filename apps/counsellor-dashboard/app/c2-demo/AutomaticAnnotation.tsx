import type { C2CustomDemoResponse } from "@j26/common/contracts";

const readable = (label: string) => label.replaceAll("-", " ");

export function AutomaticAnnotation({ result }: { result: C2CustomDemoResponse | null }) {
  return <section className="card c2-full-width" aria-labelledby="automatic-annotation-title">
    <h2 id="automatic-annotation-title">Automatic annotation</h2>
    <p className="hint">Provisional automatic suggestions · not human-reviewed labels.</p>
    {!result?.records.length && <p>Not run.</p>}
    {result?.records.map(record => {
      const value = record.automatic_annotation;
      return <div key={record.record_id}>
        {!value ? <p>Annotation result unavailable.</p> : <>
          <p role={value.status === "FAILED" || value.status === "UNAVAILABLE" ? "alert" : "status"}><strong>{readable(value.status.toLowerCase().replaceAll("_", " "))}</strong></p>
          <dl><dt>Emotion{value.field_statuses?.emotion && ` · ${value.field_statuses.emotion.toLowerCase()}`}</dt><dd>{value.emotion.length ? value.emotion.map(readable).join(" · ") : "Uncertain / no label assigned"}</dd>
            <dt>Wellbeing indicator{value.field_statuses?.wellbeing && ` · ${value.field_statuses.wellbeing.toLowerCase()}`}</dt><dd>{value.wellbeing.length ? value.wellbeing.map(readable).join(" · ") : "Uncertain / no label assigned"}</dd></dl>
          <ul>{value.reasons.map(reason => <li key={reason}>{reason.replaceAll("_", " ")}</li>)}</ul>
          <details><summary>Annotation provenance</summary>
            <p>Method: {value.method} · Vocabulary: {value.vocabulary_version}</p>
            <p>Model: {value.model_id} · Revision: {value.model_revision}</p>
            <p>Normalized anonymized input SHA-256: {value.input_sha256}</p>
            <p>Language evidence: {value.language}. Detailed code-mixing: not inferred. Model scores are not measured accuracy. Dataset validation and release remain pending.</p>
            <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(value.scores, null, 2)}</pre>
            {value.nli_probabilities && <><p>Three-way NLI diagnostics: NLI neutral means insufficient entailment evidence, not the emotion label neutral. The active binary selection remains experimental; evaluated corrections failed retention criteria.</p><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(value.nli_probabilities, null, 2)}</pre></>}
          </details>
        </>}
      </div>;
    })}
  </section>;
}
