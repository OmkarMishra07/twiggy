import { useEffect, useRef, useState } from 'react'

type Recognition = {
  lang: string
  start(): void
  abort(): void
  onresult: (event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void
  onerror: (event: { error: string }) => void
  onend: () => void
}
type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition
  webkitSpeechRecognition?: new () => Recognition
}

const browser = window as SpeechWindow
const Recognizer = browser.SpeechRecognition ?? browser.webkitSpeechRecognition

export function useVoice() {
  const active = useRef<Recognition | null>(null)
  const [listening, setListening] = useState(false)
  const [notice, setNotice] = useState('')
  const [spoken, setSpoken] = useState(false)
  const enabled = useRef(false)
  const synth = window.speechSynthesis

  function stopListening() {
    const current = active.current
    active.current = null
    current?.abort()
    setListening(false)
  }

  useEffect(() => () => {
    const current = active.current
    active.current = null
    current?.abort()
    enabled.current = false
    synth?.cancel()
  }, [synth])

  function listen(onResult: (text: string) => void) {
    if (!Recognizer) return
    if (active.current) {
      stopListening()
      return
    }
    synth?.cancel()
    setNotice('')
    const recognition = new Recognizer()
    active.current = recognition
    recognition.lang = 'en-IN'
    recognition.onresult = event => {
      if (active.current !== recognition) return
      const text = event.results[0]?.[0]?.transcript.trim()
      if (text) onResult(text)
      else setNotice('No speech detected. Try again or type your message.')
      stopListening()
    }
    recognition.onerror = event => {
      if (active.current !== recognition) return
      setNotice(event.error === 'not-allowed'
        ? 'Allow microphone access in your browser, or type your message.'
        : 'Couldn’t hear you. Try again or type your message.')
      stopListening()
    }
    recognition.onend = () => {
      if (active.current === recognition) {
        active.current = null
        setListening(false)
      }
    }
    try {
      recognition.start()
      setListening(true)
    } catch {
      stopListening()
      setNotice('Microphone unavailable. Type your message instead.')
    }
  }

  function toggleSpeech() {
    enabled.current = !enabled.current
    setSpoken(enabled.current)
    if (!enabled.current) synth?.cancel()
  }

  function readReply(text: string) {
    if (!enabled.current || !synth) return
    synth.cancel()
    const utterance = new SpeechSynthesisUtterance(text.replaceAll('₹', 'rupees '))
    utterance.lang = 'en-IN'
    synth.speak(utterance)
  }

  return { listen, listening, notice, spoken, toggleSpeech, readReply,
    canListen: Boolean(Recognizer), canSpeak: Boolean(synth && window.SpeechSynthesisUtterance) }
}
