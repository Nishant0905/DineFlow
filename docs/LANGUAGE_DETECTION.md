# Language detection

Automatic is the browser default and the default on new API sessions. Manual English, Hindi and Kannada settings force the recognition and reply locale. An omitted language uses the persisted mode. Older sessions without mode metadata continue using their stored locale.

- The default image runs whisper.cpp v1.8.3 acoustic identification and routes English to Whisper Base and Hindi or Kannada to the corresponding IndicConformer decoder. When an unsupported label and the acoustic alternatives suggest Kannada, the router tries one Kannada decode. Only an exact read-only total or status phrase can proceed automatically from that recovery. Other recovered transcripts require review. The Whisper-only rollback uses Whisper's built-in Automatic mode.
- The conversation resolves reply language from explicit requests, Devanagari or Kannada script, romanized lexical cues, English cues and the acoustic decode label. A menu name or short ambiguous turn tends to retain the session language. English lexical switches require multiple cues. A new conversation can switch again on later substantive evidence.
- The interpretation weights are rules. They produce evidence labels such as `native_script` and `session_context`. The service supplies no inferred probability for them. Whisper probabilities are available with the diagnostic environment flag, which requests an extra computation. Code-mix status is a heuristic.
- A regional transcript can support final consent only after an order review and an exact affirmative corroborated by a sufficiently confident Whisper decode. Language recovery and browser speech cannot issue the consent receipt. The receipt is bound to the session, reviewed cart challenge, exact normalized phrase and expiry. Screen consent remains available.
- Speech rendering uses the same locale as the response. Voice fallback matches the intended language and can report unavailable playback.
- Automatic acoustic Kannada remains unreliable, and Hindi code-mixed routing and transcription also need improvement. Use the [benchmark results](ASR_BENCHMARK.md) to distinguish acoustic and text behavior. Manual override can assist recovery.

[whisper.cpp v1.8.3 inference server](https://github.com/ggml-org/whisper.cpp/blob/v1.8.3/examples/server/server.cpp)
