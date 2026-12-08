export type Features = readonly [number, number, number, number];

export const sigmoid = (value: number) => 1 / (1 + Math.exp(-value));

// Synthetic labeled pairs include same-value distractors and correct payouts with abbreviated references.
export function trainingPairs(seed: number, size: number) {
  let state = seed;
  const random = () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return state / 2 ** 32;
  };
  return Array.from({ length: size }, (_, index) => {
    const positive = index % 2 === 0;
    const kind = random();
    const features: Features = positive
      ? [random() < 0.88 ? 1 : 0.70 + random() * 0.28, kind < 0.28 ? 0 : 1, 0.65 + random() * 0.35, 0.9 + random() * 0.1]
      : [kind < 0.18 ? 1 : random() * 0.85, random() < 0.04 ? 1 : 0, random() * 0.9, random() < 0.45 ? 1 : random() * 0.9];
    return { features, label: positive ? 1 : 0 };
  });
}

export function fit(pairs: ReturnType<typeof trainingPairs>) {
  const weights = [0, 0, 0, 0, 0];
  for (let round = 0; round < 900; round++) {
    const gradient = [0, 0, 0, 0, 0];
    for (const { features, label } of pairs) {
      const inputs = [1, ...features];
      const error = sigmoid(inputs.reduce((sum, value, i) => sum + value * weights[i]!, 0)) - label;
      inputs.forEach((value, i) => { gradient[i] = gradient[i]! + error * value; });
    }
    weights.forEach((value, i) => { weights[i] = value - 0.7 * gradient[i]! / pairs.length; });
  }
  return weights.map((value) => Number(value.toFixed(7)));
}

export function probability(features: Features, weights: readonly number[]) {
  return sigmoid(weights[0]! + features.reduce((sum, value, index) => sum + value * weights[index + 1]!, 0));
}
