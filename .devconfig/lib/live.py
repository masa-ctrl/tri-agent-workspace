"""Live execution of a child process (run), posting (post) and monitoring of the event log (watch).

run converts the child's output to events in a common format and appends them to the log, one JSON
object per line. post appends one message from outside the CLI. watch only reads the log and never
creates or changes anything. The event format is defined by schemas/live-stream.schema.json. The
caller (devctl.py) validates the paths. This module receives only validated paths and functions
that validate them again.
"""

import contextlib
import datetime
import json
import os
import queue
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import uuid

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

from .team import PROVIDERS, ROLES

VERSION = 1
TYPES = ("start", "prompt", "text", "tool_use", "tool_result", "status", "error", "end", "message")
REQUIRED = ("timestamp", "run_id", "task_id", "role", "provider", "type")
VIEWS = ("compact", "chat", "raw")  # the first one is the default
# The summary value for a continuation of the previous text. watch joins it without a header.
CONTINUED = "continued"

CHUNK_BYTES = 64 * 1024
QUEUE_CHUNKS = 64  # if log writes fall behind, make the child wait instead of using up memory
TICK_SECONDS = 0.1
STOP_SECONDS = 5  # grace period before killing a child that ignores terminate
DRAIN_SECONDS = 1  # time to read the remaining output of an interrupted child
SEND_SECONDS = 1  # time to wait for the prompt sender thread after the child exits
ORPHAN_SECONDS = 10  # time a silent grandchild may keep the pipes open after the child exits
MAX_SLEEP_SECONDS = 86400  # avoid huge finite values that time.sleep cannot handle
LOCK_OFFSET = 1 << 40  # Windows locks block I/O too, so use a position beyond the log content

O_BINARY = getattr(os, "O_BINARY", 0)
O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class LiveError(ValueError):
    """An explainable failure of a live run."""


# --- Reading values ----------------------------------------------------------
# External CLI formats can change without notice, so a wrong type is treated as missing.


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def as_text(value):
    return value if isinstance(value, str) else ""


def to_json(value):
    try:
        return json.dumps(value, ensure_ascii=False)
    except (ValueError, RecursionError):
        return "(value cannot be displayed)"


