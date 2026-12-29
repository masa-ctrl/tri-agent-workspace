"""子プロセスのライブ実行（run）と、イベントログの監視（watch）。

run は子の出力を共通形式のイベントに直し、1行1 JSON でログへ追記する。watch はログを読むだけで、
何も作成・変更しない。イベントの形式は schemas/live-stream.schema.json を正本とする。
パスの検証は呼び出し側（devctl.py）が行い、ここには検証済みのパスと再検証用の関数だけを渡す。
"""

import contextlib
import datetime
import json
import os
import queue
import re
import shutil
import signal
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

VERSION = 1
TYPES = ("start", "text", "tool_use", "tool_result", "status", "error", "end")
REQUIRED = ("timestamp", "run_id", "task_id", "role", "provider", "type")
# 直前の text の続きを示す summary の値。watch は見出しを付けずにつなげて表示する。
CONTINUED = "continued"

CHUNK_BYTES = 64 * 1024
QUEUE_CHUNKS = 64  # ログの書き込みが遅れても、メモリを使い切らず子の出力を待たせる
TICK_SECONDS = 0.1
STOP_SECONDS = 5  # terminate に応じない子を kill するまでの猶予
DRAIN_SECONDS = 1  # 中断した子の、残りの出力を読む時間
ORPHAN_SECONDS = 10  # 子の終了後、孫がパイプを開いたまま無出力でいることを許す時間
MAX_SLEEP_SECONDS = 86400  # time.sleep が扱えない巨大な有限値を避ける
LOCK_OFFSET = 1 << 40  # Windows のロックは読み書きも妨げるため、ログの内容と重ならない位置に置く

O_BINARY = getattr(os, "O_BINARY", 0)
O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class LiveError(ValueError):
    """利用者に説明できる、ライブ実行の失敗。"""


# --- 値の取り出し ------------------------------------------------------------
# 外部 CLI の形式は予告なく変わり得るため、型が違う項目は欠落と同じに扱う。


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
        return "（表示できない値）"


def content_text(content):
    """ツール結果などの content を文字列にする。画像などの本体は載せず、種別だけを示す。"""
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
    """イベントの固有部分を作る。値のない項目は省く。"""
    return {"type": kind, **{key: value for key, value in fields.items() if value is not None}}


def parse_line(line):
    """1行を (表示用の文字列, JSON object または None, 壊れていないか) に分ける。"""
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


# --- イベントの正規化 --------------------------------------------------------


class ClaudeEvents:
    """Claude Code の stream-json を共通イベントに直す。

    本文は、増分（stream_event）と完成形（assistant）の両方で届く。増分で出力した分を
    ブロックごとに覚えておき、完成形からは未出力の部分だけを出す。
    """

    def __init__(self):
        self.streams = {}  # 親ツールの ID -> (メッセージ ID, {index: [出力済みの本文, 完成済みか]})
        self.tools = {}  # ツール呼び出しの ID -> 名前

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
        return [make("status", summary=f"未対応のイベント: {kind or '種別なし'}")]

    def delta(self, event):
        parent = as_text(event.get("parent_tool_use_id"))
        inner = as_dict(event.get("event"))
        if inner.get("type") == "message_start":
            message = as_dict(inner.get("message"))
            self.streams[parent] = (as_text(message.get("id")), {})
            return []
        change = as_dict(inner.get("delta"))
        text = as_text(change.get("text"))
        # ツール入力の断片（input_json_delta）は、完成形の tool_use で1回だけ記録する。
        if (inner.get("type") != "content_block_delta" or change.get("type") != "text_delta"
                or not text):
            return []
        # message_start が届かなくても、別のメッセージの増分とは混ぜない。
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
        # どちらかの ID が分からなければ、本文の内容だけで照合する。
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
            # 次のメッセージとの境目が分からないため、照合済みの増分を持ち越さない。
            blocks.clear()
        return events

    @staticmethod
    def remaining_text(text, blocks):
        """完成した本文のうち、増分でまだ出力していない部分を返す。"""
        # 完成形はブロック単位で分割して届くこともあり index を対応付けられないため、内容で探す。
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
            return make("status", summary=summary)  # 本文は出力済みなので繰り返さない
        reason = as_text(event.get("result")) or content_text(event.get("errors"))
        return make("error", summary=summary, text=reason or "失敗として報告されました",
                    is_error=True)


