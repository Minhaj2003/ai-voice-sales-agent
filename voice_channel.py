"""
Voice version of the call channel. Same contract as SimulatedCallChannel
(text) -- agent_core.py and crm_excel.py never know the difference.

TTS: pyttsx3 (wraps Windows SAPI, no download, instant).
STT: faster-whisper (free, local, runs on CPU).
"""
import re
import pyttsx3
import sounddevice as sd
import numpy as np
from faster_whisper import WhisperModel
from call_channel import CallChannel, CallOutcome

RECORD_SECONDS = 6
SAMPLE_RATE = 16000

# strips role labels ("assistant", "AGENT:"), stage directions in
# parens/brackets, and markdown emphasis that should never be spoken aloud
_STAGE_DIRECTION = re.compile(r'\((?:[^)]*pause[^)]*|[^)]*laughs[^)]*)\)', re.IGNORECASE)
_ROLE_LABEL = re.compile(r'^\s*(assistant|agent|ai)\s*[:\-]?\s*\n?', re.IGNORECASE)
_MARKDOWN = re.compile(r'[*_`#]')


def clean_for_speech(text: str) -> str:
    text = _ROLE_LABEL.sub('', text)
    text = _STAGE_DIRECTION.sub('', text)
    text = _MARKDOWN.sub('', text)
    return re.sub(r'\s+', ' ', text).strip()


class VoiceCallChannel(CallChannel):
    def __init__(self):
        print('[loading whisper model - first run downloads it once, then it is offline]')
        self.stt_model = WhisperModel('base.en', device='cpu', compute_type='int8')

    def dial(self, phone_number: str) -> CallOutcome:
        print(f"[dialing {phone_number} ... simulated audio call, always connects]")
        return CallOutcome.CONNECTED

    def speak(self, text: str) -> None:
        text = clean_for_speech(text)
        print(f"AGENT: {text}")
        # fresh engine every call -- reusing one engine across multiple
        # say()/runAndWait() calls silently stops producing audio after
        # the first utterance on Windows SAPI (known pyttsx3 issue)
        engine = pyttsx3.init()
        engine.setProperty('rate', 175)
        engine.say(text)
        engine.runAndWait()
        engine.stop()

    def listen(self) -> str:
        input(f'\n[press Enter, then speak for up to {RECORD_SECONDS}s. Say "end call" to finish]\n')
        print('[recording...]')
        audio = sd.rec(int(RECORD_SECONDS * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype='float32')
        sd.wait()
        print('[transcribing...]')
        segments, _ = self.stt_model.transcribe(audio.flatten(), language='en')
        text = ' '.join(seg.text.strip() for seg in segments).strip()
        print(f'YOU (heard): {text}')
        return text if text else '[no speech detected]'

    def hangup(self) -> None:
        print('[call ended]')
