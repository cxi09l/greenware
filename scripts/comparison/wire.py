"""Fixed local model responses for three common client protocols.

The model is an instrument for testing tool and image delivery. It only requests
the calls in the brief. It cannot answer questions about how an asset looks.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from .brief import image_hashes, offered, record_result


def observe(trial, request):
    names = list(offered(request.get("tools", [])))
    messages = request.get("input", request.get("messages", []))
    trial.observe(names, image_hashes(messages))
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("type") == "function_call_output":
            _returned(trial, message["call_id"], message.get("output", []))
        if message.get("role") == "tool":
            _returned(trial, message["tool_call_id"], message.get("content", []))
        for part in message.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "tool_result":
                _returned(trial, part["tool_use_id"], part.get("content", []))


def _returned(trial, call_id, content):
    for i, name in enumerate(trial.calls, trial.startup_reads + 1):
        if call_id == f"call_gw{i}":
            record_result(trial, name, content)


def _responses(step, idx):
    if step:
        name, args = step
        item = dict(type="function_call", id=f"fc_{idx}", call_id=f"call_gw{idx}",
                    name=name, arguments=json.dumps(args), status="completed")
        if "." in name:
            item["namespace"], item["name"] = name.split(".", 1)
    else:
        item = dict(type="message", role="assistant", id=f"msg_{idx}", status="completed",
                    content=[dict(type="output_text", text="Finished.", annotations=[])])
    header = dict(id=f"resp_{idx}", object="response", model="local", created_at=1)
    yield dict(type="response.created", response=dict(header, status="in_progress", output=[]))
    yield dict(type="response.output_item.added", output_index=0, item=dict(item, status="in_progress"))
    yield dict(type="response.output_item.done", output_index=0, item=item)
    yield dict(type="response.completed", response=dict(header, status="completed", output=[item]))


def _chat(step, idx):
    header = dict(id=f"chatcmpl-{idx}", object="chat.completion.chunk", created=1, model="local")
    delta = dict(role="assistant")
    if step:
        name, args = step
        delta["tool_calls"] = [dict(index=0, id=f"call_gw{idx}", type="function",
                                    function=dict(name=name, arguments=json.dumps(args)))]
    else:
        delta["content"] = "Finished."
    yield dict(header, choices=[dict(index=0, delta=delta, finish_reason=None)])
    yield dict(header, choices=[dict(index=0, delta={}, finish_reason="tool_calls" if step else "stop")])


def _messages(step, idx, model):
    token_counts = dict(input_tokens=1, output_tokens=1)
    header = dict(id=f"msg_{idx}", type="message", role="assistant", model=model,
                  content=[], stop_reason=None, stop_sequence=None, usage=token_counts)
    if step:
        name, args = step
        block = dict(type="tool_use", id=f"call_gw{idx}", name=name, input={})
        delta = dict(type="input_json_delta", partial_json=json.dumps(args))
    else:
        block = dict(type="text", text="")
        delta = dict(type="text_delta", text="Finished.")
    yield dict(type="message_start", message=header)
    yield dict(type="content_block_start", index=0, content_block=block)
    yield dict(type="content_block_delta", index=0, delta=delta)
    yield dict(type="content_block_stop", index=0)
    yield dict(type="message_delta", delta=dict(stop_reason="tool_use" if step else "end_turn", stop_sequence=None),
               usage=token_counts)
    yield dict(type="message_stop")


def events(protocol, step, idx, model):
    if protocol == "responses":
        for i, part in enumerate(_responses(step, idx)):
            yield dict(part, sequence_number=i)
    elif protocol == "messages":
        yield from _messages(step, idx, model)
    else:
        yield from _chat(step, idx)


def _reply(protocol, step, idx, request):
    sequence = list(events(protocol, step, idx, request["model"]))
    if request.get("stream"):
        chunks = []
        for part in sequence:
            if protocol != "completions":
                chunks.append(f"event: {part['type']}\n")
            chunks.append("data: " + json.dumps(part) + "\n\n")
        if protocol == "completions":
            chunks.append("data: [DONE]\n\n")
        return "text/event-stream", "".join(chunks)
    if protocol == "messages":
        message = sequence[0]["message"]
        block = sequence[1]["content_block"]
        block.update({"input": step[1]} if step else {"text": "Finished."})
        result = dict(message, content=[block], **sequence[-2]["delta"])
    elif protocol == "responses":
        result = sequence[-1]["response"]
    else:
        result = dict(sequence[0], object="chat.completion", choices=[dict(
            index=0, message=sequence[0]["choices"][0]["delta"],
            finish_reason=sequence[1]["choices"][0]["finish_reason"])])
    return "application/json", json.dumps(result)


@contextmanager
def endpoint(trial):
    """Listen on an ephemeral loopback port. No request logs, prompts, model images or headers on disk."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, content_type, text):
            data = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            protocol = self.path.split("?", 1)[0].rsplit("/", 1)[-1]
            if protocol == "count_tokens":
                return self.respond("application/json", '{"input_tokens": 1}')
            if protocol not in ("completions", "responses", "messages") or trial.requests >= 10:
                return self.send_error(404)
            if self.headers.get("Content-Encoding", "identity") != "identity":
                return self.send_error(415)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 32 * 1024 * 1024:
                return self.send_error(413)
            request = json.loads(self.rfile.read(size))
            if not request.get("tools"):
                # Auxiliary title/summarization requests are not tool turns.
                return self.respond(*_reply(protocol, None, 0, request))
            observe(trial, request)
            if (trial.client == "opencode" and not any(t.startswith("greenware_") for t in trial.tools)
                    and "read" in trial.tools and trial.startup_reads < 3 and not trial.calls):
                # The first turn can precede MCP initialization. Read only the
                # generated guide while waiting, and count those turns separately.
                trial.startup_reads += 1
                time.sleep(1.5)
                step = ("read", {"path": "AGENTS.md", "limit": 1})
            else:
                step = trial.next_call()
            self.respond(*_reply(protocol, step, trial.requests, request))

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port)
        finally:
            server.shutdown()
            thread.join()