class CodexEvents:
    """codex exec --json の JSONL を共通イベントに直す。"""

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
        return [make("status", summary=f"未対応のイベント: {kind or '種別なし'}")]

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
            command = item.get("command")
            command = command if isinstance(command, str) else to_json(command)
            if not done:
                return [make(event_type, tool=kind, text=command)]
            return [make(event_type, tool=kind, text=as_text(item.get("aggregated_output")),
                         summary=f"{command}（終了コード {item.get('exit_code')}）",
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


# --- 引き継ぎの抽出と保存 ----------------------------------------------------


class ClaudeHandoff:
    """最後の result だけを候補とし、structured_output を取り出す。"""

    def __init__(self):
        self.result = None

    def accept(self, event):
        if event.get("type") != "result":
            return False
        self.result = event
        return True

    def extract(self):
        if self.result is None:
            raise LiveError("result イベントがありません")
        if self.result.get("is_error") is not False:
            raise LiveError("最後の result が成功（is_error が false）ではありません")
        return self.result.get("structured_output"), "最後の result の structured_output"


class CodexHandoff:
    """最後に完成した agent_message だけを候補とし、本文全体を JSON として読む。"""

    def __init__(self):
        self.message = None
        self.failed = False
        self.unfinished = set()  # 始まったまま完了していない agent_message の ID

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
            raise LiveError("turn.failed が報告されています")
        if self.unfinished:
            raise LiveError("完了していない agent_message があるため、最終応答を確定できません")
        if self.message is None:
            raise LiveError("agent_message がありません")
        text = self.message.get("text")
        try:
            return json.loads(text) if isinstance(text, str) else None, "最後の agent_message"
        except (ValueError, RecursionError):
            raise LiveError("最後の agent_message が JSON ではありません") from None


HANDOFFS = {"claude-code": ClaudeHandoff, "codex": CodexHandoff}


class HandoffReader:
    """子の標準出力から最終報告を選ぶ。条件を満たさなければ、以前の候補には戻らず失敗とする。"""

    def __init__(self, provider):
        self.source = HANDOFFS[provider]()
        self.damaged = False

    def feed(self, event, intact):
        # 壊れた行は最終報告だった可能性がある。後から完全な候補が届いた場合だけ許す。
        accepted = event is not None and intact and self.source.accept(event)
        if accepted:
            self.damaged = False
        elif not intact:
            self.damaged = True

    def payload(self):
        value, label = self.source.extract()
        if self.damaged:
            raise LiveError("最後の候補より後に壊れた行があるため、最終報告を確定できません")
        if not isinstance(value, dict):
            raise LiveError(f"{label} が JSON object ではありません")
        try:
            text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
        except (ValueError, RecursionError):
            raise LiveError(f"{label} を標準の JSON として表せません") from None
        try:
            return (text + "\n").encode("utf-8")
        except UnicodeEncodeError:  # 対にならないサロゲートは、エスケープした形でだけ表せる
            return (json.dumps(value, indent=2) + "\n").encode("ascii")


def write_all(descriptor, data):
    view = memoryview(data)
    while view:
        view = view[os.write(descriptor, view):]


def create_file(path, mode):
    """新規ファイルだけを作る。既に何かあれば、リンクも含めて失敗する。"""
    return os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | O_BINARY, mode)


def publish_new(path, payload):
    """完成した内容だけを path に公開する。既存のファイルは決して置き換えない。"""
    fresh = path.with_name(f".devctl-{uuid.uuid4().hex[:12]}.tmp")
    # 作成に失敗したら、そこにあるのは他者のファイルなので、後始末の対象にしない。
    descriptor = create_file(fresh, 0o666)
    try:
        try:
            write_all(descriptor, payload)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        # POSIX の rename は既存のファイルを置き換えるため、link を使う。Windows の rename は
        # 既に存在すれば失敗する。
        (os.rename if os.name == "nt" else os.link)(str(fresh), str(path))
    finally:
        if os.path.lexists(fresh):
            os.unlink(fresh)


# --- イベントログ ------------------------------------------------------------


@contextlib.contextmanager
def exclusive(descriptor):
    """同じログに書く他の run を待たせる。"""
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


class EventLog:
    """1回の run のイベントを、1行ずつ完全な形で追記する。"""

    def __init__(self, path, task_id, role, provider):
        self.path = path
        self.common = {"run_id": uuid.uuid4().hex, "task_id": task_id,
                       "role": role, "provider": provider}
        self.descriptor = os.open(
            str(path), os.O_RDWR | os.O_APPEND | os.O_CREAT | O_BINARY | O_NOFOLLOW, 0o600)

    def close(self):
        os.close(self.descriptor)

    def append(self, event):
        now = datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")
        record = {"version": VERSION, "timestamp": now, **self.common, **event}
        try:
            line = json.dumps(record, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:  # 対にならないサロゲートを含む
            line = json.dumps(record).encode("ascii")
        try:
            with exclusive(self.descriptor):
                self.write_line(line + b"\n")
        except OSError as exc:
            raise LiveError(f"ログに書き込めません: {self.path}（{exc}）") from exc

    def write_line(self, line):
        size = os.fstat(self.descriptor).st_size
        if size:
            # 強制終了した run が行の途中で終わっていても、その続きに書いて壊さない。
            os.lseek(self.descriptor, size - 1, os.SEEK_SET)
            if os.read(self.descriptor, 1) != b"\n":
                line = b"\n" + line
        try:
            write_all(self.descriptor, line)
        except BaseException:
            with contextlib.suppress(OSError):
                os.ftruncate(self.descriptor, size)  # 途中までの行を残さない
            raise


# --- run ---------------------------------------------------------------------


def check_batch_arguments(command):
    """Windows の .cmd / .bat に、引数がそのまま届くことを確かめる。

    バッチは shell=False でも cmd.exe が解釈する。引用符の外の記号、変数展開、改行は別の
    コマンドの実行や引数の欠落につながるため、該当する引数だけを拒否する。
    """
    quoted = False
    for character in subprocess.list2cmdline(command):
        if character == '"':
            quoted = not quoted
        elif character in "%\r\n" or (character in "&|<>^" and not quoted):
            raise LiveError(
                f"バッチファイルに安全に渡せない文字 {character!r} が引数にあります: {command[0]}"
                "（標準入力で渡すか、.exe 版の CLI を使ってください）")


def resolve_command(command):
    """Windows で、npm 版 CLI の claude.cmd なども名前だけで起動できるようにする。"""
    if os.name != "nt":
        return command
    program = shutil.which(command[0]) or command[0]
    command = [program, *command[1:]]
    if program.lower().endswith((".cmd", ".bat")):
        check_batch_arguments(command)
    return command


@contextlib.contextmanager
def caught_signals():
    """終了を求めるシグナルを一覧に記録する。ログの1行を書く途中では中断しない。"""
    caught, previous = [], {}
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            number = getattr(signal, name, None)
            # nohup などが無視するよう設定したシグナルは、そのまま無視する。
            if number is not None and signal.getsignal(number) not in (None, signal.SIG_IGN):
                previous[number] = signal.signal(number, lambda n, _frame: caught.append(n))
    try:
        yield caught
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


class LineBuffer:
    """届いた断片を行に組み立てる。1行の長さに上限を設けない。"""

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
        """改行で終わらなかった最後の行を返す。"""
        if self.parts:
            yield from self.feed(b"\n")


def read_stream(name, stream, chunks):
    """別スレッドで読み続け、もう一方のストリームが詰まって止まるのを防ぐ。"""
    try:
        while True:
            data = stream.read(CHUNK_BYTES)
            chunks.put((name, data))
            if not data:
                return
    except (OSError, ValueError) as exc:
        chunks.put((name, exc))


def stop_child(child):
    """子を終了させて回収する。応じなければ強制終了する。"""
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=STOP_SECONDS)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


class Session:
    """起動済みの子の出力を、終了まで記録する。書き込みはすべて呼び出し元のスレッドで行う。"""

    def __init__(self, child, log, raw, provider, handoff, caught):
        self.child = child
        self.log = log
        self.raw = raw
        self.handoff = handoff
        self.caught = caught
        self.normalizer = NORMALIZERS[provider]() if provider in NORMALIZERS else None
        self.plain = "status" if self.normalizer else "text"  # 整形できない行の種別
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
            raise LiveError(f"子プロセスの {name} を読み取れません: {data}")
        if name == "stdout" and self.raw is not None:
            try:
                write_all(self.raw, data)
            except OSError as exc:
                raise LiveError(f"--raw-out のファイルに書き込めません: {exc}") from exc
        for line in self.buffers[name].feed(data):
            self.record(name, line)

    def follow(self):
        """両ストリームの終わりと子の終了を待つ。途中で読み取りを打ち切ったら False を返す。"""
        chunks = queue.Queue(QUEUE_CHUNKS)
        for name in self.buffers:
            threading.Thread(target=read_stream, daemon=True,
                             args=(name, getattr(self.child, name), chunks)).start()
        opened = set(self.buffers)
        active = time.monotonic()  # 子の生存か出力を、最後に確認した時刻
        deadline = None  # 中断後に残りの出力を待つ期限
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


def run(command, *, task_id, role, provider, log_path, raw_path, handoff_path,
        verify_log, verify_handoff):
    """command を実行して終了コードを返す。verify_* は、書き込む直前にパスを再検証する。"""
    command = resolve_command(command)
    with caught_signals() as caught:
        raw = None if raw_path is None else create_file(raw_path, 0o600)
        log = None
        keep_raw = False  # 子を起動できなければ、空の生出力を残して再実行を妨げない
        try:
            verify_log()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            verify_log()
            log = EventLog(log_path, task_id, role, provider)
            started = time.monotonic()

            def finish(exit_code):
                elapsed = max(0, int((time.monotonic() - started) * 1000))
                log.append(make("end", exit_code=exit_code, duration_ms=elapsed))

            log.append(make("start"))
            notice("情報", f"記録中です。devctl.py watch で表示できます: {log_path}")
            try:
                child = subprocess.Popen(
                    command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
            except (OSError, ValueError) as exc:
                reason = getattr(exc, "strerror", None) or type(exc).__name__
                log.append(make("error", text=f"コマンドを起動できません: {reason}", is_error=True))
                finish(1)
                raise LiveError(f"コマンドを起動できません: {command[0]}（{exc}）") from exc
            keep_raw = True
            handoff = None if handoff_path is None else HandoffReader(provider)
            session = Session(child, log, raw, provider, handoff, caught)
            return supervise(session, finish, handoff_path, verify_handoff)
        finally:
            if log is not None:
                log.close()
            if raw is not None:
                os.close(raw)
                if not keep_raw:
                    os.unlink(raw_path)


def supervise(session, finish, handoff_path, verify_handoff):
    """子の終了を見届け、引き継ぎの保存、end の記録、終了コードの決定を行う。"""
    child, log, caught = session.child, session.log, session.caught

    def exit_code():
        # シグナルで終了した子は、シェルと同じ 128+N で表す。
        return 128 - child.returncode if child.returncode < 0 else child.returncode

    try:
        complete = session.follow()
    except BaseException as exc:
        stop_child(child)
        # ログ自体の障害なら記録できないこともあるが、元の失敗を必ず伝える。
        with contextlib.suppress(LiveError):
            log.append(make("error", text=str(exc) or type(exc).__name__, is_error=True))
            finish(exit_code())
        raise
    if caught:
        log.append(make("error", text=f"シグナル {caught[0]} で中断しました", is_error=True))
        finish(exit_code())
        notice("警告", "中断したため、子プロセスを停止しました")
        return 128 + caught[0]
    if not complete:
        message = "子プロセスの終了後も出力が閉じられないため、読み取りを打ち切りました"
        log.append(make("error", text=message, is_error=True))
        notice("警告", message)

    failure = None
    published = False
    if session.handoff is not None and child.returncode == 0:
        try:
            if not complete:
                raise LiveError("出力の読み取りを打ち切ったため、最終応答を確定できません")
            payload = session.handoff.payload()
            verify_handoff()
            publish_new(handoff_path, payload)
            published = True
        except Exception as exc:  # 呼び出し側の例外も含め、どの失敗でも error と end を記録する
            failure = LiveError(f"handoff を保存できません: {handoff_path}（{exc}）")
            failure.__cause__ = exc
    try:
        if failure is not None:
            log.append(make("error", text=str(failure), is_error=True))
        finish(exit_code())
    except LiveError:
        if published:  # 失敗として終わる run の報告を、正式な引き継ぎとして残さない
            os.unlink(handoff_path)
        raise
    if failure is not None:
        raise failure
    return exit_code()


# --- watch -------------------------------------------------------------------

# 端末の制御列。文字列型（OSC など）は終端まで揃ったものだけを除き、残りは次の CONTROL で無害化する。
ESCAPE = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b[\]PX^_]|[\x90\x98\x9d-\x9f])[^\x07\x1b\x80-\x9f]*(?:\x07|\x1b\\|\x9c)"
    r"|\x1b[ -/]*[0-~]")
