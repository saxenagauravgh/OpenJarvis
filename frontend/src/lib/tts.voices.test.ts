import { describe, expect, it } from 'vitest';
import { pickHindiVoice } from './tts';

const v = (name: string, lang: string, localService = true) =>
  ({ name, lang, localService, default: false, voiceURI: name }) as SpeechSynthesisVoice;

describe('Hindi voice choice', () => {
  it('keeps the Mac behaviour: first Hindi voice', () => {
    expect(pickHindiVoice([v('Rishi', 'en-IN'), v('Lekha', 'hi-IN')])?.name).toBe('Lekha');
  });
  it('prefers local Windows Hindi voices over online ones', () => {
    const voices = [
      v('Microsoft Swara Online (Natural) - Hindi (India)', 'hi-IN', false),
      v('Microsoft Kalpana - Hindi (India)', 'hi-IN'),
    ];
    expect(pickHindiVoice(voices)?.name).toBe('Microsoft Kalpana - Hindi (India)');
  });
  it('returns undefined when no Hindi voice exists', () => {
    expect(pickHindiVoice([v('Microsoft Heera - English (India)', 'en-IN')])).toBeUndefined();
  });
});
