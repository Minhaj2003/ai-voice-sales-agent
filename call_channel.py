"""
Call channel interface.

The conversation engine only ever talks to a CallChannel. It doesn't know
or care whether that channel is your own microphone or a real phone line.
This is the piece that lets us build and demo everything for free today,
and plug in real telephony later by writing ONE new class -- nothing else
in the pipeline changes.

Every channel implementation must support these outcomes, because the
CRM has to record them regardless of how the call happened:
  - CONNECTED   : call went through, conversation can proceed
  - NO_ANSWER   : nobody picked up
  - VOICEMAIL   : hit voicemail/answering machine
  - FAILED      : technical failure (bad number, network, etc.)
"""
from abc import ABC, abstractmethod
from enum import Enum


class CallOutcome(str, Enum):
    CONNECTED = 'Connected'
    NO_ANSWER = 'No Answer'
    VOICEMAIL = 'Voicemail'
    FAILED = 'Failed'


class CallChannel(ABC):
    """Abstract interface every calling backend must implement."""

    @abstractmethod
    def dial(self, phone_number: str) -> CallOutcome:
        """Attempt to start a call. Returns the connection outcome."""
        raise NotImplementedError

    @abstractmethod
    def speak(self, text: str) -> None:
        """Send agent text out as audio to the other party."""
        raise NotImplementedError

    @abstractmethod
    def listen(self) -> str:
        """Block until the other party responds, return it as text."""
        raise NotImplementedError

    @abstractmethod
    def hangup(self) -> None:
        """End the call, release resources."""
        raise NotImplementedError


class SimulatedCallChannel(CallChannel):
    """
    Local text-in/text-out stand-in for a real phone call, used for
    console testing (see test_console.py). No audio, no telephony --
    proves the conversation logic works.

    A voice version of this same interface (mic + Piper/Whisper via
    Pipecat, with real interruption handling) is Stage 2 -- same class
    shape, `speak`/`listen` swapped for audio instead of input()/print().
    """

    def __init__(self, force_outcome: CallOutcome = None):
        self.force_outcome = force_outcome

    def dial(self, phone_number: str) -> CallOutcome:
        if self.force_outcome:
            return self.force_outcome
        print(f"[dialing {phone_number} ... simulated, always connects]")
        return CallOutcome.CONNECTED

    def speak(self, text: str) -> None:
        print(f"AGENT: {text}\n")

    def listen(self) -> str:
        return input('YOU: ')

    def hangup(self) -> None:
        print('[call ended]')


class RealPhoneCallChannel(CallChannel):
    """
    STUB. Not implemented -- this is the placeholder that shows where
    real telephony plugs in later (e.g. Twilio Media Streams + Pipecat).
    Intentionally raises until wired up, so it fails loudly instead of
    silently pretending to place a real call.
    """

    def __init__(self, telephony_config: dict):
        self.telephony_config = telephony_config

    def dial(self, phone_number: str) -> CallOutcome:
        raise NotImplementedError(
            'RealPhoneCallChannel is a stub. Wire up a telephony provider '
            '(e.g. Twilio Media Streams) here when a paid/verified line is available.'
        )

    def speak(self, text: str) -> None:
        raise NotImplementedError

    def listen(self) -> str:
        raise NotImplementedError

    def hangup(self) -> None:
        raise NotImplementedError


def get_channel(config: dict) -> CallChannel:
    """Factory: reads Config sheet's 'Call Channel' value and returns the right implementation."""
    mode = (config.get('Call Channel') or 'simulated').strip().lower()
    if mode == 'simulated':
        return SimulatedCallChannel()
    if mode == 'real':
        return RealPhoneCallChannel(telephony_config=config)
    raise ValueError(f"Unknown Call Channel mode: {mode}")
