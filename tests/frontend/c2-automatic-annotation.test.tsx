import React from "react";
import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { C2CustomDemoResponse } from "@j26/common/contracts";
import { AutomaticAnnotation } from "../../apps/counsellor-dashboard/app/c2-demo/AutomaticAnnotation";
import fixtures from "../fixtures/synthetic/c2-demo.json";

test.each(["COMPLETED", "PARTIAL", "ABSTAINED", "SKIPPED_BLOCKED", "UNAVAILABLE", "FAILED"] as const)("renders actual automatic state %s without human approval", status => {
  const result = structuredClone(fixtures.results.english) as unknown as C2CustomDemoResponse;
  result.records[0].automatic_annotation = {
    status, reasons: ["provisional_scores_not_accuracy"], emotion: status === "COMPLETED" ? ["sadness"] : [], wellbeing: [], scores: {},
    input_sha256: "a".repeat(64), method: "c2-auto-nli-v1", vocabulary_version: "c2-provisional-vocabulary-v1",
    model_id: "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli", model_revision: "0a71e92a985b6e1ad1828cf67ce9c459639c1dca",
    language: "english", code_mixing: "NOT_INFERRED", human_reviewed: false,
  };
  const { rerender } = render(<AutomaticAnnotation result={result} />);
  expect(screen.getByText(status.toLowerCase().replaceAll("_", " "))).toBeVisible();
  if (status === "COMPLETED") expect(screen.getByText("sadness")).toBeVisible();
  rerender(<AutomaticAnnotation result={null} />);
  expect(screen.getByText("Not run.")).toBeVisible();
  expect(screen.queryByText("sadness")).not.toBeInTheDocument();
});

test("partial field status separates actual suggestions from abstained diagnostic candidates", () => {
  const result = structuredClone(fixtures.results.english) as unknown as C2CustomDemoResponse;
  result.records[0].automatic_annotation = {
    status: "PARTIAL", reasons: [], emotion: [], wellbeing: ["sleep-or-energy"],
    field_statuses: { emotion: "ABSTAINED", wellbeing: "SUGGESTED" },
    scores: { emotion: { sadness: 0.4 } }, nli_probabilities: { emotion: { sadness: { entailment: 0.1, neutral: 0.8, contradiction: 0.1 } } },
    input_sha256: "a".repeat(64), method: "c2-auto-nli-v1.1-status", vocabulary_version: "c2-provisional-vocabulary-v1",
    model_id: "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli", model_revision: "0a71e92a985b6e1ad1828cf67ce9c459639c1dca", language: "english", code_mixing: "NOT_INFERRED", human_reviewed: false,
  };
  render(<AutomaticAnnotation result={result} />);
  expect(screen.getByText("Emotion · abstained")).toBeVisible();
  expect(screen.getByText("Wellbeing indicator · suggested")).toBeVisible();
  expect(screen.getByText("sleep or energy")).toBeVisible();
  expect(screen.queryByText("sadness")).not.toBeInTheDocument();
  for (const diagnostic of screen.getAllByText(/"sadness"/)) expect(diagnostic).not.toBeVisible();
});
