# /// script
# requires-python = ">=3.12"
# dependencies = ["ag-ui-protocol"]
# ///
"""AG-UI POC: a scripted agent that streams typed AG-UI events over SSE.

Uses the official ag_ui Python SDK for the events and the encoder.
Run:  uv run server.py   then open http://127.0.0.1:8765/   (uv installs the SDK for you)
Set PACE=0.5 to run twice as fast.
"""
import json, os, pathlib, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ag_ui.core import (
    RunStartedEvent, RunFinishedEvent, StepStartedEvent, StepFinishedEvent,
    TextMessageStartEvent, TextMessageContentEvent, TextMessageEndEvent,
    ToolCallStartEvent, ToolCallArgsEvent, ToolCallEndEvent, ToolCallResultEvent,
    StateSnapshotEvent, StateDeltaEvent, Interrupt, RunFinishedInterruptOutcome,
)
from ag_ui.encoder import EventEncoder

ROOT = pathlib.Path(__file__).parent
enc = EventEncoder()
PACE =float(os.environ.get('PACE', '1.0'))  # global speed knob


def say(mid, text, delay=0.045):
    yield TextMessageStartEvent(message_id=mid, role="assistant")
    for w in text.split(" "):
        yield TextMessageContentEvent(message_id=mid, delta=w + " ")
        time.sleep(delay * PACE)
    yield TextMessageEndEvent(message_id=mid)


def agent_run(thread_id, run_id):
    yield RunStartedEvent(thread_id=thread_id, run_id=run_id)
    yield StateSnapshotEvent(snapshot={"destination": None, "flights": [], "plan": []})
    time.sleep(0.6 * PACE)

    yield StepStartedEvent(step_name="search_flights")
    yield from say("m1", "Let me look up flights from Kolkata to Leh for you.")

    tc = "call_1"
    yield ToolCallStartEvent(tool_call_id=tc, tool_call_name="search_flights", parent_message_id="m1")
    for chunk in ['{"from": "CCU", ', '"to": "IXL", ', '"date": "2027-05-24"}']:
        yield ToolCallArgsEvent(tool_call_id=tc, delta=chunk)
        time.sleep(0.5 * PACE)
    yield ToolCallEndEvent(tool_call_id=tc)
    time.sleep(0.9 * PACE)
    flights = [
        {"airline": "IndiGo", "dep": "06:10", "arr": "09:05", "price": 14200},
        {"airline": "Air India", "dep": "09:40", "arr": "12:35", "price": 16850},
    ]
    yield ToolCallResultEvent(message_id="t1", tool_call_id=tc, role="tool", content=json.dumps(flights))
    yield StepFinishedEvent(step_name="search_flights")

    yield StateDeltaEvent(delta=[
        {"op": "replace", "path": "/destination", "value": "Leh, Ladakh"},
        {"op": "add", "path": "/flights/-", "value": flights[0]},
        {"op": "add", "path": "/flights/-", "value": flights[1]},
    ])
    time.sleep(0.8 * PACE)

    yield StepStartedEvent(step_name="build_plan")
    yield from say("m2", "Found two options. I'll build a day-by-day plan around the cheaper one.")
    for day in ["Day 1: Arrive in Leh, rest and acclimatise",
                "Day 2: Sham Valley and Magnetic Hill",
                "Day 3: Khardung La to Nubra Valley"]:
        yield StateDeltaEvent(delta=[{"op": "add", "path": "/plan/-", "value": day}])
        time.sleep(0.9 * PACE)
    yield StepFinishedEvent(step_name="build_plan")

    yield from say("m3", "Your plan is ready. Rest on day one, since Leh sits at 3,500 metres.")
    yield RunFinishedEvent(thread_id=thread_id, run_id=run_id)


def booking_run(thread_id, run_id):
    """Run 1: propose a booking, then pause with an interrupt (human approval)."""
    yield RunStartedEvent(thread_id=thread_id, run_id=run_id)
    yield StateSnapshotEvent(snapshot={"booking": None})
    time.sleep(0.6 * PACE)
    yield from say("b1", "I can book the IndiGo flight for you. I need your approval first.")
    tc = "call_book"
    yield ToolCallStartEvent(tool_call_id=tc, tool_call_name="book_flight", parent_message_id="b1")
    for chunk in ['{"airline": "IndiGo", ', '"route": "CCU-IXL", ', '"price": 14200}']:
        yield ToolCallArgsEvent(tool_call_id=tc, delta=chunk)
        time.sleep(0.5 * PACE)
    yield ToolCallEndEvent(tool_call_id=tc)
    time.sleep(0.5 * PACE)
    yield RunFinishedEvent(
        thread_id=thread_id, run_id=run_id,
        outcome=RunFinishedInterruptOutcome(interrupts=[Interrupt(
            id="int-1", reason="tool_call", tool_call_id=tc,
            message="Approve booking IndiGo CCU-IXL for Rs 14,200?")]))


def resume_run(thread_id, run_id, resume):
    """Run 2: the client answered the interrupt; continue from it."""
    yield RunStartedEvent(thread_id=thread_id, run_id=run_id)
    time.sleep(0.5 * PACE)
    approved = bool((resume[0].get("payload") or {}).get("approved")) and resume[0].get("status") == "resolved"
    if approved:
        yield ToolCallResultEvent(message_id="t2", tool_call_id="call_book", role="tool",
                                  content=json.dumps({"status": "confirmed", "pnr": "X7K2LM"}))
        yield StateDeltaEvent(delta=[{"op": "replace", "path": "/booking", "value": {"pnr": "X7K2LM", "status": "confirmed"}}])
        time.sleep(0.6 * PACE)
        yield from say("b2", "Booked. Your confirmation code is X7K2LM.")
    else:
        yield ToolCallResultEvent(message_id="t2", tool_call_id="call_book", role="tool",
                                  content=json.dumps({"status": "cancelled"}))
        yield from say("b2", "No problem. I did not book anything.")
    yield RunFinishedEvent(thread_id=thread_id, run_id=run_id)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        body = (ROOT / "index.html").read_bytes()
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        tid = body.get("threadId") or str(uuid.uuid4())[:8]; rid = str(uuid.uuid4())[:8]
        text = (body.get("messages") or [{}])[-1].get("content", "")
        if body.get("resume"): gen = resume_run(tid, rid, body["resume"])
        elif "book" in text.lower(): gen = booking_run(tid, rid)
        else: gen = agent_run(tid, rid)
        self.send_response(200)
        self.send_header("Content-Type", enc.get_content_type()); self.send_header("Cache-Control", "no-cache"); self.end_headers()
        for ev in gen:
            self.wfile.write(enc.encode(ev).encode()); self.wfile.flush()


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