def content_text(content):
    """Convert content such as a tool result to text. For images and the like, show the type."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return "" if content is None else to_json(content)
    parts = []
    for block in content:
        block = as_dict(block)
        parts.append(block["text"] if isinstance(block.get("text"), str)
                     else f"[{as_text(block.get('type')) or 'unknown'}]")
    return "\n".join(parts)


def make(kind, **fields):
    """Build the specific part of an event. Omit fields without a value."""
    return {"type": kind, **{key: value for key, value in fields.items() if value is not None}}


def parse_line(line):
    """Split a line into (text to display, JSON object or None, whether it is intact)."""
    try:
        text, intact = line.decode("utf-8"), True
    except UnicodeDecodeError:
        text, intact = line.decode("utf-8", errors="replace"), False
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        value = None
        intact = intact and not text.lstrip().startswith("{")
    return text, value if isinstance(value, dict) else None, intact


# --- Event normalization -----------------------------------------------------


class ClaudeEvents:
    """Convert Claude Code stream-json to common events.

    Text arrives both as deltas (stream_event) and in its complete form (assistant). Remember what
    was emitted as deltas for each block, and emit only the rest from the complete form.
    """

    def __init__(self):
        self.streams = {}  # parent tool ID -> (message ID, {index: [emitted text, completed]})
        self.tools = {}  # tool call ID -> name

    def convert(self, event):
        kind = as_text(event.get("type"))
        if kind == "stream_event":
            return self.delta(event)
        if kind == "assistant":
            return self.assistant(event)
        if kind == "user":
            return self.user(event)
        if kind == "result":
            return [self.result(event)]
        if kind == "system":
            detail = event.get("status") or event.get("model")
            return [make("status", summary=f"system: {as_text(event.get('subtype'))}",
                         text=as_text(detail) or None)]
        if kind == "rate_limit_event":
            info = as_dict(event.get("rate_limit_info"))
            return [make("status", summary=f"rate_limit: {as_text(info.get('status'))}")]
        return [make("status", summary=f"unsupported event: {kind or 'no type'}")]

    def delta(self, event):
        parent = as_text(event.get("parent_tool_use_id"))
        inner = as_dict(event.get("event"))
        if inner.get("type") == "message_start":
            message = as_dict(inner.get("message"))
            self.streams[parent] = (as_text(message.get("id")), {})
            return []
        change = as_dict(inner.get("delta"))
        text = as_text(change.get("text"))
        # Fragments of tool input (input_json_delta) are recorded once, as the complete tool_use.
        if (inner.get("type") != "content_block_delta" or change.get("type") != "text_delta"
                or not text):
            return []
        # Even if message_start never arrives, do not mix in deltas from another message.
        message_id = as_text(event.get("api_message_id"))
        if parent not in self.streams or message_id not in ("", self.streams[parent][0]):
            self.streams[parent] = (message_id, {})
        _, blocks = self.streams[parent]
        index = inner.get("index")
        block = blocks.setdefault(index if type(index) is int else 0, ["", False])
        if block[1]:
            return []
        summary = CONTINUED if block[0] else None
        block[0] += text
        return [make("text", text=text, summary=summary)]

    def assistant(self, event):
        message = as_dict(event.get("message"))
        message_id = as_text(message.get("id"))
        streamed_id, blocks = self.streams.get(as_text(event.get("parent_tool_use_id")), ("", {}))
        # If either ID is unknown, match by the text alone.
        if streamed_id and message_id and streamed_id != message_id:
            blocks = {}
        events = []
        has_text = False
        for block in as_list(message.get("content")):
            block = as_dict(block)
            kind = as_text(block.get("type"))
            if kind == "text":
                has_text = True
                events += self.remaining_text(as_text(block.get("text")), blocks)
            elif kind.endswith("tool_use"):
                name = as_text(block.get("name")) or kind
                self.tools[as_text(block.get("id"))] = name
                events.append(make("tool_use", tool=name, text=to_json(block.get("input"))))
            elif kind.endswith("tool_result"):
                events.append(self.tool_result(block))
            elif kind == "thinking" and as_text(block.get("thinking")):
                events.append(make("status", summary="thinking", text=block["thinking"]))
        if has_text and not streamed_id:
            # The boundary to the next message is unknown, so do not carry over matched deltas.
            blocks.clear()
        return events

    @staticmethod
    def remaining_text(text, blocks):
        """Return the part of the complete text that the deltas have not emitted yet."""
        # The complete form can arrive block by block without a usable index, so match by content.
        shown = [b for b in blocks.values() if not b[1] and text.startswith(b[0])]
        if shown:
            block = max(shown, key=lambda b: len(b[0]))
            block[1] = True
            rest = text[len(block[0]):]
            return [make("text", text=rest, summary=CONTINUED if block[0] else None)] if rest else []
        return [make("text", text=text)] if text else []

    def tool_result(self, block):
        failed = block.get("is_error") is True
        return make("tool_result", tool=self.tools.pop(as_text(block.get("tool_use_id")), None),
                    text=content_text(block.get("content")), is_error=failed or None)

    def user(self, event):
        content = as_dict(event.get("message")).get("content")
        if isinstance(content, str):
            return [make("status", summary="user", text=content)]
        events = []
        for block in as_list(content):
            block = as_dict(block)
            if as_text(block.get("type")).endswith("tool_result"):
                events.append(self.tool_result(block))
            else:
                events.append(make("status", summary="user", text=content_text([block])))
        return events

    @staticmethod
    def result(event):
        subtype = as_text(event.get("subtype"))
        summary = f"result: {subtype}" if subtype else "result"
        if event.get("is_error") is False:
            return make("status", summary=summary)  # the text was already emitted
        reason = as_text(event.get("result")) or content_text(event.get("errors"))
        return make("error", summary=summary, text=reason or "reported as failed",
                    is_error=True)


class CodexEvents:
    """Convert the JSONL of codex exec --json to common events."""

    def convert(self, event):
        kind = as_text(event.get("type"))
        if kind.startswith("item."):
            return self.item(kind[len("item."):], as_dict(event.get("item")))
        if kind in ("turn.failed", "error"):
            source = as_dict(event.get("error")) if kind == "turn.failed" else event
            return [make("error", summary=kind, is_error=True,
                         text=as_text(source.get("message")) or to_json(event))]
        if kind in ("thread.started", "turn.started"):
            return [make("status", summary=kind)]
        if kind == "turn.completed":
            usage = event.get("usage")
            return [make("status", summary=kind, text=to_json(usage) if usage else None)]
        return [make("status", summary=f"unsupported event: {kind or 'no type'}")]

    def item(self, action, item):
        kind = as_text(item.get("type"))
        done = action == "completed"
        if action not in ("started", "completed"):
            return [make("status", summary=f"item.{action}: {kind}")]
        if kind in ("agent_message", "reasoning"):
            text = as_text(item.get("text"))
            if not done or not text:
                return []
            return [make("text", text=text) if kind == "agent_message"
                    else make("status", summary=kind, text=text)]
        if kind == "error":
            return [make("error", summary="item.error", is_error=True,
                         text=as_text(item.get("message")) or to_json(item))]
        failed = done and (item.get("status") in ("failed", "declined")
                           or item.get("exit_code") not in (None, 0))
        event_type = "tool_result" if done else "tool_use"
        if kind == "command_execution":
            # A value that is not a string is no command and may hold anything, so do not record it.
            command = item.get("command")
            command = command if isinstance(command, str) else None
            if not done:
                return [make(event_type, tool=kind, text=command)]
            shown = OMITTED if command is None else command
            return [make(event_type, tool=kind, text=as_text(item.get("aggregated_output")),
                         summary=f"{shown} (exit code {item.get('exit_code')})",
                         is_error=failed or None)]
        if kind == "file_change":
            changes = [as_dict(change) for change in as_list(item.get("changes"))]
            text = "\n".join(f"{as_text(c.get('kind')) or 'change'}: {as_text(c.get('path'))}"
                             for c in changes)
            return [make(event_type, tool=kind, text=text, is_error=failed or None)]
        detail = to_json({k: v for k, v in item.items() if k not in ("id", "type")})
        if kind.endswith("_call") or kind == "web_search":
            return [make(event_type, tool=kind, text=detail, is_error=failed or None)]
        return [make("status", summary=f"item.{action}: {kind}", text=detail)]


NORMALIZERS = {"claude-code": ClaudeEvents, "codex": CodexEvents}


# --- Extracting and saving the handoff ---------------------------------------


class ClaudeHandoff:
    """Take structured_output from the last result, which is the only candidate."""

    def __init__(self):
        self.result = None

    def accept(self, event):
        if event.get("type") != "result":
            return False
        self.result = event
        return True

    def extract(self):
        if self.result is None:
            raise LiveError("there is no result event")
        if self.result.get("is_error") is not False:
            raise LiveError("the last result is not a success (is_error is not false)")
        return self.result.get("structured_output"), "structured_output of the last result"


class CodexHandoff:
    """Read the whole text of the last completed agent_message, the only candidate, as JSON."""

    def __init__(self):
        self.message = None
        self.failed = False
        self.unfinished = set()  # IDs of agent_messages that started but did not complete

    def accept(self, event):
        kind = as_text(event.get("type"))
        if kind == "turn.failed":
            self.failed = True
        item = as_dict(event.get("item"))
        if not kind.startswith("item.") or item.get("type") != "agent_message":
            return False
        item_id = as_text(item.get("id"))
        if kind != "item.completed":
            self.unfinished.add(item_id)
            return False
        self.unfinished.discard(item_id)
        self.message = item
        return True

    def extract(self):
        if self.failed:
            raise LiveError("turn.failed was reported")
        if self.unfinished:
            raise LiveError("an agent_message did not complete, so the final response is unknown")
        if self.message is None:
            raise LiveError("there is no agent_message")
        text = self.message.get("text")
        try:
            return json.loads(text) if isinstance(text, str) else None, "the last agent_message"
        except (ValueError, RecursionError):
            raise LiveError("the last agent_message is not JSON") from None


HANDOFFS = {"claude-code": ClaudeHandoff, "codex": CodexHandoff}


class HandoffReader:
    """Select the final report from the child's stdout. Never fall back to an older candidate."""

    def __init__(self, provider):
        self.source = HANDOFFS[provider]()
        self.damaged = False

    def feed(self, event, intact):
        # A damaged line may have been the final report. Only a later complete candidate clears it.
        accepted = event is not None and intact and self.source.accept(event)
        if accepted:
            self.damaged = False
        elif not intact:
            self.damaged = True

    def payload(self):
        value, label = self.source.extract()
        if self.damaged:
            raise LiveError("a damaged line follows the last candidate, "
                            "so the final report is unknown")
        if not isinstance(value, dict):
            raise LiveError(f"{label} is not a JSON object")
        try:
            text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
        except (ValueError, RecursionError):
            raise LiveError(f"{label} cannot be expressed as standard JSON") from None
        try:
            return (text + "\n").encode("utf-8")
        except UnicodeEncodeError:  # lone surrogates can only be expressed in escaped form
            return (json.dumps(value, indent=2) + "\n").encode("ascii")


