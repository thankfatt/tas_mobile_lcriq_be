$ErrorActionPreference = "Stop"
python .\scripts\run_tests.py @args
if ($LASTEXITCODE -ne 0) {
    Write-Error "Test runner failed or timed out (exit code $LASTEXITCODE)."
    exit $LASTEXITCODE
}