# 改行とタブ以外の制御文字と、表示順や行を偽装できる Unicode の制御文字。
CONTROL = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")

COLORS = {"start": "36", "text": "32", "tool_use": "33", "tool_result": "35",
          "status": "90", "error": "31", "end": "36"}
LABELS = {"tool_use": "ツール", "tool_result": "結果", "status": "状態", "error": "エラー"}


def sanitize(text):
    """入力に由来する端末制御を取り除き、残った制御文字は目に見える形に変える。"""
    text = ESCAPE.sub("", text.replace("\r\n", "\n"))
    return CONTROL.sub(lambda m: m.group().encode("unicode_escape").decode("ascii"), text)


def one_line(text):
    return " ".join(sanitize(text).split())


def clock(timestamp):
    """記録時刻を、見ている端末の地域の時刻で返す。"""
    try:
        # Python 3.10 以前の fromisoformat は Z を読めない。
        moment = datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        return moment.astimezone().strftime("%H:%M:%S")
    except (ValueError, OverflowError, OSError):
        return "--:--:--"


def read_event(line):
    """ログの1行を返す。この版で表示できないものは None とする。"""
    _, event, _ = parse_line(line)
    if (event is None or type(event.get("version")) is not int or event["version"] != VERSION
            or not all(isinstance(event.get(key), str) for key in REQUIRED)
            or event["type"] not in TYPES):
        return None
    return event