def write_all(descriptor, data):
    view = memoryview(data)
    while view:
        view = view[os.write(descriptor, view):]


def create_file(path, mode):
    """Create a new file only. Fail if anything exists there, including a link."""
    return os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | O_BINARY, mode)


def publish_new(path, payload):
    """Publish only complete content at path. Never replace an existing file."""
    fresh = path.with_name(f".devctl-{uuid.uuid4().hex[:12]}.tmp")
    # If this fails, the file there belongs to someone else, so it must not be cleaned up.
    descriptor = create_file(fresh, 0o666)
    try:
        try:
            write_all(descriptor, payload)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        # POSIX rename replaces an existing file, so use link. Windows rename fails if the
        # destination already exists.
        (os.rename if os.name == "nt" else os.link)(str(fresh), str(path))
    finally:
        if os.path.lexists(fresh):
            os.unlink(fresh)


# --- Event log ---------------------------------------------------------------


@contextlib.contextmanager
def exclusive(descriptor):
    """Make other runs and posts that write to the same log wait."""
    if fcntl is not None:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        return
    os.lseek(descriptor, LOCK_OFFSET, os.SEEK_SET)
    msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
    try:
        yield
    finally:
        os.lseek(descriptor, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)


def require_private(status, path, noun):
    """Require that only the owner can access a log that will hold a full noun (POSIX only)."""
    mode = stat.S_IMODE(status.st_mode)
    if os.name == "posix" and mode & 0o077:
        raise LiveError(f"Cannot record the {noun} because the log has permissions {mode:04o}: "
                        f"{path} (use chmod 600 to restrict it to the owner)")


