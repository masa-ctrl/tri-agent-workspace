"""QA-V21-001 / FM-065 to FM-080. Check canonical rules and role instructions."""

from pathlib import Path
import re
import unicodedata
import unittest


CONFIG = Path(__file__).resolve().parents[1]
TEMPLATES = CONFIG / "templates"
SKILLS = CONFIG.parent / "shared/skills"
COMMON = TEMPLATES / "AGENTS.md.template"
LEAD = TEMPLATES / "roles/tech-lead.md.template"
DEV = TEMPLATES / "roles/implementer.md.template"
GUIDE = TEMPLATES / "AI_DRIVEN_DEVELOPMENT_PRACTICE.md"
RUNBOOK = SKILLS / "orchestrate-agents/SKILL.md"
QA = SKILLS / "qa-spec-controller/SKILL.md"
MATRIX = SKILLS / "failure-matrix/SKILL.md"
README = CONFIG / "README.md"
GLOBAL = CONFIG / "global-rules.md"

LEADER = r"Tech[ -]*Lead|delegate"
FORBID = r"never|forbid|prohibit|cannot|can't|(?:do|must|may|should|does) not|no\b"
ONLY = r"only|limited to|restricted to|exclusively"
HANDOFF = r"hand[ -]?off"
LIGHT = r"\b(light|minor|trivial)\b"
STANDARD = r"\b(standard|normal|routine)\b"
CRITICAL = r"\b(critical|important|major)\b"
IMPORTANT_ONLY = rf"(?:{ONLY}).{{0,50}}{CRITICAL}|{CRITICAL}.{{0,35}}(?:{ONLY})"
OLD_HANDOFF = (r"YYYY-MM-DD-HHmm-<slug>\.json",
               r"(?:all|every|each|light|minor|standard|normal) (?:tasks?|work).{0,30}require[s]? .{0,20}JSON",
               r"JSON (?:is )?(?:required|mandatory) for (?:all|every|each|light|minor|standard|normal)\b")
MATRIX_NAME = r"matri(?:x|ces)"
ERROR = r"reject|explicit.{0,20}error|fail.{0,15}(?:loud|explicit)|raise.{0,10}error"
SILENT = r"silent|without (?:warning|an error)|quietly"
DEFECT = r"defect|bug|fault"
RETURN = r"send.{0,20}back|return|reject|rework|hand.{0,20}back|request changes"
REASSESS = r"re[- ]?(?:assess|evaluate|classify|check)|review again|escalat|upgrade"


def normalize(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text.replace("`", "").replace("**", ""))


def together(text, terms, span):
    """Match nearby concepts in any order."""
    positions = []
    for term in terms:
        hits = list(re.finditer(term, text, re.I))
        if not hits:
            return False
        positions.append([m.start() for m in hits])
    return any(all(any(start <= p <= start + span for p in group) for group in positions)
               for group in positions for start in group)


