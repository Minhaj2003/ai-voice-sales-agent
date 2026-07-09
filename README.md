# AI Voice Sales Agent (Excel CRM)

An AI-powered outbound sales agent that reads leads from an Excel sheet,
conducts a natural qualifying conversation by voice, and writes the
outcome (status, qualification, summary, objections, meeting time) back
into the same Excel file, which acts as the CRM.

Built entirely on free, open-source, locally-run tools — no paid APIs,
no cloud LLM costs, no paid telephony. See **Known Limitations** below
for the one honest tradeoff that comes with that constraint.

## Architecture

```
Leads Excel (CRM)
      |
      v
Orchestrator (run_call.py)
      |
      v
Conversation Engine  <---->  Call Channel
(LLM + script + KB)          (interface)
      |                           |
      v                           v
CRM update              +--------------------+
                         | Simulated (active) |
                         | Real phone (stub)  |
                         +--------------------+
```

The **Call Channel** is an abstract interface (`call_channel.py`) with
one job: hide how audio actually gets in and out of the conversation
from the conversation logic itself. Two implementations exist:

- `SimulatedCallChannel` — text-based, console in/out. Used to test
  conversation logic fast, with no audio dependencies at all.
- `VoiceCallChannel` — real audio in/out via local TTS/STT
  (`voice_channel.py`). Same interface, so `agent_core.py` and
  `crm_excel.py` never change when you swap between them.
- `RealPhoneCallChannel` — intentional stub. This is where a real
  telephony provider (e.g. Twilio Media Streams) plugs in later,
  once a paid/verified phone line exists. Raises `NotImplementedError`
  on purpose rather than silently pretending to work.

This design means going from "simulated" to "a real phone line" is
writing one new class, not rebuilding the pipeline.

## Tech stack

| Component | Tool | Why |
|---|---|---|
| Orchestration | Python (this repo); n8n Community Edition for scheduled batch runs | Free, self-hosted |
| Conversation LLM | Ollama running Llama 3.1 8B, local | Free, no API cost, runs offline after download |
| Speech-to-text | faster-whisper (`base.en`), local | Free, CPU-friendly |
| Text-to-speech | pyttsx3 (Windows SAPI voice) | Free, zero setup, instant — swap for Piper/Coqui XTTS-v2 for better quality |
| CRM | Excel via openpyxl | No database needed at this scale |
| Knowledge base | Flat sheet fed into the system prompt | Small enough not to need a vector DB |

## Files

- `crm_excel.py` — reads/writes the Excel CRM (Leads, Call_Log,
  Knowledge_Base, Qualification_Script, Config sheets).
- `agent_core.py` — builds the system prompt from CRM data, talks to
  Ollama, produces the structured JSON call summary.
- `call_channel.py` — the call channel interface + simulated/stub
  implementations.
- `voice_channel.py` — real voice implementation of the interface
  (TTS/STT), including text sanitization so the model's reply is never
  read aloud with stage directions or role labels.
- `run_call.py` — the actual runner. Dials a lead, handles No
  Answer/Voicemail/Failed/Wrong Number/Disconnected outcomes, runs the
  qualifying conversation, writes results back.
- `leads_crm.xlsx` — the CRM file itself, pre-loaded with dummy leads
  for testing.

## Scope coverage

Mapped against the original assignment scope:

- **Lead management** — `get_due_pending_leads()` filters to `Pending`
  status leads whose `Scheduled Call Time` has arrived; skips
  `Completed`/`Opted-Out`.
- **AI voice calling** — `VoiceCallChannel` handles real audio in/out;
  intro and purpose are generated from `Config` + lead data.
- **Sales conversation** — qualification questions come from the
  `Qualification_Script` sheet; objection/pricing answers come from
  `Knowledge_Base`; both are compiled into the system prompt.
- **Meeting booking** — the model is instructed to collect a specific
  date/time and reports it in the structured summary.
- **Call outcomes** — No Answer, Voicemail, Failed, Wrong Number, and
  Disconnected (auto-reschedule) are all handled as distinct states,
  not just success/failure.
- **Excel CRM update** — every field from the spec (Call Status, Lead
  Qualification, Conversation Summary, Customer Requirements,
  Objections Raised, Follow-up Date, Meeting Date & Time, Last
  Contacted Timestamp) is written after every call, plus a full
  `Call_Log` history.

## Setup

1. Install [Ollama](https://ollama.com), then:
   ```
   ollama pull llama3.1:8b
   ```
2. Install Python 3.11+, then:
   ```
   python -m pip install -r requirements.txt
   ```
3. Fill in your real company details in the `Config`,
   `Knowledge_Base`, and `Qualification_Script` sheets of
   `leads_crm.xlsx`.
4. Warm up the model once (makes the first call much faster):
   ```
   ollama run llama3.1:8b
   ```
5. Run a call:
   ```
   python run_call.py leads_crm.xlsx L001 --voice
   ```
   (drop `--voice` to test in text mode instead, faster for iterating
   on the script/knowledge base)

## Known limitations (by design, for a free stack)

- **No real telephony.** `RealPhoneCallChannel` is a stub. Placing an
  actual outbound call to an arbitrary number always requires a paid
  carrier — there's no free way around this. Testing against your own
  verified number via Twilio's free trial is the documented next step.
- **Push-to-talk, not true interruption handling.** The current voice
  loop waits for you to finish speaking before responding — you can't
  talk over the agent. Real interruption handling needs a streaming
  pipeline (Pipecat), which is the planned Stage 2 upgrade behind the
  same `CallChannel` interface.
- **TTS quality is synthetic**, not human-like. Free/local voice
  cloning is possible via Coqui XTTS-v2 but adds setup complexity.
- **No cross-call learning yet.** Every call is logged in full
  (`Call_Log`), which is the data foundation for future
  prompt-improvement, but the agent doesn't currently adapt its
  approach based on past call outcomes.

## Roadmap

1. Pipecat-based streaming pipeline for real interruption handling
2. n8n workflow for scheduled batch runs across all due leads
3. Human-in-the-loop approval step (review the generated call script
   before a batch of calls starts)
4. Real phone line via Twilio once available
