/**
 * Utility for browser-based text-to-speech audio announcements
 * with specialized Indian vehicle registration plate phonetic formatting
 * and native Indian English / regional voice prioritization.
 */

let cachedVoices = [];
let activeUtterance = null;
let speechStatus = 'idle'; // 'idle' | 'speaking' | 'paused'
let playbackClauses = [];
let currentClauseIdx = 0;
let currentClauseCharIdx = 0;
let isTransitioning = false;
const statusListeners = new Set();
const PREFERRED_VOICE_KEY = 'roadguard_preferred_voice';

function notifyStatus(nextStatus) {
  speechStatus = nextStatus;
  statusListeners.forEach((cb) => {
    try {
      cb(nextStatus);
    } catch {
      // Ignore subscriber errors
    }
  });
}

function splitIntoClauses(text) {
  const raw = String(text || '').trim();
  if (!raw) return [];
  // Split only after 2+ alphanumeric chars so single-letter plate initials ("K. A.") stay together
  const parts = raw
    .split(/(?<=[a-z0-9]{2})\.\s+/i)
    .map((s) => s.trim())
    .filter(Boolean)
    .map((s) => (s.endsWith('.') ? s : `${s}.`));
  return parts.length > 0 ? parts : [raw];
}

// Cached voices loaded lazily upon request without top-level execution
export const speechUtil = {
  /**
   * Retrieves all available voices from the browser safely
   */
  getVoices() {
    if (typeof window === 'undefined' || !window.speechSynthesis) {
      return [];
    }
    try {
      if (cachedVoices.length > 0) return cachedVoices;
      const list = window.speechSynthesis.getVoices();
      if (Array.isArray(list) && list.length > 0) {
        cachedVoices = list;
      }
      return cachedVoices;
    } catch {
      return [];
    }
  },

  /**
   * Helper to check if a voice is Indian (English or regional)
   */
  isIndianVoice(voice) {
    if (!voice || typeof voice !== 'object') return false;
    const lang = String(voice.lang || '').toLowerCase().replace('_', '-');
    const name = String(voice.name || '').toLowerCase();
    return (
      lang === 'en-in' ||
      lang.startsWith('hi') ||
      lang.startsWith('kn') ||
      lang.startsWith('ta') ||
      lang.startsWith('te') ||
      lang.startsWith('mr') ||
      name.includes('india') ||
      name.includes('neerja') ||
      name.includes('prabhat') ||
      name.includes('heera') ||
      name.includes('ravi') ||
      name.includes('madhur') ||
      name.includes('swara') ||
      name.includes('gagan') ||
      name.includes('sapna') ||
      name.includes('veena') ||
      name.includes('rishi') ||
      name.includes('lekha')
    );
  },

  /**
   * Get user's preferred voice URI from localStorage
   */
  getPreferredVoiceURI() {
    try {
      if (typeof window === 'undefined') return '';
      return localStorage.getItem(PREFERRED_VOICE_KEY) || '';
    } catch {
      return '';
    }
  },

  /**
   * Save user's preferred voice URI
   */
  setPreferredVoice(voiceURI) {
    try {
      if (typeof window === 'undefined') return;
      localStorage.setItem(PREFERRED_VOICE_KEY, voiceURI);
    } catch {
      // Ignore localStorage write errors
    }
  },

  /**
   * Automatically select the best Indian English voice
   */
  findBestVoice() {
    try {
      const voices = this.getVoices();
      if (!Array.isArray(voices) || voices.length === 0) return null;

      const validVoices = voices.filter((v) => v && typeof v === 'object');
      if (validVoices.length === 0) return null;

      // 1. User explicitly selected voice
      const savedURI = this.getPreferredVoiceURI();
      if (savedURI) {
        const saved = validVoices.find(
          (v) => (v.voiceURI && v.voiceURI === savedURI) || (v.name && v.name === savedURI)
        );
        if (saved) return saved;
      }

      // 2. Default: Indian English Voices in priority order
      // Microsoft Neerja (Natural Female Indian)
      // Microsoft Prabhat (Natural Male Indian)
      // Microsoft Heera (Female Indian)
      // Microsoft Ravi (Male Indian)
      // Google English (India) / Apple Veena / Rishi / generic en-IN
      const indianVoice =
        validVoices.find((v) => String(v.name || '').includes('Neerja')) ||
        validVoices.find((v) => String(v.name || '').includes('Prabhat')) ||
        validVoices.find((v) => String(v.name || '').includes('Heera')) ||
        validVoices.find((v) => String(v.name || '').includes('Ravi')) ||
        validVoices.find((v) => String(v.lang || '').toLowerCase().replace('_', '-') === 'en-in') ||
        validVoices.find((v) => String(v.name || '').toLowerCase().includes('india')) ||
        validVoices.find((v) => this.isIndianVoice(v));

      if (indianVoice) return indianVoice;

      // 3. Fallback to standard English voice
      return (
        validVoices.find((v) => String(v.lang || '').toLowerCase().startsWith('en')) ||
        validVoices[0] ||
        null
      );
    } catch (e) {
      console.warn('findBestVoice error:', e);
      return null;
    }
  },

  /**
   * Formats an alphanumeric Indian registration plate into a clear phonetic
   * representation so that Web Speech API pronounces every letter and digit distinctly
   * (e.g. "K. A., 0 1, A. B., 1 2 3 4" instead of "ka zero one...")
   */
  formatPlateForSpeech(plate) {
    if (!plate) return '';
    const clean = String(plate).toUpperCase().replace(/[^A-Z0-9]/g, '');

    // Standard Indian plate: 2 letters (state), 1-2 digits (RTO), optional 1-3 letters (series), 1-4 digits
    // e.g. KA01AB1234, HR71H0003, DL04CC9999, KA53Z9000
    const stdMatch = clean.match(/^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{1,4})$/);
    if (stdMatch) {
      const state = stdMatch[1].split('').map((c) => `${c}.`).join(' ');
      const rto = stdMatch[2].split('').join(' ');
      const series = stdMatch[3] ? stdMatch[3].split('').map((c) => `${c}.`).join(' ') : '';
      const num = stdMatch[4].split('').join(' ');
      return [state, rto, series, num].filter(Boolean).join(', ');
    }

    // Bharat (BH) series: 2 digits (year), BH, 4 digits, 1-2 letters
    // e.g. 22BH9988AA
    const bhMatch = clean.match(/^(\d{2})(BH)(\d{4})([A-Z]{1,2})$/);
    if (bhMatch) {
      const yr = bhMatch[1].split('').join(' ');
      const bh = 'B. H.';
      const num = bhMatch[3].split('').join(' ');
      const series = bhMatch[4].split('').map((c) => `${c}.`).join(' ');
      return [yr, bh, num, series].join(', ');
    }

    // Generic fallback: format all letters with period and space digits
    return clean
      .split('')
      .map((c) => (/[A-Z]/.test(c) ? `${c}.` : c))
      .join(' ');
  },

  /**
   * Current playback status: 'idle' | 'speaking' | 'paused'
   */
  getStatus() {
    return speechStatus;
  },

  /**
   * Subscribe to playback status changes ('idle' | 'speaking' | 'paused')
   */
  subscribe(listener) {
    statusListeners.add(listener);
    return () => statusListeners.delete(listener);
  },

  /**
   * Internal helper to speak remaining clauses starting from (clauseIdx, charOffset).
   * Uses fresh utterances instead of Chromium's unreliable native pause/resume.
   */
  _speakFrom(clauseIdx, charOffset = 0) {
    if (typeof window === 'undefined' || !window.speechSynthesis) return;

    if (clauseIdx >= playbackClauses.length) {
      activeUtterance = null;
      playbackClauses = [];
      currentClauseIdx = 0;
      currentClauseCharIdx = 0;
      notifyStatus('idle');
      return;
    }

    const fullClause = playbackClauses[clauseIdx];
    const safeOffset = Math.max(0, Math.min(charOffset, fullClause.length));
    const slice = fullClause.slice(safeOffset).trim();
    if (!slice) {
      this._speakFrom(clauseIdx + 1, 0);
      return;
    }

    try {
      isTransitioning = true;
      window.speechSynthesis.cancel();
      isTransitioning = false;

      const utterance = new SpeechSynthesisUtterance(slice);
      utterance.rate = 0.95;
      utterance.pitch = 1.0;
      utterance.lang = 'en-IN';

      const chosenVoice = this.findBestVoice();
      if (chosenVoice) {
        utterance.voice = chosenVoice;
      }

      utterance.onstart = () => {
        if (activeUtterance === utterance) {
          notifyStatus('speaking');
        }
      };
      utterance.onboundary = (event) => {
        if (activeUtterance === utterance && typeof event.charIndex === 'number') {
          currentClauseCharIdx = safeOffset + event.charIndex;
        }
      };
      utterance.onend = () => {
        if (isTransitioning || activeUtterance !== utterance || speechStatus === 'paused') {
          return;
        }
        currentClauseIdx = clauseIdx + 1;
        currentClauseCharIdx = 0;
        this._speakFrom(currentClauseIdx, 0);
      };
      utterance.onerror = () => {
        if (isTransitioning || activeUtterance !== utterance || speechStatus === 'paused') {
          return;
        }
        activeUtterance = null;
        playbackClauses = [];
        currentClauseIdx = 0;
        currentClauseCharIdx = 0;
        notifyStatus('idle');
      };

      currentClauseIdx = clauseIdx;
      currentClauseCharIdx = safeOffset;
      activeUtterance = utterance;
      notifyStatus('speaking');
      window.speechSynthesis.speak(utterance);
    } catch (e) {
      activeUtterance = null;
      notifyStatus('idle');
      console.warn('Speech synthesis error:', e);
    }
  },

  /**
   * Speak a text string using the browser's native SpeechSynthesis API
   */
  speak(text) {
    if (typeof window === 'undefined' || !window.speechSynthesis) {
      console.warn('Speech synthesis not supported in this browser.');
      return;
    }

    playbackClauses = splitIntoClauses(text);
    currentClauseIdx = 0;
    currentClauseCharIdx = 0;
    if (playbackClauses.length === 0) {
      notifyStatus('idle');
      return;
    }

    this._speakFrom(0, 0);
  },

  /**
   * Pause the active voice alert cleanly without hitting Chromium resume freeze bugs
   */
  pause() {
    if (typeof window === 'undefined' || !window.speechSynthesis) return;
    if (speechStatus !== 'speaking') return;
    try {
      // Mark paused BEFORE cancel() so onend/onerror ignores the interruption
      notifyStatus('paused');
      isTransitioning = true;
      window.speechSynthesis.cancel();
      isTransitioning = false;
      activeUtterance = null;
    } catch (e) {
      isTransitioning = false;
      console.warn('Speech pause error:', e);
    }
  },

  /**
   * Resume a paused voice alert from the saved clause/word offset
   */
  resume() {
    if (typeof window === 'undefined' || !window.speechSynthesis) return;
    if (speechStatus !== 'paused' || playbackClauses.length === 0) return;
    try {
      this._speakFrom(currentClauseIdx, currentClauseCharIdx);
    } catch (e) {
      console.warn('Speech resume error:', e);
    }
  },

  /**
   * Toggle between paused and speaking states
   */
  togglePauseResume() {
    if (this.getStatus() === 'paused') {
      this.resume();
    } else if (this.getStatus() === 'speaking') {
      this.pause();
    }
  },

  /**
   * Generates a clear, audible compliance report for field officers
   */
  announceVehicle(vehicle) {
    if (!vehicle || !vehicle.registration_number) return;

    const rawPlate = vehicle.registration_number;
    const spokenPlate = this.formatPlateForSpeech(rawPlate);

    const insStatus = vehicle.documents?.insurance?.status;
    const pucStatus = vehicle.documents?.puc?.status;
    const rcStatus = vehicle.documents?.rc?.status;
    const taxStatus = vehicle.documents?.road_tax?.status;

    let message = `Vehicle ${spokenPlate} verified. `;
    if (rcStatus === 'expired') message += `Registration certificate expired. `;
    if (insStatus === 'expired') message += `Insurance expired. `;
    if (pucStatus === 'expired') message += `Pollution certificate expired. `;
    if (taxStatus === 'pending') message += `Road tax pending. `;
    if (
      insStatus === 'valid' &&
      pucStatus === 'valid' &&
      taxStatus === 'paid' &&
      rcStatus === 'valid'
    ) {
      message += `All documents are valid. `;
    }

    this.speak(message);
  },

  stop() {
    isTransitioning = true;
    activeUtterance = null;
    playbackClauses = [];
    currentClauseIdx = 0;
    currentClauseCharIdx = 0;
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try {
        window.speechSynthesis.cancel();
      } catch (e) {
        // Safe ignore
      }
    }
    isTransitioning = false;
    notifyStatus('idle');
  }
};
