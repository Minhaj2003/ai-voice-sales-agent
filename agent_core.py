"""
Conversation brain. Talks to a local Ollama model (free, self-hosted).
Only needs a chat(messages) -> str function -- decoupled from the call
channel, so this same code drives simulated AND real calls unchanged.
"""
import json
import requests

OLLAMA_URL = 'http://localhost:11434/api/chat'
MODEL = 'llama3.1:8b'


def build_system_prompt(config: dict, knowledge_base: list, script: list, lead: dict) -> str:
    company = config.get('Company Name') or '[Company Name]'
    persona = config.get('Caller Persona Name') or 'the sales assistant'

    kb_text = '\n'.join(
        f"- If asked about {row.get('Topic')}: {row.get('Answer / Talking Point')}"
        for row in knowledge_base
    )
    script_text = '\n'.join(
        f"{row.get('Step')}. {row.get('Question')} "
        f"(purpose: {row.get('Purpose')}; if positive: {row.get('If Yes / Positive')}; "
        f"if negative: {row.get('If No / Negative')})"
        for row in script
    )

    return f"""You are {persona}, an outbound sales voice agent calling on behalf of {company}.
You are speaking with {lead.get('Name')} from {lead.get('Company')}.

RULES:
- Speak naturally, in short sentences (this is a phone call, not an email).
- Output ONLY the literal words to be spoken aloud. Never include role labels
  like "Agent:" or "Assistant:", never include stage directions or actions
  in parentheses/brackets like "(pause)" or "(laughs)", never use markdown
  formatting (*, _, #, `). If you would naturally pause, just end the
  sentence -- do not describe the pause.
- Follow the qualification script below, but adapt to what the person actually says.
- Never make up pricing, features, or facts not covered in the knowledge base below.
- If they raise an objection, address it briefly using the knowledge base, then continue.
- If they want to book a meeting, get a specific date and time.
- If they are not interested, ask the reason ONCE, then end the call
  gracefully regardless of whether they answer. Do not keep asking why
  after they've already declined -- repeating the question after someone
  has said no is pushy, not natural.
- If it becomes clear you've reached the wrong person (they say this isn't
  them, wrong number, etc.), apologize briefly and end the call -- do not
  continue the sales script.
- Keep the whole call efficient -- don't repeat yourself.

QUALIFICATION SCRIPT:
{script_text}

KNOWLEDGE BASE:
{kb_text}

Start the call now with a short, natural introduction.
"""


def chat(messages, model=MODEL):
    resp = requests.post(OLLAMA_URL, json={
        'model': model, 'messages': messages, 'stream': False,
    }, timeout=240)
    resp.raise_for_status()
    return resp.json()['message']['content']


SUMMARY_INSTRUCTIONS = """Based on the call transcript above, output ONLY a JSON object
(no markdown, no preamble) with exactly these keys:
{
  "Call Status": "Completed" | "No Answer" | "Voicemail" | "Failed" | "Wrong Number",
  "Lead Qualification": "Hot" | "Warm" | "Cold" | "Not Qualified",
  "Conversation Summary": "2-3 sentence summary",
  "Customer Requirements": "what they said they need, or empty string",
  "Objections Raised": "objections mentioned, or empty string",
  "Not Interested Reason": "reason if declined, or empty string",
  "Follow-up Date": "YYYY-MM-DD or empty string",
  "Meeting Date & Time": "YYYY-MM-DD HH:MM or empty string",
  "Meeting Booked": "Yes" | "No"
}
Use "Wrong Number" for Call Status if the person indicated this was not
the intended contact at all -- not for objections or disinterest."""


def summarize_call(transcript_messages, model=MODEL):
    messages = transcript_messages + [{'role': 'user', 'content': SUMMARY_INSTRUCTIONS}]
    raw = chat(messages, model=model)
    if raw.strip().startswith('```'):
        raw = raw.strip().strip('`')
        if raw.startswith('json'):
            raw = raw[4:]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find('{'), raw.rfind('}')
        return json.loads(raw[start:end + 1])
