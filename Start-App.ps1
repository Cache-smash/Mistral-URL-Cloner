$ErrorActionPreference = "Stop"

foreach ($command in @("doppler", "uv")) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$command is required but was not found on PATH."
    }
}

doppler run --only-secrets -- uv run uvicorn app:app --host 127.0.0.1 --port 8000