class EventLog:
    """Append the events of one run or post, one complete line at a time.

    noun names the content recorded in full. If given, only the owner may have access to the log.
    """

    def __init__(self, path, task_id, role, provider, noun=None):
        self.path = path
        self.common = {"run_id": uuid.uuid4().hex, "task_id": task_id,
                       "role": role, "provider": provider}
        self.descriptor = os.open(
            str(path), os.O_RDWR | os.O_APPEND | os.O_CREAT | O_BINARY | O_NOFOLLOW, 0o600)
        try:
            opened = os.fstat(self.descriptor)
            if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                raise LiveError(f"Cannot open the log as a regular file: {path}")
            if O_NOFOLLOW == 0:
                # Windows lacks O_NOFOLLOW; verify the path is not a symlink before writing.
                entry = os.lstat(path)
                if stat.S_ISLNK(entry.st_mode) or not os.path.samestat(opened, entry):
                    raise LiveError(f"Cannot open a symbolic link as the log: {path}")
            if noun is not None:
                require_private(opened, path, noun)
        except OSError as exc:
            self.close()
            raise LiveError(f"Cannot verify the opened log: {path} ({exc})") from exc
        except BaseException:
            self.close()
            raise

    def close(self):
        os.close(self.descriptor)

    def append(self, event):
        now = datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")
        record = {"version": VERSION, "timestamp": now, **self.common, **event}
        try:
            line = json.dumps(record, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:  # contains lone surrogates
            line = json.dumps(record).encode("ascii")
        try:
            with exclusive(self.descriptor):
                self.write_line(line + b"\n")
        except OSError as exc:
            raise LiveError(f"Cannot write to the log: {self.path} ({exc})") from exc

    def write_line(self, line):
        size = os.fstat(self.descriptor).st_size
        if size:
            # A killed run may have left an incomplete line. Do not join this one to it.
            os.lseek(self.descriptor, size - 1, os.SEEK_SET)
            if os.read(self.descriptor, 1) != b"\n":
                line = b"\n" + line
        try:
            write_all(self.descriptor, line)
        except BaseException:
            with contextlib.suppress(OSError):
                os.ftruncate(self.descriptor, size)  # do not leave a partial line
            raise


def open_log(path, verify_log, task_id, role, provider, noun=None):
    """Create the parent directory if needed, and check the path again before opening the log."""
    verify_log()
    path.parent.mkdir(parents=True, exist_ok=True)
    verify_log()
    return EventLog(path, task_id, role, provider, noun)


# --- post --------------------------------------------------------------------

POST_NOUN = "post"


def post(text, *, task_id, role, provider, target, log_path, verify_log):
    """Record one message. target holds the recipient fields, or is empty without a recipient."""
    try:
        log = open_log(log_path, verify_log, task_id, role, provider, POST_NOUN)
    except OSError as exc:
        raise LiveError(f"Cannot open the log: {log_path} ({exc})") from exc
    with contextlib.closing(log):
        log.append(make("message", text=text, **target))


# --- run ---------------------------------------------------------------------


def check_batch_arguments(command):
    """Check that the arguments of a Windows .cmd or .bat file arrive unchanged.

    cmd.exe interprets batch files even with shell=False. Symbols outside quotes, variable
    expansion and line breaks can run other commands or lose arguments, so reject only such
    arguments.
    """
    quoted = False
    for character in subprocess.list2cmdline(command):
        if character == '"':
            quoted = not quoted
        elif character in "%\r\n" or (character in "&|<>^" and not quoted):
            raise LiveError(
                f"An argument contains {character!r}, unsafe for a batch file: {command[0]} "
                "(use standard input, or the .exe version of the CLI)")


def resolve_command(command):
    """On Windows, allow npm CLIs such as claude.cmd to be started by name alone."""
    if os.name != "nt":
        return command
    program = shutil.which(command[0]) or command[0]
    command = [program, *command[1:]]
    if program.lower().endswith((".cmd", ".bat")):
        check_batch_arguments(command)
    return command


@contextlib.contextmanager
def caught_signals():
    """Record termination signals in a list. Never interrupt in the middle of a log line."""
    caught, previous = [], {}
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            number = getattr(signal, name, None)
            # Keep ignoring signals that nohup or similar set to be ignored.
            if number is not None and signal.getsignal(number) not in (None, signal.SIG_IGN):
                previous[number] = signal.signal(number, lambda n, _frame: caught.append(n))
    try:
        yield caught
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


class LineBuffer:
    """Assemble chunks into lines. There is no limit on the length of a line."""

    def __init__(self):
        self.parts = []

    def feed(self, data):
        *complete, rest = data.split(b"\n")
        for piece in complete:
            line = b"".join((*self.parts, piece))
            self.parts = []
            yield line[:-1] if line.endswith(b"\r") else line
        if rest:
            self.parts.append(rest)

    def flush(self):
        """Return the last line if it did not end with a line break."""
        if self.parts:
            yield from self.feed(b"\n")


def read_stream(name, stream, chunks):
    """Keep reading in another thread, so that a blocked stream cannot stall the other one."""
    try:
        while True:
            data = stream.read(CHUNK_BYTES)
            chunks.put((name, data))
            if not data:
                return
    except (OSError, ValueError) as exc:
        chunks.put((name, exc))


class PromptSender:
    """Send the prompt to the child's stdin in another thread, so full pipes cannot deadlock."""

    def __init__(self, stream, payload):
        self.failure = None
        self.thread = threading.Thread(target=self.send, daemon=True, args=(stream, payload))
        self.thread.start()

    def send(self, stream, payload):
        # Close the stream only here, so that no other thread closes a descriptor in use.
        try:
            with stream:
                write_all(stream.fileno(), payload)
        except (OSError, ValueError) as exc:  # on Windows, not always a BrokenPipeError
            self.failure = str(exc)

    def finish(self):
        """Call after the child exits. Return why sending failed, or None if it succeeded."""
        self.thread.join(SEND_SECONDS)
        if self.thread.is_alive():
            return "still sending after the child process exited"
        return self.failure


def stop_child(child):
    """Terminate the child and reap it. Kill it if it does not respond."""
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=STOP_SECONDS)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


