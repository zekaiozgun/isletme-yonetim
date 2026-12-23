'use client';

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: {
    length: number;
    [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

declare global {
  interface Window {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  }
}

const AUTO_SPEAK_STORAGE_KEY = 'herd_assistant_auto_speak';
const MAX_SPOKEN_CHARS = 900;

function isMarkdownTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('|') || !trimmed.includes('-')) return false;
  const cells = trimmed
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => c.trim());
  return cells.length > 0 && cells.every((cell) => /^:?-{2,}:?$/.test(cell));
}

/**
 * Markdown cevabı sesli okumaya uygun düz Türkçe metne çevirir.
 * Büyük tabloları hücre hücre okumak yerine kısa bir yönlendirme cümlesiyle özetler.
 */
export function prepareTextForSpeech(markdown: string): string {
  const lines = markdown.split('\n');
  const out: string[] = [];
  let tableMentioned = false;

  let i = 0;
  while (i < lines.length) {
    const trimmed = lines[i].trim();

    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      isMarkdownTableSeparator(lines[i + 1])
    ) {
      i += 2;
      while (i < lines.length && lines[i].trim().includes('|')) {
        i += 1;
      }
      if (!tableMentioned) {
        out.push('Ayrıntılar ekrandaki tabloda yer alıyor.');
        tableMentioned = true;
      }
      continue;
    }

    if (trimmed) {
      const cleaned = trimmed
        .replace(/^#{1,6}\s+/, '')
        .replace(/^[-*•]\s+/, '')
        .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
        .replace(/\*\*([^*]+)\*\*/g, '$1')
        .replace(/\*([^*]+)\*/g, '$1')
        .replace(/`([^`]+)`/g, '$1')
        .trim();
      if (cleaned) out.push(cleaned);
    }

    i += 1;
  }

  const joined = out.join(' ').replace(/\s+/g, ' ').trim();
  if (joined.length <= MAX_SPOKEN_CHARS) return joined;

  const sliced = joined.slice(0, MAX_SPOKEN_CHARS);
  const lastPeriod = Math.max(sliced.lastIndexOf('.'), sliced.lastIndexOf('!'), sliced.lastIndexOf('?'));
  if (lastPeriod > MAX_SPOKEN_CHARS * 0.5) {
    return `${sliced.slice(0, lastPeriod + 1)} Devamı ekranda yer alıyor.`;
  }
  return `${sliced.trim()}... Devamı ekranda yer alıyor.`;
}

function mapRecognitionError(code: string): string | null {
  switch (code) {
    case 'aborted':
      return null;
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Mikrofon izni verilmedi. Tarayıcı ayarlarından mikrofon iznini açabilirsiniz.';
    case 'no-speech':
      return 'Ses algılanamadı. Mikrofona yakın konuşup tekrar deneyin.';
    case 'audio-capture':
      return 'Mikrofon bulunamadı veya başka bir uygulama tarafından kullanılıyor.';
    case 'network':
      return 'Ses tanıma servisine ulaşılamadı. İnternet bağlantınızı kontrol edin.';
    default:
      return 'Sesli komut başlatılamadı. Tekrar deneyin.';
  }
}

function pickTurkishVoice(synth: SpeechSynthesis): SpeechSynthesisVoice | null {
  const voices = synth.getVoices();
  if (!voices.length) return null;
  const exact = voices.find((v) => v.lang.toLowerCase() === 'tr-tr');
  if (exact) return exact;
  return voices.find((v) => v.lang.toLowerCase().startsWith('tr')) ?? null;
}

export interface UseHerdVoiceOptions {
  onTranscript: (text: string) => void;
}

export interface HerdVoiceController {
  canListen: boolean;
  canSpeak: boolean;
  isListening: boolean;
  speakingId: number | null;
  autoSpeak: boolean;
  voiceError: string | null;
  toggleListening: (existingText?: string) => void;
  stopListening: () => void;
  speak: (messageId: number, rawText: string) => void;
  stopSpeaking: () => void;
  stopAll: () => void;
  toggleAutoSpeak: () => void;
  clearVoiceError: () => void;
}

const noopSubscribe = () => () => {};
const getCanListenSnapshot = () =>
  typeof window !== 'undefined' &&
  Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
const getCanSpeakSnapshot = () =>
  typeof window !== 'undefined' &&
  'speechSynthesis' in window &&
  typeof window.SpeechSynthesisUtterance !== 'undefined';
const getServerFalse = () => false;

function readSavedAutoSpeak(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    return window.localStorage.getItem(AUTO_SPEAK_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

/**
 * Sürü Asistanı için tarayıcı tabanlı (0 TL, sıfır sunucu yükü) modüler ses kontrolcüsü.
 * Web Speech API (SpeechRecognition + SpeechSynthesis) kullanır; desteklemeyen
 * tarayıcılarda sessizce devre dışı kalır.
 */
export function useHerdVoice({ onTranscript }: UseHerdVoiceOptions): HerdVoiceController {
  const canListen = useSyncExternalStore(noopSubscribe, getCanListenSnapshot, getServerFalse);
  const canSpeak = useSyncExternalStore(noopSubscribe, getCanSpeakSnapshot, getServerFalse);
  const [isListening, setIsListening] = useState(false);
  const [speakingId, setSpeakingId] = useState<number | null>(null);
  const [autoSpeak, setAutoSpeak] = useState<boolean>(readSavedAutoSpeak);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const onTranscriptRef = useRef(onTranscript);
  const prefixTextRef = useRef('');

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  useEffect(() => {
    if (typeof window === 'undefined') return;

    if (canSpeak) {
      // Chrome ses listesini asenkron yükler; önceden tetikleyelim
      window.speechSynthesis.getVoices();
    }

    return () => {
      try {
        recognitionRef.current?.abort();
      } catch {
        // yoksay
      }
      if (canSpeak) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          // yoksay
        }
      }
    };
  }, [canSpeak]);

  const stopSpeaking = useCallback(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // yoksay
    }
    setSpeakingId(null);
  }, []);

  const stopListening = useCallback(() => {
    const rec = recognitionRef.current;
    if (!rec) return;
    try {
      rec.stop();
    } catch {
      // yoksay
    }
    setIsListening(false);
  }, []);

  const stopAll = useCallback(() => {
    stopListening();
    stopSpeaking();
    setVoiceError(null);
  }, [stopListening, stopSpeaking]);

  const speak = useCallback(
    (messageId: number, rawText: string) => {
      if (typeof window === 'undefined' || !canSpeak) return;

      // Aynı mesaj çalıyorsa durdur
      if (speakingId === messageId) {
        stopSpeaking();
        return;
      }

      stopListening();
      const synth = window.speechSynthesis;
      try {
        synth.cancel();
      } catch {
        // yoksay
      }

      const spokenText = prepareTextForSpeech(rawText);
      if (!spokenText) return;

      const utterance = new window.SpeechSynthesisUtterance(spokenText);
      utterance.lang = 'tr-TR';
      utterance.rate = 1.02;
      utterance.pitch = 1.0;

      const trVoice = pickTurkishVoice(synth);
      if (trVoice) utterance.voice = trVoice;

      utterance.onstart = () => setSpeakingId(messageId);
      utterance.onend = () => setSpeakingId((prev) => (prev === messageId ? null : prev));
      utterance.onerror = () => setSpeakingId((prev) => (prev === messageId ? null : prev));

      setSpeakingId(messageId);
      try {
        synth.speak(utterance);
      } catch {
        setSpeakingId(null);
      }
    },
    [canSpeak, speakingId, stopListening, stopSpeaking]
  );

  const toggleListening = useCallback(
    (existingText = '') => {
      if (typeof window === 'undefined' || !canListen) return;

      if (isListening) {
        stopListening();
        return;
      }

      const Ctor = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!Ctor) return;

      stopSpeaking();
      setVoiceError(null);
      prefixTextRef.current = existingText.trim();

      const rec = new Ctor();
      rec.lang = 'tr-TR';
      rec.continuous = false;
      rec.interimResults = true;
      rec.maxAlternatives = 1;

      rec.onstart = () => {
        setIsListening(true);
      };

      rec.onresult = (event) => {
        let combined = '';
        for (let i = 0; i < event.results.length; i += 1) {
          const item = event.results[i];
          if (item && item[0]?.transcript) {
            combined += item[0].transcript;
          }
        }
        const cleanTranscript = combined.trim();
        if (!cleanTranscript) return;

        const merged = prefixTextRef.current
          ? `${prefixTextRef.current} ${cleanTranscript}`
          : cleanTranscript;
        onTranscriptRef.current(merged);
      };

      rec.onerror = (event) => {
        const msg = mapRecognitionError(event.error);
        if (msg) setVoiceError(msg);
        setIsListening(false);
      };

      rec.onend = () => {
        setIsListening(false);
        recognitionRef.current = null;
      };

      recognitionRef.current = rec;
      try {
        rec.start();
      } catch {
        setIsListening(false);
        recognitionRef.current = null;
        setVoiceError('Mikrofon başlatılamadı. Tekrar deneyin.');
      }
    },
    [canListen, isListening, stopListening, stopSpeaking]
  );

  const toggleAutoSpeak = useCallback(() => {
    setAutoSpeak((prev) => {
      const next = !prev;
      if (!next) stopSpeaking();
      try {
        window.localStorage.setItem(AUTO_SPEAK_STORAGE_KEY, next ? '1' : '0');
      } catch {
        // yoksay
      }
      return next;
    });
  }, [stopSpeaking]);

  const clearVoiceError = useCallback(() => {
    setVoiceError(null);
  }, []);

  return {
    canListen,
    canSpeak,
    isListening,
    speakingId,
    autoSpeak,
    voiceError,
    toggleListening,
    stopListening,
    speak,
    stopSpeaking,
    stopAll,
    toggleAutoSpeak,
    clearVoiceError,
  };
}
