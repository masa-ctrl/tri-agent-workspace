"""QA-V24-001 / v2.4-FM-1。ライブイベントの公開形式と利用手順の契約。"""

from datetime import datetime
import json
import re
import unittest

import test_devctl_v24 as live
import test_pipeline_contract_v21 as docs


SCHEMA = docs.CONFIG / "schemas/live-stream.schema.json"


def accepts(schema, value, root=None):
    """外部依存を追加せず、イベント契約で使う JSON Schema の制約を例に適用する。"""
    if isinstance(schema, bool):
        return schema
    if root is None:
        root = schema
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/"):
            raise AssertionError(f"ローカル参照が必要: {ref}")
        target = root
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        if not accepts(target, value, root):
            return False

    def matches(option):
        return accepts(option, value, root)

    types = {"object": (dict,), "string": (str,), "boolean": (bool,), "integer": (int,),
             "null": (type(None),), "array": (list,), "number": (int, float)}
    if "type" in schema:
        names = schema["type"]
        if isinstance(names, str):
            names = [names]
        if not any(type(value) in types[name] for name in names):
            return False
    if "const" in schema and (type(value) is not type(schema["const"]) or value != schema["const"]):
        return False
    if "enum" in schema and not any(type(value) is type(v) and value == v for v in schema["enum"]):
        return False
    if not all(map(matches, schema.get("allOf", []))):
        return False
    if "anyOf" in schema and not any(map(matches, schema["anyOf"])):
        return False
    if "oneOf" in schema and sum(map(matches, schema["oneOf"])) != 1:
        return False
    if "not" in schema and matches(schema["not"]):
        return False
    if "if" in schema:
        branch = "then" if matches(schema["if"]) else "else"
        if not matches(schema.get(branch, True)):
            return False
    if isinstance(value, dict):
        if not set(schema.get("required", [])).issubset(value):
            return False
        properties = schema.get("properties", {})
        default = schema.get("additionalProperties", True)
        return all(accepts(properties.get(key, default), field, root) for key, field in value.items())
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or not re.search(schema.get("pattern", ""), value):
            return False
        if schema.get("format") == "date-time":
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is not None
            except ValueError:
                return False
    if type(value) in (int, float):
        return schema.get("minimum", value) <= value <= schema.get("maximum", value)
    return True


class LivePipeline(live.LiveCase):
    def test_fm_155_live_schema(self):
        self.assertTrue(SCHEMA.is_file(), "schemas/live-stream.schema.json が必要")
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertIsInstance(schema, dict)
        base = live.event("本文")
        del base["text"]
        end = dict(base, type="end", exit_code=0, duration_ms=0)
        options = dict(text="本文", tool="Read", summary="要約", stream="stdout", is_error=False)
        for role in live.ROLES:
            for provider in live.PROVIDERS:
                for kind in live.TYPES:
                    row = dict(end if kind == "end" else base, type=kind, role=role, provider=provider)
                    self.assertTrue(accepts(schema, row), row)
        for stream in ("stdout", "stderr"):
            row = dict(base, **dict(options, stream=stream))
            self.assertTrue(accepts(schema, row), row)
        for row in (base, end):
            for key in row:
                partial = row.copy()
                del partial[key]
                self.assertFalse(accepts(schema, partial), f"{row['type']} で {key} が欠落")
        for value in ([], "text", 1, None):
            self.assertFalse(accepts(schema, value), value)
        for key, values in {
            "version": (0, 2, "1", True), "timestamp": (0, "bad", "2026-01-02T03:04:05"),
            "task_id": ("", 0), "run_id": ("", 1), "role": ("QA", ""), "provider": ("Codex", 2),
            "type": ("future", None), "text": (1,), "tool": ([],), "summary": ({},),
            "stream": ("log",), "is_error": (0, "false"), "exit_code": ("0", False, 1.5),
            "duration_ms": (-1, 0.5, "1", True),
        }.items():
            for value in values:
                row = dict(end if key in ("exit_code", "duration_ms") else base, **{key: value})
                self.assertFalse(accepts(schema, row), f"{key}={value!r} が通過")

        data = live.jsonl({"type": "thread.started", "thread_id": "contract"},
                          live.item("command_execution", "started", command="echo OK"),
                          live.item("command_execution", command="echo OK", aggregated_output="OK", exit_code=0),
                          live.message("本文"), {"type": "error", "message": "diagnostic"})
        rows = self.emit(data, provider=live.CODEX)
        self.assertEqual({row["type"] for row in rows}, set(live.TYPES))
        rows += self.emit(live.jsonl(live.result({})), provider=live.CLAUDE)
        rows += self.emit(b"plain\n", exit_code=7)
        for row in rows:
            self.assertTrue(accepts(schema, row), row)

    def test_fm_156_live_guidance(self):
        missing = []
        for path in (docs.README, docs.RUNBOOK):
            text = docs.normalize(path.read_text(encoding="utf-8-sig")).replace("\\ ", " ")
            for label, terms, span in (
                ("run の使用例", (r"devctl\.py\s+run\b", "--role", "--task-id", "--provider", r"\s--\s"), 450),
                ("watch の使用例", (r"devctl\.py\s+watch\b", r"監視|追尾|表示|watching|follow|viewer"), 260),
                ("実行と監視の分離", (r"\brun\b", r"\bwatch\b", r"別.{0,16}(?:端末|ターミナル|ペイン|画面|ウィンドウ)|"
                               r"表示.{0,14}(?:集約|担当|専用)|転送しな|別々|分離|another terminal|separate"), 550),
                ("ログの場所", (r"\.local/live/stream\.jsonl",), 0),
                ("Claude の増分出力", (r"\bclaude\b", r"--output-format[ =]stream-json",
                                  "--verbose", "--include-partial-messages"), 450),
                ("Codex の JSONL", (r"\bcodex\b.{0,100}?\bexec\b", r"--json\b(?!-)"), 250),
                ("生出力の指定", ("--raw-out", r"生|stdout|標準出力|raw output"), 180),
                ("機密情報の注意", (r"--raw-out|生出力|生ログ", r"機密|秘密|認証情報|秘匿|sensitive|secret|credential"), 280),
                ("引き継ぎの抽出", ("--handoff-out", r"抽出|structured_output|agent_message|JSON object|extract"), 280),
                ("上書き禁止", (r"--raw-out|--handoff-out", r"上書き.{0,14}(?:しな|できな|禁止|不可|拒否|せず|防)|"
                           r"既存.{0,26}(?:拒否|エラー|失敗|不可)|新規.{0,8}(?:限定|のみ)|no overwrite|never overwrite"), 420),
            ):
                if not docs.together(text, terms, span):
                    missing.append(f"{path.name} {label}")
            if re.search(r"(?i)run.{0,60}(?:承認不要|権限を無視|承認を省略)|"
                         r"(?:--raw-out|--handoff-out).{0,60}上書き(?:可能|できる|します)", text):
                missing.append(f"{path.name} 承認または上書き禁止との矛盾")
            if path == docs.RUNBOOK:
                for terms in (("Stage 1", "読み取り専用|read-only"), ("Stage 2", "承認|approval"),
                              ("独立レビュー", "新し|別の|new", "セッション|session")):
                    if not docs.together(text, terms, 200):
                        missing.append(f"{path.name} {terms}")
        self.assertFalse(missing, "\n".join(missing))


if __name__ == "__main__":
    unittest.main()
