/**
 * The synthetic demonstration, as measured with `replicalab demo`: ten runs, seeds 0 to 9, in
 * the Docker sandbox. backend/tests/integration/test_benchmarks.py checks the published side.
 */
export const EXAMPLE = {
  runs: 10,
  tolerance: 0.02,
  metrics: [
    { label: "Accuracy", published: 0.8972, reproduced: 0.8865 },
    { label: "F1 (macro)", published: 0.8922, reproduced: 0.8808 },
    { label: "ROC-AUC", published: 0.9637, reproduced: 0.9574 },
  ],
} as const;
