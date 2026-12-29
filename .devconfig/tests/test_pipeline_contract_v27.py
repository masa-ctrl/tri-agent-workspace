"""QA-PUB27-001 / v2.7-FM-1. Message event schema, bilingual README and English runbook."""

import json
import re
import unittest

import test_devctl_v24 as live
import test_pipeline_contract_v21 as docs
from test_devctl_v27 import CAPTURE, COMMON, FROM, TO, PostCase, addressed, said
from test_pipeline_contract_v24 import SCHEMA, accepts
from test_pipeline_contract_v25 import JA


SOURCE = {"from_role": live.ROLES[0], "from_provider": live.PLAIN}
TARGET = {"to_role": live.ROLES[1], "to_provider": live.CLAUDE}
POST = r"\bpost(?:s|ed|ing)?\b|\u6295\u7a3f"
SECRETS = r"secret|sensitive|credential|confidential|\u6a5f\u5bc6|\u8a8d\u8a3c\u60c5\u5831|\u79d8\u5bc6"
SELF_REPORTED = (r"self-(?:reported|declared|asserted)|(?:\bnot|\bnever|n't)\b.{0,20}(?:verif|authenticat|check)|"
                 r"\u81ea\u5df1\u7533\u544a|"
                 r"(?:\u78ba\u8a8d|\u691c\u8a3c|\u8a8d\u8a3c)(?:\u3057\u306a|\u3055\u308c(?:\u306a|\u307e\u305b)|\u305b\u305a)")


def load():
    return json.loads(SCHEMA.read_bytes())


def legacy(kind):
    row = live.event("body", type=kind)
    return dict(row, exit_code=0, duration_ms=0) if kind == "end" else row


class MessageSchema(PostCase):
    def test_fm_273_message_schema(self):
        schema = load()
        self.assertEqual(set(schema["properties"]["type"]["enum"]), {*live.TYPES, "prompt", "message"})
        self.assertEqual(set(schema["required"]), COMMON)
        self.assertIs(schema["additionalProperties"], False)
        prompt = live.event("request", type="prompt")
        for role in live.ROLES:
            for provider in live.PROVIDERS:
                for row in (dict(prompt, from_role=role, from_provider=provider),
                            said("speech", to_role=role, to_provider=provider),
                            said("speech", role=role, provider=provider)):
                    self.assertTrue(accepts(schema, row), row)
        for row in (prompt, *map(legacy, live.TYPES)):
            self.assertTrue(accepts(schema, row), row)
        for version in (True, 0, 2, "1"):
            self.assertFalse(accepts(schema, said("speech", version=version)), version)

    def test_fm_274_message_schema_reject(self):
        schema = load()
        prompt, message = live.event("request", type="prompt"), said("speech")
        for base, pair in ((prompt, SOURCE), (message, TARGET)):
            self.assertTrue(accepts(schema, dict(base, **pair)),
                            "A valid pair must pass before testing invalid variants.")
            for key in pair:
                self.assertFalse(accepts(schema, dict(base, **{key: pair[key]})), f"only {key}")
                for value in (None, "", "pm", "Codex", 1, []):
                    self.assertFalse(accepts(schema, dict(base, **dict(pair, **{key: value}))), (key, value))
        # Only prompt has a sender, and only message has a recipient.
        self.assertFalse(accepts(schema, dict(prompt, **TARGET)))
        self.assertFalse(accepts(schema, dict(message, **SOURCE)))
        for kind in live.TYPES:
            for pair in (SOURCE, TARGET):
                self.assertFalse(accepts(schema, dict(legacy(kind), **pair)), (kind, pair))
        for key in (*COMMON, "text"):
            self.assertFalse(accepts(schema, {k: v for k, v in message.items() if k != key}), key)
        for key, values in {
            "text": (None, 3, [], "", " \n"), "stream": ("stdout", "stderr"), "tool": ("Read",),
            "summary": ("continued",), "is_error": (False, True), "exit_code": (0,),
            "duration_ms": (0,), "path": ("note.md",),
        }.items():
            for value in values:
                self.assertFalse(accepts(schema, dict(message, **{key: value})), (key, value))

    def test_fm_275_real_output_schema(self):
        schema = load()
        self.post("--text", "no recipient")
        self.post("--text-file", self.prompt, *TO)
        for options in (FROM, ()):
            self.invoke(*self.run_args("--prompt-file", self.prompt, *options, code=CAPTURE + "print('reply')"))
        rows = self.rows()
        self.assertEqual([row["type"] for row in rows],
                         ["message"] * 2 + ["start", "prompt", "text", "end"] * 2)
        for row in rows:
            self.assertTrue(accepts(schema, row), row)
            self.assertFalse(accepts(schema, dict(row, unknown="extra")), row["type"])
        self.assertTrue(accepts(schema, addressed("speech")))