class Session:
    """Record a started child's output until it ends. All writes happen in the caller's thread."""

    def __init__(self, child, log, raw, provider, handoff, caught, prompt=None):
        self.child = child
        self.log = log
        self.raw = raw
        self.prompt = prompt  # bytes to send to the child's stdin, or None if it inherits stdin
        self.sender = None
        self.handoff = handoff
        self.caught = caught
        self.normalizer = NORMALIZERS[provider]() if provider in NORMALIZERS else None
        self.plain = "status" if self.normalizer else "text"  # type of lines that are not events
        self.buffers = {"stdout": LineBuffer(), "stderr": LineBuffer()}

    def record(self, name, line):
        text, event, intact = parse_line(line)
        if name == "stderr" or self.normalizer is None:
            self.log.append(make(self.plain, text=text, stream=name))
            return
        if self.handoff is not None:
            self.handoff.feed(event, intact)
        if event is not None:
            for converted in self.normalizer.convert(event):
                self.log.append({**converted, "stream": name})
        elif text.strip():
            self.log.append(make(self.plain, text=text, stream=name))

    def receive(self, name, data):
        if isinstance(data, Exception):
            raise LiveError(f"Cannot read {name} of the child process: {data}")
        if name == "stdout" and self.raw is not None:
            try:
                write_all(self.raw, data)
            except OSError as exc:
                raise LiveError(f"Cannot write to the --raw-out file: {exc}") from exc
        for line in self.buffers[name].feed(data):
            self.record(name, line)

    def follow(self):
        """Wait until both streams and the child end. Return False if reading was cut short."""
        chunks = queue.Queue(QUEUE_CHUNKS)
        for name in self.buffers:
            threading.Thread(target=read_stream, daemon=True,
                             args=(name, getattr(self.child, name), chunks)).start()
        if self.prompt is not None:
            self.sender = PromptSender(self.child.stdin, self.prompt)
        opened = set(self.buffers)
        active = time.monotonic()  # last time the child was seen alive or output arrived
        deadline = None  # limit for the remaining output after an interruption
        while opened or self.child.poll() is None:
            if self.caught and deadline is None:
                stop_child(self.child)
                deadline = time.monotonic() + DRAIN_SECONDS
            if deadline is not None and time.monotonic() >= deadline:
                break
            try:
                name, data = chunks.get(timeout=TICK_SECONDS)
            except queue.Empty:
                if self.child.poll() is None:
                    active = time.monotonic()
                elif time.monotonic() - active >= ORPHAN_SECONDS:
                    break
                continue
            active = time.monotonic()
            if data == b"":
                opened.discard(name)
            else:
                self.receive(name, data)
        for name, buffer in self.buffers.items():
            for line in buffer.flush():
                self.record(name, line)
        return not opened


def notice(level, message):
    print(f"[{level}] {message}", file=sys.stderr, flush=True)


PROMPT_NOUN = "prompt"


