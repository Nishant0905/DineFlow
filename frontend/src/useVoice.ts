import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, type Capability, type ConsentReport, type Lang, type LanguageMode, type Transcript } from './data'

type SpeechResult = { isFinal: boolean; 0: { transcript: string; confidence: number } }
type BrowserSpeech = {
  lang: string
  continuous: boolean
  interimResults: boolean
  start(): void
  stop(): void
  abort(): void
  onresult: ((result: { results: ArrayLike<SpeechResult> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
}
const browser = window as Window & {
  SpeechRecognition?: new () => BrowserSpeech
  webkitSpeechRecognition?: new () => BrowserSpeech
}
const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition
export const browserSpeechAvailable = Boolean(Recognition)
const preferredVoice: Partial<Record<Lang, RegExp>> = {
  'en-IN': /\b(?:Tara|Veena)\b/i,
  'hi-IN': /\bLekha\b/i,
  'kn-IN': /\bSoumya\b/i,
}
export type Playback = {
  language: Lang
  source: 'server' | 'browser' | 'none'
  provider: string | null
  model: string | null
  voice: string | null
  cache: string | null
  fallbackReason: string | null
  text: string
  at: number
}
const playbackLog: Playback[] = []
/** What was actually played, for the voice diagnostics view and the browser tests (window.__dineflowPlayback). */
function publishPlayback(entry: Playback) {
  playbackLog.push(entry)
  if (playbackLog.length > 50) playbackLog.shift()
  ;(window as Window & { __dineflowPlayback?: Playback[] }).__dineflowPlayback = playbackLog
  window.dispatchEvent(new CustomEvent<Playback>('dineflow-playback', { detail: entry }))
}
type Phase = 'ready' | 'requesting' | 'listening' | 'processing' | 'responding' | 'error'

function upload(
  blob: Blob,
  mode: LanguageMode,
  session: string | null,
  diagnostics: boolean,
  interruption: string | undefined,
  xhr: XMLHttpRequest,
  progress: (p: number | null) => void,
): Promise<Transcript> {
  return new Promise((resolve, reject) => {
    const data = new FormData()
    data.append('audio', blob, 'recording')
    data.append('language', mode)
    if (session) data.append('session_id', session)
    if (interruption) data.append('interruption_id', interruption)
    if (diagnostics) data.append('diagnostics', 'true')
    xhr.open('POST', '/api/v1/speech/transcribe')
    xhr.responseType = 'json'
    xhr.timeout = 200_000
    xhr.upload.onprogress = (event) =>
      progress(event.lengthComputable ? Math.round((event.loaded / event.total) * 100) : null)
    xhr.upload.onload = () => progress(null)
    xhr.onload = () =>
      xhr.status === 200 && xhr.response
        ? resolve(xhr.response)
        : reject(
            new ApiError(xhr.response?.detail ?? '', xhr.response?.code ?? 'speech_failed', xhr.status,
              xhr.response?.consent_report),
          )
    xhr.onerror = () => reject(new ApiError('', 'network', 0))
    xhr.ontimeout = () => reject(new ApiError('', 'speech_timeout', 504))
    xhr.onabort = () => reject(new DOMException('Cancelled', 'AbortError'))
    xhr.send(data)
  })
}

export function useVoice(
  lang: Lang,
  mode: LanguageMode,
  session: string | null,
  diagnostics: boolean,
  cap: Capability | null,
  onTranscript: (value: Transcript, source: 'local' | 'browser') => Promise<void>,
  beforeRecording: () => Promise<string | undefined>,
) {
  const [phase, setPhase] = useState<Phase>('ready')
  const [error, setError] = useState('')
  // The consent report of the last refused recording (microphone evaluation view only).
  const [errorReport, setErrorReport] = useState<ConsentReport | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [progress, setProgress] = useState<number | null>(null)
  const [muted, setMuted] = useState(() => localStorage.getItem('dineflow-mute') === 'true')
  const [level, setLevel] = useState(0)
  const [processingSeconds, setProcessingSeconds] = useState(0)
  const [noVoice, setNoVoice] = useState(false)
  const active = useRef({
    generation: 0,
    timer: 0,
    quietSince: 0,
    recording: null as MediaRecorder | null,
    stream: null as MediaStream | null,
    recognition: null as BrowserSpeech | null,
    xhr: null as XMLHttpRequest | null,
    meter: null as AudioContext | null,
    utterance: null as SpeechSynthesisUtterance | null,
    playback: null as HTMLAudioElement | null,
    playbackUrl: '',
    playbackRequest: null as AbortController | null,
    speechId: 0,
    playbackTimer: 0,
  })
  const callback = useRef(onTranscript)
  callback.current = onTranscript
  const audio = active.current

  const stopSpeech = useCallback(() => {
    audio.speechId++
    clearTimeout(audio.playbackTimer)
    if (audio.utterance || audio.playback || window.speechSynthesis?.speaking) audio.quietSince = performance.now()
    audio.utterance = null
    audio.playbackRequest?.abort()
    audio.playbackRequest = null
    audio.playback?.pause()
    audio.playback = null
    if (audio.playbackUrl) URL.revokeObjectURL(audio.playbackUrl)
    audio.playbackUrl = ''
    window.speechSynthesis?.cancel()
    setPhase((p) => (p === 'responding' ? 'ready' : p))
  }, [audio])

  const stopMeter = useCallback(() => {
    if (audio.meter) void audio.meter.close().catch(() => {})
    audio.meter = null
    setLevel(0)
  }, [audio])

  const cancel = useCallback(() => {
    audio.generation++
    clearInterval(audio.timer)
    if (audio.recording?.state === 'recording') audio.recording.stop()
    audio.recording = null
    audio.stream?.getTracks().forEach((track) => track.stop())
    audio.stream = null
    audio.recognition?.abort()
    audio.recognition = null
    stopMeter()
    audio.xhr?.abort()
    audio.xhr = null
    stopSpeech()
    setProgress(null)
    setPhase('ready')
    setError('')
  }, [audio, stopMeter, stopSpeech])

  useEffect(() => {
    const hidden = () => {
      if (document.hidden) cancel()
    }
    document.addEventListener('visibilitychange', hidden)
    window.addEventListener('pagehide', cancel)
    return () => {
      document.removeEventListener('visibilitychange', hidden)
      window.removeEventListener('pagehide', cancel)
      cancel()
    }
  }, [audio, cancel])

  useEffect(() => {
    setProcessingSeconds(0)
    if (phase !== 'processing') return
    const start = performance.now()
    const clock = window.setInterval(
      () => setProcessingSeconds(Math.floor((performance.now() - start) / 1000)),
      250,
    )
    return () => clearInterval(clock)
  }, [phase])

  function fail(code: string, report: ConsentReport | null = null) {
    setErrorReport(report)
    setError(code)
    setPhase('error')
  }

  function speak(text: string, replyLanguage: Lang, force = false) {
    if (!force && muted) return
    stopSpeech()
    setNoVoice(false)
    const speechId = audio.speechId
    const current = () => audio.speechId === speechId
    const finished = (failed = false) => {
      if (!current()) return
      stopSpeech()
      setNoVoice(failed)
    }
    const base: Playback = {
      language: replyLanguage, source: 'none', provider: null, model: null, voice: null, cache: null,
      fallbackReason: null, text, at: Date.now(),
    }
    // The server's own voice (enhanced: Bulbul v3 "shubh" for every language; keyless: Piper for English, eSpeak NG
    // otherwise) is always tried first.
    // The browser's built-in speech is only a fallback, and the reason it was needed is recorded.
    const serverLocales = cap?.synthesis?.server_locales ?? cap?.synthesis?.locales ?? []

    function browserVoice(reason: string) {
      if (!current()) return
      const synth = window.speechSynthesis
      const voices = synth?.getVoices().filter((voice) => voice.localService) ?? []
      const target = replyLanguage.toLowerCase()
      const localeOf = (voice: SpeechSynthesisVoice) => voice.lang.toLowerCase().replaceAll('_', '-')
      const selected = voices.find((voice) => localeOf(voice) === target && preferredVoice[replyLanguage]?.test(voice.name))
        ?? voices.find((voice) => localeOf(voice) === target)
        ?? voices.find((voice) => localeOf(voice).split('-')[0] === target.split('-')[0])
      if (!synth || !selected) {
        publishPlayback({ ...base, fallbackReason: `${reason}; no browser voice` })
        finished(true)
        return
      }
      publishPlayback({ ...base, source: 'browser', provider: 'browser speechSynthesis', voice: selected.name,
                        fallbackReason: reason })
      const utterance = new SpeechSynthesisUtterance(text)
      audio.utterance = utterance
      utterance.lang = replyLanguage
      utterance.voice = selected
      const failed = () => {
        if (!current() || audio.utterance !== utterance) return
        utterance.onend = utterance.onerror = null
        audio.utterance = null
        synth.cancel()
        finished(true)
      }
      utterance.onend = () => finished()
      utterance.onstart = () => {
        clearTimeout(audio.playbackTimer)
        audio.playbackTimer = window.setTimeout(failed, Math.max(15000, text.length * 160))
      }
      utterance.onerror = failed
      setPhase('responding')
      audio.playbackTimer = window.setTimeout(failed, 1800)
      try {
        synth.speak(utterance)
      } catch {
        failed()
      }
    }

    async function playServer() {
      setPhase('responding')
      const request = new AbortController()
      audio.playbackRequest = request
      let reason = 'server_audio_failed'
      try {
        const response = await fetch('/api/v1/speech/synthesize', {
          method: 'POST',
          signal: AbortSignal.any([request.signal, AbortSignal.timeout(12000)]),
          headers: { 'Content-Type': 'application/json' },
          // The session lets the administrator-only Intelligence Inspector attribute the voice to this turn.
          body: JSON.stringify({ text, language: replyLanguage, ...(session ? { session_id: session } : {}) }),
        })
        if (!response.ok) {
          reason = `server_http_${response.status}`
          throw new Error(reason)
        }
        const header = (name: string) => response.headers.get(`X-DineFlow-TTS-${name}`) || null
        const info: Playback = {
          ...base, source: 'server', provider: header('Provider'), model: header('Model'), voice: header('Voice'),
          cache: header('Cache'), fallbackReason: header('Fallback'),
        }
        const blob = await response.blob()
        if (!current()) return
        audio.playbackUrl = URL.createObjectURL(blob)
        const player = new Audio(audio.playbackUrl)
        audio.playback = player
        player.onplaying = () => {
          if (!current()) return
          setPhase('responding')
          publishPlayback({ ...info, at: Date.now() })
        }
        player.onended = () => finished()
        player.onerror = () => {
          if (current() && audio.playback === player) browserVoice('server_audio_decode_error')
        }
        reason = 'server_audio_play_blocked'
        await player.play()
      } catch (e) {
        if (!current() || request.signal.aborted) return
        if (e instanceof DOMException && e.name === 'TimeoutError') reason = 'server_audio_timeout'
        audio.playback = null
        browserVoice(reason)
      }
    }

    if (serverLocales.includes(replyLanguage)) void playServer()
    else browserVoice(`server_has_no_voice_for_${replyLanguage}`)
  }

  function stopRecording() {
    clearInterval(audio.timer)
    if (audio.recording?.state === 'recording') audio.recording.stop()
    audio.stream?.getTracks().forEach((track) => track.stop())
    audio.stream = null
    stopMeter()
    audio.recognition?.stop()
    setPhase('processing')
  }

  async function start(external: boolean, autoSend = false) {
    if (['requesting', 'processing'].includes(phase)) return
    if (phase === 'listening') {
      stopRecording()
      return
    }
    stopSpeech()
    setError('')
    setElapsed(0)
    setPhase('requesting')
    const generation = ++audio.generation
    const current = () => audio.generation === generation
    let interruption: string | undefined
    try {
      interruption = await beforeRecording()
    } catch {
      if (current()) fail('interruption_unconfirmed')
      return
    }
    if (!current()) return
    if (performance.now() - audio.quietSince < 380 || window.speechSynthesis?.speaking) {
      await new Promise((resolve) => setTimeout(resolve, 400))
    }
    if (!current()) return
    if (window.speechSynthesis?.speaking) {
      setPhase('responding')
      return
    }
    const max = cap?.max_audio_seconds ?? 30
    const limitTimer = (sample?: () => number) => {
      const start = performance.now()
      clearInterval(audio.timer)
      let voicedSamples = 0
      let lastVoice = 0
      audio.timer = window.setInterval(() => {
        if (!current() || document.hidden) return
        const seconds = (performance.now() - start) / 1000
        setElapsed(Math.floor(seconds))
        if (sample) {
          const rms = sample()
          setLevel(Math.min(1, rms * 9))
          if (rms >= 0.018) {
            voicedSamples++
            lastVoice = seconds
          }
        }
        if (autoSend && voicedSamples < 3 && seconds >= 7) {
          cancel()
          fail('no_speech')
        } else if (
          seconds >= Math.max(1, max - 0.5) ||
          (autoSend && voicedSamples >= 3 && seconds - lastVoice >= 1.6)
        ) {
          stopRecording()
        }
      }, 100)
    }
    if (external && Recognition) {
      try {
        const recognition = new Recognition()
        audio.recognition = recognition
        recognition.lang = lang
        recognition.continuous = false
        recognition.interimResults = false
        let delivered = false
        recognition.onresult = (event) => {
          const result = Array.from(event.results).find((r) => r.isFinal)?.[0]
          if (!current() || !result?.transcript.trim()) return
          delivered = true
          clearInterval(audio.timer)
          setPhase('processing')
          void callback
            .current(
              {
                transcript: result.transcript,
                needs_review: result.confidence < 0.6,
                confirmation_confident: result.confidence >= 0.85,
                interruption_id: interruption,
              },
              'browser',
            )
            .catch(() => {
              if (current()) fail('network')
            })
        }
        recognition.onerror = (event) => {
          if (current()) {
            delivered = true
            fail(event.error === 'not-allowed' ? 'micPermission' : 'speech_failed')
          }
        }
        recognition.onend = () => {
          if (!current()) return
          clearInterval(audio.timer)
          audio.recognition = null
          if (!delivered) fail('no_speech')
        }
        recognition.start()
        setPhase('listening')
        limitTimer()
      } catch {
        audio.recognition = null
        fail('micPermission')
      }
      return
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      fail('micUnsupported')
      return
    }
    if (!cap?.speech.available) {
      fail('speech_unavailable')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
      if (!current() || document.hidden) {
        stream.getTracks().forEach((track) => track.stop())
        if (current()) setPhase('ready')
        return
      }
      audio.stream = stream
      for (const track of stream.getAudioTracks()) {
        track.addEventListener('ended', () => {
          if (current() && audio.stream === stream) {
            cancel()
            fail('micPermission')
          }
        }, { once: true })
      }
      let sampleLevel: (() => number) | undefined
      if (typeof AudioContext !== 'undefined') {
        try {
          const context = new AudioContext()
          audio.meter = context
          const analyser = context.createAnalyser()
          analyser.fftSize = 1024
          context.createMediaStreamSource(stream).connect(analyser)
          const values = new Float32Array(analyser.fftSize)
          void context.resume().catch(() => {})
          sampleLevel = () => {
            analyser.getFloatTimeDomainData(values)
            return Math.sqrt(values.reduce((sum, value) => sum + value * value, 0) / values.length)
          }
        } catch {
          stopMeter()
        }
      }
      if (autoSend && !sampleLevel) {
        cancel()
        fail('micUnsupported')
        return
      }
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find((m) =>
        MediaRecorder.isTypeSupported(m),
      )
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      audio.recording = recorder
      const chunks: Blob[] = []
      let bytes = 0
      recorder.ondataavailable = (event) => {
        if (!event.data.size || !current()) return
        bytes += event.data.size
        if (bytes > cap.max_audio_bytes) {
          cancel()
          fail('too_large')
          return
        }
        chunks.push(event.data)
      }
      recorder.onerror = () => {
        if (current()) {
          cancel()
          fail('micPermission')
        }
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop())
        if (!current()) return
        clearInterval(audio.timer)
        stopMeter()
        audio.recording = null
        audio.stream = null
        if (!bytes) {
          fail('no_speech')
          return
        }
        try {
          const xhr = new XMLHttpRequest()
          audio.xhr = xhr
          setProgress(0)
          const result = await upload(new Blob(chunks, { type: recorder.mimeType }), mode, session, diagnostics,
            interruption, xhr, setProgress)
          if (current()) await callback.current(result, 'local')
        } catch (e) {
          if (current()) fail(e instanceof ApiError ? e.code : 'speech_failed', e instanceof ApiError ? (e.consentReport ?? null) : null)
        } finally {
          if (current()) {
            audio.xhr = null
            setProgress(null)
          }
        }
      }
      recorder.start(200)
      setPhase('listening')
      limitTimer(sampleLevel)
    } catch {
      audio.stream?.getTracks().forEach((track) => track.stop())
      audio.stream = null
      stopMeter()
      if (current()) fail('micPermission')
    }
  }

  function toggleMute() {
    if (!muted) stopSpeech()
    localStorage.setItem('dineflow-mute', String(!muted))
    setMuted(!muted)
  }

  return {
    phase,
    error,
    errorReport,
    elapsed,
    progress,
    level,
    processingSeconds,
    muted,
    noVoice,
    start,
    cancel,
    speak,
    stopSpeech,
    toggleMute,
    complete: () => setPhase((p) => (p === 'processing' ? 'ready' : p)),
  }
}