class TimelineGuidance(unittest.TestCase):
    def missing(self, label, text, requirements):
        text = docs.normalize(text).replace("\\ ", " ")
        return [f"{label} {meaning}" for meaning, terms in requirements.items()
                if not docs.together(text, terms, 480)]

    def test_fm_277_post_guidance(self):
        readme = docs.README.read_text(encoding="utf-8-sig")
        parts = re.split(r"(?m)^## (?:English|" + JA + r")\s*$", readme)
        self.assertEqual(len(parts), 3, "Expected separate English and Japanese README sections")
        requirements = {
            "post example": (r"devctl\.py\s+post\b", "--role", "--provider", "--task-id", r"--text(?:-file)?\b"),
            "body options": (r"--text(?![\w-])", "--text-file"),
            "sender": ("--from-role", "--from-provider", "--prompt-file"),
            "recipient": ("--to-role", "--to-provider"),
            "full recording": (POST, r"\bfull|entire|verbatim|\u5168\u6587|\u5168\u4f53", r"record|\blog|\u8a18\u9332"),
            "sensitive content": (POST, SECRETS),
            "log selection": (POST, "--project", r"\.local/live/stream\.jsonl|\blog\b|\u30ed\u30b0"),
            "self-reported speaker": (POST, SELF_REPORTED),
            "formal approval": (POST, r"approval|\u627f\u8a8d", r"-approved\.md"),
        }
        problems = self.missing("English", parts[1], requirements)
        problems += self.missing("Japanese", parts[2], requirements)
        self.assertFalse(problems, "\n".join(problems))

    def test_fm_278_timeline_guidance(self):
        raw = docs.RUNBOOK.read_text(encoding="utf-8-sig")
        problems = self.missing("Runbook", raw, {
            "when to post": (POST, "approv", "finding|review", r"direction|policy|decision|judg"),
            "post is not approval": (
                POST, r"(?:\bnot|\bnever|\bcannot|n't)\b.{0,40}\bapprov(?:al|es?|ed)\b|"
                      r"\bapproval\b.{0,30}(?:\bnot|\bnever|\bcannot|n't)\b.{0,30}(?:replace|post)",
                r"<TASK_ID>-approved\.md"),
            "self-reported speaker": (POST, SELF_REPORTED),
            "sensitive content": (POST, SECRETS),
        })
        text = docs.normalize(raw)
        if re.search(r"(?i)(?<!no )\bposts?\b(?:(?!\bnot\b|\bnever\b|\bno\b|\bcannot\b|n't).){0,20}"
                     r"\b(?:counts? as|constitutes?|serves? as|is|are) (?:an? |the |formal |proof of |evidence of )*approval\b",
                     text):
            problems.append("Runbook treats a post as approval")
        commands = raw.replace("\\\n", " ")

        def value(options, flag):
            found = re.search(flag + r"[ =]+(\S+)", options)
            return found and found.group(1)

        recorded = [c.partition(" -- ")[0] for c in re.findall(r"devctl\.py\s+run\b[^\n]*", commands)
                    if "--prompt-file" in c]
        self.assertTrue(recorded, "Expected an example of run --prompt-file")
        for options in recorded:
            pair = value(options, "--from-role"), value(options, "--from-provider")
            if pair[0] not in live.ROLES or pair[1] not in live.PROVIDERS:
                problems.append(f"Runbook example without a sender: {' '.join(options.split())}")
            elif pair == (value(options, "--role"), value(options, "--provider")):
                problems.append(f"Runbook example addressed to its sender: {' '.join(options.split())}")
        posts = [c for c in re.findall(r"devctl\.py\s+post\b[^\n]*", commands) if "--task-id" in c]
        if not posts:
            problems.append("Runbook has no devctl.py post example")
        for command in posts:
            if not re.search(r"--text(?:-file)?[ =]", command):
                problems.append(f"Runbook post example without a body: {command}")
            if ("--to-role" in command) != ("--to-provider" in command):
                problems.append(f"Runbook post example with half a recipient: {command}")
        self.assertFalse(problems, "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
