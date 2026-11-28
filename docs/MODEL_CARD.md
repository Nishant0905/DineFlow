# Model registry

| Candidate | Provenance | Integration |
|---|---|---|
| Whisper Base multilingual | OpenAI MIT-licensed weights with pinned GGML conversion, approximately 148 MB. whisper.cpp 1.8.3 on CPU. | Current Compose default. Model file and executable are packaged at build time. Manual language override supports forced decoding. |
| Whisper Small q5_1 | Pinned MIT Whisper conversion, approximately 190 MB. | Optional image build variant. Current comparison covers the English synthetic demonstration. |
| IndicConformer regional CTC | Public pinned sherpa-onnx export of MIT-licensed AI4Bharat IndicConformer, about 198 MB per locale with a common token file. | Packaged in the default image, loaded per locale on first use. Whisper acoustic identification selects the route. Final consent requires an exact affirmative with confidence-bearing Whisper corroboration because the CTC export has no confidence. |
| Whisper Base decoder LoRA | Experimental PEFT derivative. Model revision, data, seed, training and held-out results appear in the training report. | Evaluated in local Transformers. Retired from deployment consideration after a Kannada regression. No export or runtime checkpoint shipped. |
| Sparse Intent | Original sparse sentence-similarity classifier and repository-authored examples. | Loaded in process. Intent labels inform interpretation; deterministic code owns execution. |

[Training report](TRAINING_REPORT.md) · [Runtime ASR benchmark](ASR_BENCHMARK.md)