def run(command, *, task_id, role, provider, log_path, raw_path, handoff_path,
        verify_log, verify_handoff, prompt=None, source=None):
    """Run command and return its exit code. verify_* check the paths again before writing.

    If prompt is given, record its full text before starting the child, then send it to stdin.
    source holds the sender fields, which are recorded only on the prompt event.
    """
    command = resolve_command(command)
    with caught_signals() as caught:
        raw = None if raw_path is None else create_file(raw_path, 0o600)
        log = None
        keep_raw = False  # if the child cannot start, remove the empty file so that a retry works
        try:
            log = open_log(log_path, verify_log, task_id, role, provider,
                           None if prompt is None else PROMPT_NOUN)
            started = time.monotonic()

            def finish(exit_code):
                elapsed = max(0, int((time.monotonic() - started) * 1000))
                log.append(make("end", exit_code=exit_code, duration_ms=elapsed))

            log.append(make("start"))
            if prompt is not None:
                try:
                    log.append(make("prompt", text=prompt, **(source or {})))
                except LiveError as exc:
                    with contextlib.suppress(LiveError):  # a short line may still fit
                        log.append(make("error", text=f"Cannot record the prompt: {exc}",
                                        is_error=True))
                        finish(1)
                    raise
            notice("INFO", f"Recording. Use devctl.py watch to view it: {log_path}")
            try:
                child = subprocess.Popen(
                    command, stdin=None if prompt is None else subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
            except (OSError, ValueError) as exc:
                reason = getattr(exc, "strerror", None) or type(exc).__name__
                log.append(make("error", text=f"Cannot start the command: {reason}", is_error=True))
                finish(1)
                raise LiveError(f"Cannot start the command: {command[0]} ({exc})") from exc
            keep_raw = True
            handoff = None if handoff_path is None else HandoffReader(provider)
            session = Session(child, log, raw, provider, handoff, caught,
                              None if prompt is None else prompt.encode("utf-8"))
            return supervise(session, finish, handoff_path, verify_handoff)
        finally:
            if log is not None:
                log.close()
            if raw is not None:
                os.close(raw)
                if not keep_raw:
                    os.unlink(raw_path)


def supervise(session, finish, handoff_path, verify_handoff):
    """See the child to its end, save the handoff, record end and decide the exit code."""
    child, log, caught = session.child, session.log, session.caught

    def exit_code():
        # Like a shell, report a child ended by a signal as 128+N.
        return 128 - child.returncode if child.returncode < 0 else child.returncode

    try:
        complete = session.follow()
    except BaseException as exc:
        stop_child(child)
        # A failing log may prevent recording, but always report the original failure.
        with contextlib.suppress(LiveError):
            log.append(make("error", text=str(exc) or type(exc).__name__, is_error=True))
            finish(exit_code())
        raise
    if caught:
        log.append(make("error", text=f"Interrupted by signal {caught[0]}", is_error=True))
        finish(exit_code())
        notice("WARNING", "Interrupted, so the child process was stopped")
        return 128 + caught[0]
    if not complete:
        message = "Reading was cut short because the output stayed open after the child exited"
        log.append(make("error", text=message, is_error=True))
        notice("WARNING", message)

    failure = None
    published = False
    unsent = None if session.sender is None else session.sender.finish()
    if unsent is not None:
        # Never save the report of a child that did not receive the whole prompt as a handoff.
        failure = LiveError(f"Cannot send the prompt to the child's standard input: {unsent}")
    elif session.handoff is not None and child.returncode == 0:
        try:
            if not complete:
                raise LiveError("reading was cut short, so the final response is unknown")
            payload = session.handoff.payload()
            verify_handoff()
            publish_new(handoff_path, payload)
            published = True
        except Exception as exc:  # record error and end for any failure, including the caller's
            failure = LiveError(f"Cannot save the handoff: {handoff_path} ({exc})")
            failure.__cause__ = exc
    try:
        if failure is not None:
            log.append(make("error", text=str(failure), is_error=True))
        finish(exit_code())
    except LiveError:
        if published:  # do not leave the report of a failed run as an official handoff
            os.unlink(handoff_path)
        raise
    if failure is not None:
        if child.returncode == 0:
            raise failure
        notice("WARNING", str(failure))  # the exit code of the child's own failure comes first
    return exit_code()


# --- watch -------------------------------------------------------------------

# Terminal control sequences. String types (such as OSC) are removed only if terminated, and
# CONTROL below neutralizes the rest.
ESCAPE = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b[\]PX^_]|[\x90\x98\x9d-\x9f])[^\x07\x1b\x80-\x9f]*(?:\x07|\x1b\\|\x9c)"
    r"|\x1b[ -/]*[0-~]")
# Control characters except newline and tab, and Unicode controls that can fake order or lines.
CONTROL = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")

COLORS = {"start": "36", "prompt": "34", "text": "32", "tool_use": "33", "tool_result": "35",
          "status": "90", "error": "31", "end": "36", "message": "95"}
LABELS = {"prompt": "Prompt", "tool_use": "Tool", "tool_result": "Result", "status": "Status",
          "error": "Error"}
# Types that have another party, with the prefix of its fields and what to call it.
PEERS = {"prompt": ("from", "sender"), "message": ("to", "recipient")}

SUMMARY_LIMIT = 240  # maximum length of a one-line tool summary, including the ellipsis
ELLIPSIS = "..."
OMITTED = "(details omitted)"
# One line of a Codex file_change. A change without a kind is recorded as change.
FILE_CHANGE = re.compile(r"(?:add|delete|update|change): (.*\S.*)")
# Claude Code tools and the input field to summarize. Other fields can hold edits, so skip them.
CLAUDE_TOOLS = {"Read": "file_path", "Edit": "file_path", "Write": "file_path",
                "Bash": "command", "Glob": "pattern", "Grep": "pattern"}

# What counts as a handoff report. Keep it equivalent to schemas/handoff.schema.json.
REPORT_STRINGS = ("task_id", "matrix_version", "handoff_markdown_path", "next_action")
REPORT_CHOICES = {"from_role": ROLES, "to_role": (*ROLES, "pm"),
                  "status": ("completed", "needs_approval", "needs_review", "blocked")}
REPORT_LISTS = ("changed_files", "blocking_defects", "accepted_limitations", "open_questions")
REPORT_KEYS = {*REPORT_STRINGS, *REPORT_CHOICES, *REPORT_LISTS, "tests"}
REPORT_COUNTS = ("passed", "failed", "skipped", "not_run")


def sanitize(text):
    """Remove terminal controls from the input and make other control characters visible."""
    text = ESCAPE.sub("", text.replace("\r\n", "\n"))
    return CONTROL.sub(lambda m: m.group().encode("unicode_escape").decode("ascii"), text)


def one_line(text):
    return " ".join(sanitize(text).split())


def clock(timestamp):
    """Return the recorded time in the local time of the viewing terminal."""
    try:
        # fromisoformat cannot read Z in Python 3.10 and earlier.
        moment = datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        return moment.astimezone().strftime("%H:%M:%S")
    except (ValueError, OverflowError, OSError):
        return "--:--:--"


def read_event(line):
    """Return the event in a log line, or None if it is damaged or this version cannot show it."""
    _, event, intact = parse_line(line)
    if (event is None or not intact
            or type(event.get("version")) is not int or event["version"] != VERSION
            or not all(isinstance(event.get(key), str) for key in REQUIRED)
            or event["type"] not in TYPES
            or (event["type"] == "message" and not isinstance(event.get("text"), str))):
        return None
    return event


