import { writeFileSync } from 'node:fs';
import { fit, probability, trainingPairs } from './model.ts';

const weights = fit(trainingPairs(1048, 1200));
const heldOut = trainingPairs(8326, 400);
const accuracy = heldOut.filter(({ features, label }) => Number(probability(features, weights) >= 0.5) === label).length / heldOut.length;
writeFileSync(new URL('./weights.json', import.meta.url), JSON.stringify(weights) + '\n');
console.log({ validationPairs: heldOut.length, accuracy: Number(accuracy.toFixed(3)) });
