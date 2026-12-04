# Instala o runtime oficial e prepara o Qwen local; não altera os datasets.
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskOllama = Get-Command ollama -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $taskOllama) {
    $taskOllama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (-not (Test-Path -LiteralPath $taskOllama)) {
        winget install --id Ollama.Ollama --exact --source winget --scope user --silent --disable-interactivity --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -ne 0) { throw 'Não foi possível instalar o Ollama.' }
    }
}
try { $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 3 }
catch {
    $env:OLLAMA_HOST = '127.0.0.1:11434'
    $env:OLLAMA_NUM_PARALLEL = '1'
    $env:OLLAMA_MAX_LOADED_MODELS = '1'
    Start-Process -FilePath $taskOllama -ArgumentList 'serve' -WindowStyle Hidden
    $taskReady = $false
    for ($taskAttempt = 0; $taskAttempt -lt 15; $taskAttempt++) {
        try { $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 1; $taskReady = $true; break }
        catch { Start-Sleep -Seconds 1 }
    }
    if (-not $taskReady) { throw 'O Ollama não respondeu. Abre o Ollama e volta a executar este script.' }
}
& $taskOllama pull qwen3:8b
if ($LASTEXITCODE -ne 0) { throw 'Falhou o download do Qwen.' }
& $taskOllama create steam-analytics-qwen -f (Join-Path $taskRoot 'rag\Modelfile')
if ($LASTEXITCODE -ne 0) { throw 'Falhou a preparação do modelo local.' }
Write-Output 'Qwen preparado. Executa: python -m streamlit run streamlit_app/app.py'
