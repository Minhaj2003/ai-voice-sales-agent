"""
End-to-end test runner. Picks a due, pending lead, dials it through
whatever CallChannel is configured (simulated by default), runs the
qualification conversation, and writes the outcome back to Excel --
including the No Answer / Voicemail branch, which doesn't reach the
LLM conversation at all.

Usage:
    python run_call.py leads_crm.xlsx L001
    python run_call.py leads_crm.xlsx L001 --outcome no_answer
    python run_call.py leads_crm.xlsx L001 --outcome voicemail
"""
import sys
import argparse
from crm_excel import (
    load_config, load_knowledge_base, load_qualification_script,
    get_lead_by_id, update_lead, append_call_log, increment_no_answer
)
from agent_core import build_system_prompt, chat, summarize_call
from call_channel import get_channel, SimulatedCallChannel, CallOutcome


def _sounds_like_end_call(text: str) -> bool:
    """Whisper often mishears 'call' as a rhyming word ('coal', 'coil') over
    a mic. Instead of exact phrase matching, check for an ending verb near
    anything that sounds like 'call'."""
    t = text.lower()
    end_words = ('end', 'stop', 'cut', 'hang up', 'goodbye', 'bye')
    call_words = ('call', 'coal', 'coil', 'cal ', 'code')
    has_end = any(w in t for w in end_words)
    has_call = any(w in t for w in call_words)
    return has_end and has_call


def _sounds_like_glitch(text: str) -> bool:
    return 'glitch' in text.lower()


