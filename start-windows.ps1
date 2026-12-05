$ErrorActionPreference = 'Stop'
& "$PSScriptRoot\venv\Scripts\python.exe" "$PSScriptRoot\local_server.py"
exit $LASTEXITCODE