def seats(event):
    """Return the seats for the header, and a note if the record of the other party is invalid."""
    own = f"{one_line(event['role'])} / {one_line(event['provider'])}"
    if event["type"] not in PEERS:
        return own, ""
    side, name = PEERS[event["type"]]
    keys = (f"{side}_role", f"{side}_provider")
    if not any(key in event for key in keys):
        return own, ""
    role, provider = (event.get(key) for key in keys)
    if role not in ROLES or provider not in PROVIDERS:
        return own, f"(note: invalid {name} record)"
    peer = f"{role} / {provider}"
    return (f"{peer} -> {own}" if side == "from" else f"{own} -> {peer}"), ""


def load_object(text):
    """Return the JSON object in text, or None if it is anything else."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def shorten(text, limit=SUMMARY_LIMIT):
    text = one_line(text)
    return text if len(text) <= limit else text[:limit - len(ELLIPSIS)] + ELLIPSIS


def summarize_tool(event):
    """Describe a tool call in one line. For unreadable input, show only the tool name."""
    name, text = as_text(event.get("tool")), as_text(event.get("text"))
    summary = ""
    if event["provider"] == "codex":
        if name == "command_execution":
            # Earlier versions recorded a command that was not a string as a JSON object.
            summary = f"Run {text}" if text.strip() and load_object(text) is None else ""
        elif name == "tool_call":
            called = as_text((load_object(text) or {}).get("tool"))
            summary = f"Tool {called}" if called.strip() else ""
        elif name == "file_change":
            changes = [FILE_CHANGE.fullmatch(line) for line in text.split("\n")]
            if all(changes):
                # Shorten the path rather than the end, so that a long path never hides the count.
                head, rest = "Change ", f" (+{len(changes) - 1} more)" if changes[1:] else ""
                path = shorten(changes[0].group(1), SUMMARY_LIMIT - len(head) - len(rest))
                summary = head + path + rest
    elif event["provider"] == "claude-code" and name in CLAUDE_TOOLS:
        values = load_object(text) or {}
        target, place = as_text(values.get(CLAUDE_TOOLS[name])), values.get("path")
        if target.strip():
            summary = f'{name} "{target}"' if name == "Grep" else f"{name} {target}"
            if name in ("Glob", "Grep") and place is not None:
                summary = f"{summary} in {place}" if as_text(place).strip() else ""
    if summary:
        return shorten(summary)
    return f"{shorten(name or 'unknown tool', SUMMARY_LIMIT - len(OMITTED) - 1)} {OMITTED}"


def parse_report(text):
    """Return the handoff report if it is the whole text, or None if anything does not conform.

    This decides only the display. It does not affect what --handoff-out saves (HandoffReader).
    """
    report = load_object(text)
    if report is None or set(report) != REPORT_KEYS:
        return None
    tests = report["tests"]
    valid = (
        all(isinstance(report[key], str) for key in REPORT_STRINGS) and report["task_id"]
        and all(isinstance(report[key], str) and report[key] in choices
                for key, choices in REPORT_CHOICES.items())
        and all(isinstance(report[key], list) and all(isinstance(v, str) for v in report[key])
                for key in REPORT_LISTS)
        and isinstance(tests, dict) and set(tests) == {"command", *REPORT_COUNTS}
        and isinstance(tests["command"], str)
        # bool is a subclass of int, so compare the exact type.
        and all(type(tests[key]) is int and tests[key] >= 0 for key in REPORT_COUNTS))
    return report if valid else None


def describe_report(report, task_id):
    """Return the (label, text) of a report. Whether it was saved or approved is unknown here."""
    def field(value, indent):
        # Sanitize each field separately, so that a cut-off control sequence cannot hide the next.
        return sanitize(value).replace("\n", "\n" + " " * indent)

    label = f"Reply: {one_line(report['task_id'])}"
    if report["task_id"] != task_id:
        label += f" (note: differs from log task_id {one_line(task_id)})"
    tests, changed = report["tests"], len(report["changed_files"])
    lines = [f"Status       {report['status']}",
             f"Tests        PASS {tests['passed']} / FAIL {tests['failed']} / "
             f"SKIP {tests['skipped']} / Not run {tests['not_run']}",
             f"Changed      {changed} {'file' if changed == 1 else 'files'}"]
    for title, key in (("Defects      ", "blocking_defects"),
                       ("Limitations  ", "accepted_limitations"),
                       ("Questions    ", "open_questions")):
        items = report[key]
        if items or key != "accepted_limitations":
            lines.append(title + (str(len(items)) if items else "none"))
            lines += [f"  - {field(item, 4)}" for item in items]
    lines.append(f"Next         {field(report['next_action'], 13)}")
    return label, "\n" + "\n".join(lines)


AS_IS = object()  # show every field without changes


def condense(event, view):
    """Decide what compact and chat show: (label, text), AS_IS, or None to hide the event."""
    kind, provider = event["type"], event["provider"]
    text, summary = as_text(event.get("text")), as_text(event.get("summary"))
    stderr = event.get("stream") == "stderr"
    if kind == "text":
        # Part of a split text is not enough to judge, so only a complete reply can be a report.
        whole = provider == "codex" and summary != CONTINUED and not stderr
        report = parse_report(text) if whole else None
        return AS_IS if report is None else describe_report(report, event["task_id"])
    if kind == "tool_use":
        if provider == "claude-code" and event.get("tool") == "StructuredOutput":
            report = parse_report(text)
            return (("Structured reply (schema mismatch)", "") if report is None
                    else describe_report(report, event["task_id"]))
        return (summarize_tool(event), "") if view == "compact" else None
    if kind not in ("tool_result", "status"):
        return AS_IS
    if view != "compact":
        return None
    if kind == "tool_result":
        return AS_IS if event.get("is_error") is True else None
    if summary == "system: permission_denied":
        return "Warning: (permission denied)", text
    if not text.strip():
        return None
    if summary in ("thinking", "reasoning"):
        return "Thinking:", text
    return ("Diagnostic: (stderr)", text) if stderr else None


class Renderer:
    """Write events for people to read."""

    def __init__(self, output, color, view):
        self.output = output
        self.color = color
        self.view = view
        self.open_run = None  # the run whose line is still open for more text

    def close_line(self):
        if self.open_run is not None:
            self.output.write("\n")
            self.open_run = None

    def show(self, event):
        shown = AS_IS if self.view == "raw" else condense(event, self.view)
        if shown is None:
            return  # leave the line open, so that text continues across a hidden event
        summary = as_text(event.get("summary"))
        is_text = event["type"] == "text" and shown is AS_IS
        if shown is AS_IS:
            label = self.label(event, "" if is_text and summary == CONTINUED else summary)
            text = as_text(event.get("text"))
        else:
            label, text = shown
        # Indent the second and later lines, so that text cannot pass for a real header.
        text = sanitize(text).replace("\n", "\n    ")
        if is_text and summary == CONTINUED and self.open_run == event["run_id"]:
            self.output.write(text)
            return
        self.close_line()
        parties, note = seats(event)
        header = f"[{clock(event['timestamp'])}] [{parties}]"
        if self.color:
            failed = event.get("is_error") is True or (
                event["type"] == "end" and event.get("exit_code") != 0)
            code = COLORS["error" if failed else event["type"]]
            header = f"\x1b[{code}m{header}\x1b[0m"
        self.output.write(" ".join(part for part in (header, label, note, text) if part))
        self.open_run = event["run_id"]
        if not is_text:
            self.close_line()

    @staticmethod
    def label(event, summary):
        kind = event["type"]
        if kind == "start":
            return f"Start: {one_line(event['task_id'])}"
        if kind == "message":
            return f"Message: {one_line(event['task_id'])}"
        if kind == "end":
            code, elapsed = event.get("exit_code"), event.get("duration_ms")
            code = code if type(code) is int else "unknown"
            name = "End:" if code in (0, "unknown") else "End: (failed)"
            took = ""
            if type(elapsed) is int and elapsed >= 0:
                tenths = (elapsed + 50) // 100  # huge integers cannot be converted to float
                took = f", {tenths // 10}.{tenths % 10}s"
            return f"{name} {one_line(event['task_id'])} (exit code {code}{took})"
        name = LABELS.get(kind, "")
        details = []
        if kind == "tool_result" and event.get("is_error") is True:
            details.append("(failed)")
        elif kind == "text" and event.get("is_error") is True:
            name = "Error"
        if event.get("stream") == "stderr":
            details.append("(stderr)")
        details += [one_line(as_text(event.get("tool"))), one_line(summary)]
        # Keep the colon even without details, because the text follows the label.
        return " ".join(filter(None, (name and f"{name}:", *details)))


class Tail:
    """Read the complete lines of the log in order, without duplicates."""

    def __init__(self, path):
        self.path = path
        self.position = 0  # end of the last complete line read
        self.observed = 0  # last observed total size, including an incomplete line

    def lines(self):
        """Return new complete lines. An incomplete line is read again once it is complete."""
        try:
            file = open(self.path, "rb")
        except FileNotFoundError:
            self.position = self.observed = 0
            return
        with file:
            size = os.fstat(file.fileno()).st_size
            if size < self.observed:
                self.position = 0  # truncated, so read again from the start
            self.observed = size
            file.seek(self.position)
            for line in file:
                # Count what was appended after the size check as observed too.
                self.observed = max(self.observed, self.position + len(line))
                if not line.endswith(b"\n"):
                    return
                self.position += len(line)
                yield line


def watch(log_path, *, verify_log, view, from_start, once, interval, color):
    """Show the log. Unless once is set, follow it until interrupted."""
    tail = Tail(log_path)
    renderer = Renderer(sys.stdout, color, view)
    verify_log()
    if not (once or from_start):
        for _ in tail.lines():
            pass
    try:
        while True:
            skipped = 0
            for line in tail.lines():
                event = read_event(line)
                if event is not None:
                    renderer.show(event)
                    sys.stdout.flush()  # show each line right away, even if many more follow
                elif line.strip():
                    skipped += 1
            if once:
                renderer.close_line()
            sys.stdout.flush()
            if skipped:
                notice("WARNING", f"Skipped lines that cannot be displayed: {skipped}")
            if once:
                return
            time.sleep(min(interval, MAX_SLEEP_SECONDS))
            verify_log()
    finally:
        renderer.close_line()
