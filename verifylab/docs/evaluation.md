# Model evaluation

The application uses [YuNet](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet) (MIT) for detection, [SFace](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_recognition_sface) (Apache-2.0) for 1:1 comparison and [MiniFASNet V2](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/tree/b6d5f04ad78778917853b25c778acef6d5626d15) (Apache-2.0) for single-frame presentation attack detection (PAD). Model preparation verifies source digests and installs the upstream license notices with the weights.

## Runtime and parity

A 150-iteration run on x86-64 used one CPU thread per backend, 20 warm-up iterations and 32 seeded synthetic tensors. The same checkpoint was used in both engines.

| Backend | p50 | p95 | Inferences/s |
| --- | ---: | ---: | ---: |
| PyTorch 2.10.0 CPU | 4.048 ms | 5.094 ms | 238.6 |
| ONNX Runtime 1.24.4 CPU | 1.965 ms | 2.356 ms | 498.1 |

The largest absolute logit difference was `3.34e-6`. A separate 60-iteration image-pipeline run included decoding, face detection, alignment, comparison and PAD. It measured 112.8 ms p50 and 134.4 ms p95 on two copies of the same public NASA sample photo from scikit-image. These timings measure sequential inference under the stated workload. Held-out labeled captures are required to measure predictive performance.

## Fine-tuning and held-out evaluation

Use consenting captures or a dataset licensed for your use case. Keep the manifest and media outside Git. Paths in a manifest are relative to the manifest's location. Put captures of a given subject into only one split, including frames from the same capture. Include both labels in each evaluated split. Keep device, lighting and presentation-type coverage representative of the intended deployment.

For PAD, use `split,subject,label,image` columns. The labels are `live` and `attack`. From the project directory with the model preparation environment active:

```sh
python -m tools.evaluate pad /path/to/pad.csv
python -m tools.fit_pad /path/to/pad.csv --output models/fitted-pad.onnx
python -m tools.evaluate pad /path/to/pad.csv --pad-model models/fitted-pad.onnx
```

For face comparison, use `split,reference_subject,selfie_subject,reference,selfie` columns. Equal subject IDs identify genuine pairs.

```sh
python -m tools.evaluate verify /path/to/pairs.csv
```

The evaluation selects a threshold on `validation` and reports FMR/FNMR for verification or APCER/BPCER for PAD on `test`. Capture failures are counted separately. Use the [NIST FRTE 1:1 methodology](https://pages.nist.gov/frvt/html/frvt11.html) and [NIST FATE PAD methodology](https://pages.nist.gov/frvt/html/frvt_pad.html) for metric definitions and external benchmarks.

The application runs the pinned baseline with provisional thresholds. A single uploaded frame provides a passive PAD signal. The observed score and the review disposition apply to that capture. Deployment decisions require calibration on the target capture workflow and external validation, including coverage for capture failures and presentation types.