class Renderer:
    """イベントを人が読む形で書き出す。"""

    def __init__(self, output, color):
        self.output = output
        self.color = color
        self.open_run = None  # 行を閉じずに本文の続きを待っている run

    def close_line(self):
        if self.open_run is not None:
            self.output.write("\n")
            self.open_run = None

    def show(self, event):
        # 本文の2行目以降は字下げし、見出しに似せた行と本物を区別できるようにする。
        text = sanitize(as_text(event.get("text"))).replace("\n", "\n    ")
        summary = as_text(event.get("summary"))
        is_text = event["type"] == "text"
        if is_text and summary == CONTINUED and self.open_run == event["run_id"]:
            self.output.write(text)
            return
        self.close_line()
        header = (f"[{clock(event['timestamp'])}] "
                  f"[{one_line(event['role'])} / {one_line(event['provider'])}]")
        label = self.label(event, "" if is_text and summary == CONTINUED else summary)
        if self.color:
            failed = event.get("is_error") is True or (
                event["type"] == "end" and event.get("exit_code") != 0)
            code = COLORS["error" if failed else event["type"]]
            header = f"\x1b[{code}m{header}\x1b[0m"
        self.output.write(" ".join(part for part in (header, label, text) if part))
        self.open_run = event["run_id"]
        if not is_text:
            self.close_line()

    @staticmethod
    def label(event, summary):
        kind = event["type"]
        if kind == "start":
            return f"開始: {one_line(event['task_id'])}"
        if kind == "end":
            code, elapsed = event.get("exit_code"), event.get("duration_ms")
            code = code if type(code) is int else "不明"
            took = ""
            if type(elapsed) is int and elapsed >= 0:
                tenths = (elapsed + 50) // 100  # 巨大な整数は float に変換できない
                took = f"、{tenths // 10}.{tenths % 10} 秒"
            return f"終了: {one_line(event['task_id'])}（終了コード {code}{took}）"
        name = LABELS.get(kind, "")
        if kind == "tool_result" and event.get("is_error") is True:
            name = "結果（失敗）"
        elif kind == "text" and event.get("is_error") is True:
            name = "エラー"
        if event.get("stream") == "stderr":
            name = f"{name}（stderr）"
        details = " ".join(filter(None, (one_line(as_text(event.get("tool"))), one_line(summary))))
        return ": ".join(filter(None, (name, details)))


