"""QA-PUB26-001 / v2.6-FM-2. Live schema, bilingual README and English runbook."""

import json
import re
import unittest

import test_devctl_v24 as live
import test_pipeline_contract_v21 as docs
from test_devctl_v26 import PromptCase
from test_pipeline_contract_v25 import JA
from test_pipeline_contract_v24 import SCHEMA, accepts


class PromptSchema(PromptCase):
    def test_fm_220_prompt_schema(self):
        schema = json.loads(SCHEMA.read_bytes())
        common = {"version", "timestamp", "run_id", "task_id", "role", "provider", "type"}
        self.assertEqual(set(schema["required"]), common)
        self.assertEqual(set(schema["properties"]["type"]["enum"]), {*live.TYPES, "prompt", "message"})
        self.assertIs(schema["additionalProperties"], False)
        sample = live.event("request", type="prompt")
        self.assertTrue(accepts(schema, sample))
        for key in common:
            self.assertFalse(accepts(schema, {k: v for k, v in sample.items() if k != key}), key)
        for version in (True, 0, 2, "1"):
            self.assertFalse(accepts(schema, dict(sample, version=version)), version)

        data = live.jsonl({"type": "thread.started"},
                          live.item("command_execution", "started", command="echo ok"),
                          live.item("command_execution", command="echo ok", aggregated_output="ok", exit_code=0),
                          live.message("message"), {"type": "error", "message": "child error"})
        code = f"import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({data!r})"
        self.invoke(*self.run_args("--prompt-file", self.prompt, provider=live.CODEX, code=code))
        rows = self.rows()
        self.check_prompt(rows, self.prompt.read_bytes(), provider=live.CODEX)
        self.assertEqual({e["type"] for e in rows}, {*live.TYPES, "prompt"})
        for row in rows:
            self.assertTrue(accepts(schema, row), row)
            self.assertFalse(accepts(schema, dict(row, unknown="extra")), row["type"])

    def test_fm_221_prompt_schema_reject(self):
        schema = json.loads(SCHEMA.read_bytes())
        base = live.event("request", type="prompt")
        self.assertTrue(accepts(schema, base), "A valid prompt must pass before testing invalid variants.")
        missing = base.copy()
        del missing["text"]
        self.assertFalse(accepts(schema, missing))
        for key, values in {
            "text": (None, 3, [], {}, True), "stream": ("stdin", "stdout", "stderr"),
            "tool": ("Read",), "summary": ("continued",), "is_error": (False, True),
            "exit_code": (0,), "duration_ms": (0,), "path": ("request.md",), "prompt": ("request",),
        }.items():
            for value in values:
                self.assertFalse(accepts(schema, dict(base, **{key: value})), (key, value))
        for kind in live.TYPES:
            row = dict(missing, type=kind)
            self.assertEqual(accepts(schema, row), kind != "end", kind)
            for key in ("exit_code", "duration_ms"):
                self.assertFalse(accepts(schema, dict(row, **{key: 0})), (kind, key))
            self.assertEqual(accepts(schema, dict(row, exit_code=0, duration_ms=0)), kind == "end")
        self.assertFalse(accepts(schema, dict(base, exit_code=0, duration_ms=0)))


PRIVATE_INPUT = r"(?:never|not|no |without|n't).{0,30}(?:log|record|sav)|unrecorded"


