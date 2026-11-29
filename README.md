# AG-UI proof of concept

The demo app from the episode "The Spinner Problem". A scripted Python agent (no LLM, so every run is
identical and works offline) streams real [AG-UI](https://docs.ag-ui.com) events over server-sent events,
and a plain JavaScript page renders them: streaming text, a tool call building up, shared state patched
live, and a human-approval step that pauses and resumes a run.

## Run it

You need [uv](https://docs.astral.sh/uv/). It installs the AG-UI SDK automatically.

```bash
uv run server.py
```

Open http://127.0.0.1:8765/ and try:

- `Plan a 3-day Ladakh trip from Kolkata`
- `Please book the cheaper flight` (the run pauses and waits for your approval)

Set `PACE=0.5` to make the agent run twice as fast.

## Files

- `server.py`: the agent. Emits AG-UI events with the official `ag_ui` SDK.
- `index.html`: the client. Reads the event stream and renders chat, tool cards, state and the event log.