class Tail:
    """ログの完成した行だけを、重複なく読み進める。"""

    def __init__(self, path):
        self.path = path
        self.position = 0  # 最後に読んだ完成行の末尾
        self.observed = 0  # 書きかけの行も含めて、最後に観測した全体のサイズ

    def lines(self):
        """新しい完成行を返す。書きかけの行は、完成するまで次回以降に読み直す。"""
        try:
            file = open(self.path, "rb")
        except FileNotFoundError:
            self.position = self.observed = 0
            return
        with file:
            size = os.fstat(file.fileno()).st_size
            if size < self.observed:
                self.position = 0  # 切り詰められたので、先頭から読み直す
            self.observed = size
            file.seek(self.position)
            for line in file:
                # サイズを調べた後に追記された分も、観測済みに含める。
                self.observed = max(self.observed, self.position + len(line))
                if not line.endswith(b"\n"):
                    return
                self.position += len(line)
                yield line


def watch(log_path, *, verify_log, from_start, once, interval, color):
    """ログを表示する。once でなければ、中断されるまで追尾を続ける。"""
    tail = Tail(log_path)
    renderer = Renderer(sys.stdout, color)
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
                    sys.stdout.flush()  # 後続の行が多くても、読めたものからすぐに見せる
                elif line.strip():
                    skipped += 1
            if once:
                renderer.close_line()
            sys.stdout.flush()
            if skipped:
                notice("警告", f"表示できない行を {skipped} 件読み飛ばしました")
            if once:
                return
            time.sleep(min(interval, MAX_SLEEP_SECONDS))
            verify_log()
    finally:
        renderer.close_line()
