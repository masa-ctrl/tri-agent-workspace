# Common rules

## Sandbox policy

`<WORKSPACE_ROOT>` is the directory that contains `.devconfig/`. Its location and name can differ in each environment.
This workspace is a sandbox used only for development, and the rules below apply to every project in it.

### Absolute rules

1. **Do not change or create files outside this workspace root (`<WORKSPACE_ROOT>`)**
   - Do not change system or user settings (`/usr/local`, `~/.config`, shell configuration files, the Windows registry and so on) without permission
   - Do not create files directly in the home directory

2. **Keep projects independent**
   - Each project is self-contained in its own directory
   - Do not create implicit dependencies between projects
   - Put tools that need to be shared in `shared-tools/`, explicitly

3. **Keep build output inside the project**
   - Write it to `.local/build/` in each project
   - Do not install into shared system directories

4. **Confirm before installing anything new**
   - You may run tools that are already installed, and restore declared local dependencies, freely without approval
   - Before installing a new tool system-wide or globally, always confirm with the PM. This applies on every OS and includes `brew`, `apt`, `winget` and `scoop`
   - Do not add a new external dependency to a project without permission either. Confirm with the PM first
   - Always confirm before any operation that needs administrator rights (`sudo`, or running as administrator on Windows)
   - As a rule, `pip install` into the system Python and `npm install -g` are forbidden. Use a virtual environment or local dependencies inside the project

5. **Do not write fixed paths**
   - Do not write absolute paths that depend on a user name or home directory in scripts, templates, skills or documents
   - Use `<WORKSPACE_ROOT>` or relative paths

## Directory layout

```text
<WORKSPACE_ROOT>/
├── .devconfig/          # Shared settings, templates and the management CLI (devctl.py)
├── shared/
│   ├── skills/          # Skills shared by all agents
│   └── knowledge/       # Knowledge across projects (drafts/ awaits PM review)
├── shared-tools/        # Tools shared by several projects
├── my-oss/              # Your own OSS projects
├── external/            # External projects
├── experiments/         # Experiments and learning
├── AGENTS.md            # Link to or copy of this file (also CLAUDE.md and GEMINI.md)
├── .agents/skills/      # Links to or copies of shared/skills
└── .claude/skills/      # Links to or copies of shared/skills
```

Do not edit `AGENTS.md`, `CLAUDE.md` or `GEMINI.md` at the root directly. Edit `.devconfig/global-rules.md` instead.
Where they are placed as copies, run `bootstrap` again after editing.

## Creating a project

Run one of these in `<WORKSPACE_ROOT>`. They all do the same thing.

```bash
# Any OS (on Windows, use py -3 instead of python3)
python3 .devconfig/devctl.py new-project <category>/<project_name>

# macOS / Linux / Git Bash
sh .devconfig/new-project.sh <category>/<project_name>
```

```powershell
# Windows PowerShell
.\.devconfig\new-project.ps1 <category>/<project_name>
```

Examples:

```bash
python3 .devconfig/devctl.py new-project my-oss/demo-app
python3 .devconfig/devctl.py new-project experiments/rust-learning --non-interactive --naming rust
```

Agents add `--non-interactive`, so that the command does not wait for input.

See `.devconfig/README.md` for the other management commands.
