# New project wrapper for Windows PowerShell. All logic lives in devctl.py.
# Usage: .\.devconfig\new-project.ps1 <category>/<project_name> [options]
# Keep this file ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without a BOM.
# Do not add param(): it would stop unknown options from reaching @args.

$cli = "$PSScriptRoot\devctl.py"

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $cli new-project @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $cli new-project @args
} else {
    [Console]::Error.WriteLine('Error: Python 3.9 or later was not found.')
    exit 1
}
exit $LASTEXITCODE
