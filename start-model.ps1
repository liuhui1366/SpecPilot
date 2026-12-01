param(
    [string]$ModelPath = (Join-Path $PSScriptRoot '..\meeting-room\.build\eval-4b.gguf')
)
$ErrorActionPreference = 'Stop'
$resolvedModel = (Resolve-Path -LiteralPath $ModelPath).Path
docker run -d --rm --name specpilot-local-eval -p 127.0.0.1:18184:8080 --mount "type=bind,source=$resolvedModel,target=/model.gguf,readonly" ghcr.io/ggml-org/llama.cpp:server -m /model.gguf --host 0.0.0.0 --port 8080 --alias specpilot-4b --jinja --reasoning off -t 6 -c 4096
exit $LASTEXITCODE