class PipelineContract(unittest.TestCase):
    def setUp(self):
        self.problems = []

    def tearDown(self):
        if self.problems:
            self.fail("\n" + "\n".join(self.problems))

    def inspect(self, path, requirements, forbidden=()):
        label = path.relative_to(CONFIG.parent)
        if not path.is_file():
            self.problems.append(f"{label} is missing")
            return
        text = normalize(path.read_text(encoding="utf-8-sig"))
        for meaning, terms in requirements.items():
            if not together(text, terms, 320):
                self.problems.append(f"{label} is missing {meaning}")
        for pattern in forbidden:
            hit = re.search(pattern, text, re.I)
            if hit:
                self.problems.append(f"{label} contradicts the contract with {hit.group()}")

    def test_fm_065_quality_priority(self):
        self.inspect(COMMON, {
            "highest priority for preventing silent corruption and silent passes": (
                SILENT, r"highest|top priority|first priority|above all|most important|priority one|worst",
                r"corruption|wrong|incorrect|invalid result", r"silent pass|undefined|slip through"),
            "explicit errors for unsupported cases": (r"unsupported|undefined", ERROR),
        }, (r"(?:one|1) or fewer (?:returns|rejections).{0,24}(?:success|pass) criteri",))

    def test_fm_066_work_levels(self):
        self.inspect(COMMON, {
            "minimum level plus failure impact": (
                r"mechanical|minimum|floor|type of change|change type", r"impact|risk|consequence"),
            "light work preserves behavior, contracts and criteria and reports the diff": (
                LIGHT, "behavio", r"contract|specification", r"pass|acceptance|verdict",
                r"unchanged|no change|without chang|not (?:affect|change)|preserv", r"diff|report"),
            "standard work confirms the approach and tests local reversible changes": (
                STANDARD, r"local|limited", r"revers|undo|revert|roll back", r"approach|confirm|plan", "test"),
            "new features and changes to public contracts are critical": (
                CRITICAL, r"new feature|add.{0,12}feature", "API", "CLI", "schema", r"layer|boundary"),
            "risk of silently wrong results is critical": (
                CRITICAL, SILENT, r"calculation|wrong|corrupt|incorrect|invalid"),
            "few-line changes that can silently alter values are never downgraded to standard": (
                CRITICAL, r"few lines", SILENT, r"values?|behavio", r"never downgrade|Step 1|critical trigger"),
            "standard requires Step 1 non-applicability and all conditions": (
                STANDARD, r"Step 1", r"all five|all .{0,10}conditions"),
        })

    def test_fm_067_level_boundaries(self):
        self.inspect(COMMON, {
            "specifications, rules and tests excluded from light work": (
                LIGHT, r"spec[s ]|specification|API_REFERENCE", r"rules|polic|AGENTS\.md", "test",
                r"exclud|not |never|at least|or higher|ineligible|cannot"),
            "highest applicable level wins": (
                r"multiple|more than one|overlap|several|conflict", r"higher|highest|stricter|more severe"),
            "reassess during work": (r"during|mid[- ]|discover|while|in progress", REASSESS),
            "reassess the actual final diff": (r"complet|finish|final|end", r"diff|actual changes", REASSESS),
        }, (r"compil.{0,24}error.{0,80}(?:report after|report later|after the fact)",))

    def test_fm_068_separate_roles(self):
        self.inspect(COMMON, {
            "separate lead, implementation and verification for critical work": (
                CRITICAL, LEADER, "implement", r"verif|QA|reviewer", r"separate|distinct|different|independent"),
            "no self-approval": (r"self|own|implementer|author", r"pass|approv|verdict", FORBID),
        })
        self.inspect(LEAD, {
            "no implementation by the lead on critical work": (CRITICAL, "implement", FORBID),
            "no direct fixes after rework": (
                RETURN, r"direct|yourself|own|Tech Lead", r"fix|patch|correct|repair", FORBID),
        }, (r"critical.{0,32}(?:lead|you) (?:can|may) (?:also )?implement",))

    def test_fm_069_neutral_review(self):
        self.inspect(RUNBOOK, {
            "exclude bias and implementer claims": (
                r"review|QA", r"bias|preconception|opinion|claim|assumption|conclusion|prejudg",
                FORBID + r"|exclude|omit|without|withhold"),
            "template only points to requirements, matrix and diff": (
                r"template|request|example|format", "requirement", MATRIX_NAME, "diff",
                r"location|path|link|reference|where", ONLY),
        })

    def test_fm_070_pm_decisions(self):
        pm = r"\bPM\b|human"
        self.inspect(COMMON, {
            "PM five-item authority": (pm, ONLY + r"|sole|exclusive|reserved|final say", r"\bfive\b|5"),
            "requirements changes including external contracts and product policies/defaults": (
                pm, r"requirement.{0,20}chang|chang.{0,20}requirement", r"external contract|product polic|default"),
            "major known limitations or undetectable-error premises": (
                pm, CRITICAL + "|significant|serious", "known limit", r"cannot be detected|undetectable", r"accept|approv"),
            "shared rules": (pm, r"(?:common|shared|global).{0,20}rules", r"revis|chang|updat|amend"),
            "unresolved major disputes including QA objections": (
                pm, r"major|serious|critical|significant",
                r"conflict|dispute|disagreement", r"unresolved|cannot|delegat|beyond", r"objection"),
            "final acceptance": (pm, r"final (?:acceptance|sign.off|approval)"),
            "lead reviews designs and tests and returns work within approved requirements": (
                LEADER, r"approved requirements|within.{0,25}requirements", "design", "test", r"review|approv", RETURN),
            "lead decides details outside three objective criteria directly": (
                LEADER, r"Silent Corruption", r"irreversible|rolled back", r"requirement|external contract", r"directly|without pausing"),
            "pre-start charter applies to critical work only and is omitted for standard and light": (
                r"pre-start charter|charter", CRITICAL, ONLY, r"omit.{0,30}Standard.{0,15}Light|Standard and Light"),
        }, (r"only the PM decides these six items", r"Adopting or rejecting product specifications"))

    def test_fm_071_completion_report(self):
        report = r"complet|final report|report.{0,18}PM|PM.{0,18}report"
        self.inspect(LEAD, {
            "unverified items": (report, r"unverified|untested|not (?:verified|run|tested|checked)|skipped"),
            "dismissed findings": (report, r"dismiss|reject|declin|overrul", r"finding|concern|issue|feedback"),
            "location of original QA verdict": (
                report, r"QA|reviewer|verifier", r"original|verbatim|raw", r"path|location|link"),
            "delegated major decisions and how mistakes would surface": (
                report, r"delegated", r"decision", r"mistake|surface"),
            "reproduce technical disputes and recommend a decision to the PM on value judgments": (
                "reproduc", r"polic|value|trade.off|priorit", r"recommend|propos", "PM"),
        })

    def test_fm_072_uncovered_input(self):
        for path in (COMMON, DEV):
            self.inspect(path, {
                "reject gaps by default and record open_questions": (
                    r"gap|undefined|ambiguous|unspecified|uncovered|not (?:covered|specified|described)",
                    r"default|always|first", ERROR, "open_questions"),
                "unresolved questions block completion": (
                    r"unresolved|open_questions|resolution", r"blocked|cannot complete|not .{0,20}complete|no completion"),
            })

    def test_fm_073_counterexamples(self):
        self.inspect(LEAD, {
            "lead independently adds counterexamples before approving": (
                MATRIX_NAME, r"before.{0,25}approv|prior to approval|during review",
                r"independen|own|yourself", r"counter.?example|edge case|boundary case", r"add|supplement|include|provide"),
        })
        self.inspect(QA, {
            "at least one unseen input per contract in final review": (
                r"final|independent review|after implementation", r"(?:each|every|per) contract",
                r"unseen|undisclosed|not (?:shown|shared|given|seen|disclosed)|never (?:seen|shown)|hasn.t seen",
                r"input|counter.?example|case", r"at least (?:1|one)|(?:1|one) or more|minimum of (?:1|one)"),
        })

    def test_fm_074_defect_regressions(self):
        for path in (QA, MATRIX):
            self.inspect(path, {
                "closing a serious defect requires a matrix entry and regression test": (
                    DEFECT, MATRIX_NAME, r"regression test", r"always|mandatory|condition|until|must|require|before clos|only"),
            })

    def test_fm_075_tracked_matrix(self):
        for path in (LEAD, MATRIX):
            self.inspect(path, {
                "store the approved matrix in tracked documentation": (
                    MATRIX_NAME, "approv", r"git|commit|track|version control",
                    r"docs/(?!STATUS)|specifications/|specification (?:directory|document)"),
            })

    def test_fm_076_handoff_scope(self):
        for path in (COMMON, RUNBOOK):
            self.inspect(path, {
                "handoff JSON mandatory only for critical work": (HANDOFF, "JSON", IMPORTANT_ONLY, r"requir|mandatory|must"),
                "task-based report filename": (r"\.local/handoff/<TASK_ID>-result\.json",),
            }, OLD_HANDOFF)

    def test_fm_077_claude_extraction(self):
        self.inspect(RUNBOOK, {
            "extract structured_output from Claude's outer JSON": (
                "claude", "structured_output", r"extract|read|jq\s+|json\.load|ConvertFrom-Json"),
            "save extracted handoff per task": (
                "structured_output", r"(?:<TASK_ID>|IMPL-\d+|\$[{]?TASK_ID[}]?)-result\.json", r"save|output|writ|>|dump"),
        }, (r"(?<!\w)claude\s+-p\b[^#]{0,500}?--json-schema[^|>]{0,200}>\s*[\"']?\.local/handoff/\S+-result\.json[\"']?(?!\S)",))

    def test_fm_078_staged_diff(self):
        for path in (LEAD, RUNBOOK):
            self.inspect(path, {
                "unstaged test diff": (r"git diff (?:-- )?tests/?(?![a-z0-9_./-])",),
                "staged test diff": (r"git diff --(?:cached|staged) (?:-- )?tests/?(?![a-z0-9_./-])",),
            })

    def test_fm_079_install_policy(self):
        for path in (GLOBAL, COMMON):
            self.inspect(path, {
                "existing tools can run without approval": (
                    r"existing|already installed|preinstalled", r"run|execut|use",
                    r"freely|without|no (?:prior )?(?:permission|approval|confirmation)|approval is not required"),
                "new installations including brew require prior PM approval": (
                    r"new|add", r"install|add", "brew", "PM", r"prior|before|in advance|first",
                    r"confirm|approv|permission|ask|consult"),
            }, (r"(?:brew|winget.{0,8}scoop)\s*\|\s*allowed",
                r"brew.{0,20}(?:no approval|freely install|unconditionally allowed)",
                r"ask (?:the )?PM before (?:using|running) (?:any|existing) system tools"))

    def test_fm_080_documentation_consistency(self):
        for path in (README, COMMON):
            self.inspect(path, {
                "default bulk categories": ("--all", "my-oss", "experiments"),
                "external excluded unless explicitly targeted": (
                    "--all", "external", r"exclud|omit|skip|not (?:include|cover|sync)|only",
                    r"individual|explicit|directly|by path|separately|specify"),
            }, (r"--all.{0,60}all projects.{0,25}my-oss.{0,10}external.{0,10}experiments",))
        for path in (README, GUIDE):
            self.inspect(path, {
                "three work levels": (LIGHT, STANDARD, CRITICAL),
                "handoff JSON required only for critical work": (IMPORTANT_ONLY, HANDOFF, "JSON", r"requir|mandatory|must"),
            }, OLD_HANDOFF)


if __name__ == "__main__":
    unittest.main()