def run_call(path, lead_id, forced_outcome=None):
    config = load_config(path)
    lead = get_lead_by_id(path, lead_id)
    if not lead:
        print(f'Lead {lead_id} not found')
        sys.exit(1)

    import os
    if forced_outcome:
        channel = SimulatedCallChannel(force_outcome=CallOutcome(forced_outcome))
    elif os.environ.get('USE_VOICE_CHANNEL'):
        from voice_channel import VoiceCallChannel
        channel = VoiceCallChannel()
    else:
        channel = get_channel(config)

    outcome = channel.dial(lead.get('Phone Number'))

    if outcome == CallOutcome.NO_ANSWER:
        count = increment_no_answer(path, lead_id)
        append_call_log(path, {'Lead ID': lead_id, 'Call Status': 'No Answer', 'Channel Used': type(channel).__name__})
        print(f'No answer. Attempt {count} logged.')
        return

    if outcome == CallOutcome.VOICEMAIL:
        update_lead(path, lead_id, {'Call Status': 'Voicemail'})
        append_call_log(path, {'Lead ID': lead_id, 'Call Status': 'Voicemail', 'Channel Used': type(channel).__name__})
        print('Hit voicemail. Logged, no conversation held.')
        return

    if outcome == CallOutcome.FAILED:
        update_lead(path, lead_id, {'Call Status': 'Failed'})
        append_call_log(path, {'Lead ID': lead_id, 'Call Status': 'Failed', 'Channel Used': type(channel).__name__})
        print('Call failed. Logged.')
        return

    # CONNECTED -> run the actual qualification conversation
    kb = load_knowledge_base(path)
    script = load_qualification_script(path)
    system_prompt = build_system_prompt(config, kb, script, lead)
    messages = [{'role': 'system', 'content': system_prompt}]

    opener = chat(messages)
    messages.append({'role': 'assistant', 'content': opener})
    channel.speak(opener)

    print("(say 'end call' to finish. Say 'glitch' to simulate a dropped call)\n")
    consecutive_silence = 0
    disconnected = False
    while True:
        user_input = channel.listen()
        stripped = user_input.strip().lower().strip('.,!? ')

        if stripped in ('/end',) or _sounds_like_end_call(stripped):
            break
        if stripped in ('/glitch',) or _sounds_like_glitch(stripped):
            disconnected = True
            break

        # two rounds of dead air in a row = treat as a dropped/glitched
        # call, not a real answer -- don't waste an LLM call summarizing
        # silence, just reschedule
        if stripped in ('', '[no speech detected]'):
            consecutive_silence += 1
            if consecutive_silence >= 2:
                disconnected = True
                break
            continue
        consecutive_silence = 0

        messages.append({'role': 'user', 'content': user_input})
        reply = chat(messages)
        messages.append({'role': 'assistant', 'content': reply})
        channel.speak(reply)

    channel.hangup()

    if disconnected:
        gap_hours = float(config.get('Retry Gap (hours)') or 4)
        from datetime import datetime, timedelta
        reschedule_time = (datetime.now() + timedelta(hours=gap_hours)).strftime('%Y-%m-%d %H:%M')
        attempts = increment_no_answer(path, lead_id)  # reuses the same counter/column
        update_lead(path, lead_id, {
            'Lead Status': 'Pending',  # stays pending so it gets retried
            'Call Status': 'Disconnected - Rescheduled',
            'Scheduled Call Time': reschedule_time,
        })
        append_call_log(path, {
            'Lead ID': lead_id, 'Call Status': 'Disconnected - Rescheduled',
            'Conversation Summary': f'Call dropped mid-conversation (attempt {attempts}). Auto-rescheduled to {reschedule_time}.',
            'Channel Used': type(channel).__name__,
        })
        print(f'Call disconnected. Rescheduled for {reschedule_time}, not marked complete.')
        return

    print('--- Generating structured summary ---')
    summary = summarize_call(messages)
    print(summary)

    call_status = summary.get('Call Status', 'Completed')
    lead_updates = {
        'Call Status': call_status,
        'Lead Qualification': summary.get('Lead Qualification', ''),
        'Conversation Summary': summary.get('Conversation Summary', ''),
        'Customer Requirements': summary.get('Customer Requirements', ''),
        'Objections Raised': summary.get('Objections Raised', ''),
        'Not Interested Reason': summary.get('Not Interested Reason', ''),
        'Follow-up Date': summary.get('Follow-up Date', ''),
        'Meeting Date & Time': summary.get('Meeting Date & Time', ''),
        'Meeting Booked': summary.get('Meeting Booked', 'No'),
    }
    if call_status == 'Wrong Number':
        # don't retry a wrong number -- close it out permanently
        lead_updates['Lead Status'] = 'Completed'
        lead_updates['Notes'] = 'Wrong number - do not call again'
    else:
        lead_updates['Lead Status'] = 'Completed'
    update_lead(path, lead_id, lead_updates)
    append_call_log(path, {
        'Lead ID': lead_id,
        'Call Status': summary.get('Call Status', 'Completed'),
        'Lead Qualification': summary.get('Lead Qualification', ''),
        'Conversation Summary': summary.get('Conversation Summary', ''),
        'Customer Requirements': summary.get('Customer Requirements', ''),
        'Objections Raised': summary.get('Objections Raised', ''),
        'Follow-up Date': summary.get('Follow-up Date', ''),
        'Meeting Date & Time': summary.get('Meeting Date & Time', ''),
        'Meeting Booked': summary.get('Meeting Booked', 'No'),
        'Channel Used': type(channel).__name__,
    })
    print(f'Excel updated for {lead_id}.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('path')
    parser.add_argument('lead_id')
    parser.add_argument('--outcome', choices=['connected', 'no_answer', 'voicemail', 'failed'], default=None)
    parser.add_argument('--voice', action='store_true', help='use real mic/speaker instead of text')
    args = parser.parse_args()

    outcome_map = {
        'connected': CallOutcome.CONNECTED, 'no_answer': CallOutcome.NO_ANSWER,
        'voicemail': CallOutcome.VOICEMAIL, 'failed': CallOutcome.FAILED,
    }
    if args.voice:
        import os
        os.environ['USE_VOICE_CHANNEL'] = '1'
    run_call(args.path, args.lead_id, outcome_map.get(args.outcome) if args.outcome else None)
