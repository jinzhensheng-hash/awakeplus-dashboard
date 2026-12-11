$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Python = "C:\Users\kjs66\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if (-not (Test-Path $Python)) {
  throw "Codex bundled Python was not found: $Python"
}

& $Python "$PSScriptRoot\awakeplus_collect.py" --root $Root --latest-count 3 --board-pages 3
if ($LASTEXITCODE -ne 0) {
  throw "AWAKEPLUS collection failed. Check the collection output before publishing."
}