class ViewGuidance(unittest.TestCase):
    def test_fm_223_view_guidance(self):
        readme = docs.README.read_text(encoding="utf-8-sig")
        parts = re.split(r"(?m)^## (?:English|" + JA + r")\s*$", readme)
        self.assertEqual(len(parts), 3, "Expected separate English and Japanese README sections")
        runbook = docs.RUNBOOK.read_text(encoding="utf-8-sig")
        missing = []
        for label, section in (("English", parts[1]), ("Japanese", parts[2]), ("Runbook", runbook)):
            text = docs.normalize(section).replace("\\ ", " ")
            requirements = {
                "views": ("--view", r"\bcompact\b", r"\bchat\b", r"\braw\b"),
                "default": ("compact", r"default|\u65e2\u5b9a|\u30c7\u30d5\u30a9\u30eb\u30c8"),
                "full prompt": ("--prompt-file", r"full|entire|verbatim|\u5168\u6587|\u5168\u4f53", r"record|log|\u8a18\u9332|\u4fdd\u5b58"),
                "private input": (r"stdin|standard input|\u6a19\u6e96\u5165\u529b|\u30ea\u30c0\u30a4\u30ec\u30af\u30c8",
                                  PRIVATE_INPUT + r"|\u8a18\u9332\u3057\u306a|\u8a18\u9332\u3055\u308c\u306a|\u975e\u8a18\u9332|\u6b8b\u3055\u306a"),
                "secrets": (r"--prompt-file|prompt|\u4f9d\u983c\u6587", r"secret|sensitive|credential|\u6a5f\u5bc6|\u8a8d\u8a3c|\u79d8\u5bc6"),
                "log": (r"\.local/live/stream\.jsonl",),
                "raw output": ("--raw-out", r"stdout|standard output|raw output|\u6a19\u6e96\u51fa\u529b|\u751f\u51fa\u529b"),
                "official handoff": ("--handoff-out", r"extract|final|JSON object|\u62bd\u51fa|\u6700\u7d42"),
                "Claude": (r"\bclaude\b", "--output-format[ =]stream-json", "--verbose", "--include-partial-messages"),
                "Codex": (r"\bcodex\b.{0,80}\bexec\b", r"--json\b(?!-)"),
            }
            if label != "Runbook":
                requirements["local only"] = (r"log|\u30ed\u30b0",
                                              r"local[ -]only|locally|do not share|private|\u30ed\u30fc\u30ab\u30eb|\u5171\u6709\u3057\u306a")
                requirements["command secrets"] = (
                    r"command|\u30b3\u30de\u30f3\u30c9",
                    r"mask|redact|scrub|\u30de\u30b9\u30af|\u4f0f\u305b|\u96a0\u3055|\u79d8\u533f",
                    r"not|no |never|without|n't|\u3057\u306a|\u3055\u308c\u306a|\u305b\u305a|\u306a\u3044|\u307e\u305b\u3093|\u305d\u306e\u307e\u307e",
                )
            for meaning, terms in requirements.items():
                if not docs.together(text, terms, 24 if meaning == "default" else 480):
                    missing.append(f"{label} {meaning}")
        self.assertFalse(missing, "\n".join(missing))

    def test_fm_224_orchestration_guidance(self):
        raw = docs.RUNBOOK.read_text(encoding="utf-8-sig")
        text = docs.normalize(raw).replace("\\ ", " ")
        for terms in (
            ("Stage 1", "proposal|propose", "read[- ]only", "--raw-out"),
            ("Stage 2", "approv", "--handoff-out", "extract|save"),
            ("independent review", "fresh|new|separate", "session"),
            ("independent review", "read[- ]only"),
            (r"\brun\b", r"(?:no|not|never|without|n't).{0,40}permissions?|permissions? (?:stay|remain)", "approv"),
            ("--prompt-file", "standard input|stdin|redirect", PRIVATE_INPUT),
        ):
            self.assertTrue(docs.together(text, terms, 480), terms)
        self.assertNotRegex(text, r"(?i)\brun\b.{0,30}(?:needs no approval|skips approval|ignores permissions)")
        commands = re.findall(r"devctl\.py\s+run\b[^\n]*", raw.replace("\\\n", " "))
        recorded = []
        for command in commands:
            options, sep, child = " ".join(command.split()).partition(" -- ")
            if "--prompt-file" not in command:
                continue
            self.assertTrue(sep, command)
            self.assertIn("--prompt-file", options)
            self.assertNotRegex(child, r"\s<\s")
            self.assertNotIn("--dangerously-skip-permissions", child)
            if "--provider claude-code" in options:
                self.assertRegex(child, r"\bclaude\b.*--output-format[ =]stream-json")
                self.assertIn("--verbose", child)
                self.assertIn("--include-partial-messages", child)
            elif "--provider codex" in options:
                self.assertRegex(child, r"\bcodex\b.*\bexec\b.*--json\b")
            recorded.append(command)
        self.assertTrue(recorded, "Show run --prompt-file before the child command.")


if __name__ == "__main__":
    unittest.main()
