param(
    [string]$PalId = "pb465878d68c",
    [string]$EnvPath = "backend/.env",
    [string]$GeminiModel = "gemini-3.8-flash"
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $EnvPath)) { throw "Cannot find $EnvPath. Run this script from the project root." }

function Read-DotEnvValue([string]$Name) {
    $line = Get-Content $EnvPath | Where-Object { $_ -match "^\s*$Name\s*=" } | Select-Object -Last 1
    if (-not $line) { return "" }
    $value = ($line -replace "^\s*$Name\s*=", "").Trim()
    if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    return $value
}

$tavusKey = Read-DotEnvValue "TAVUS_API_KEY"
$geminiKey = Read-DotEnvValue "GEMINI_API_KEY"
if (-not $tavusKey) { throw "TAVUS_API_KEY is missing from $EnvPath" }
if (-not $geminiKey) { throw "GEMINI_API_KEY is missing from $EnvPath" }

$headers = @{ "x-api-key" = $tavusKey }
$uri = "https://tavusapi.com/v2/pals/$PalId"
$current = Invoke-RestMethod -Uri $uri -Headers $headers -Method Get
if (-not $current.system_prompt) {
    throw "The selected PAL has no system_prompt. Use your original Full PAL (pb465878d68c), not the Echo PAL."
}

$ops = @(
    @{ op = "replace"; path = "/pipeline_mode"; value = "full" },
    @{ op = "add"; path = "/layers/llm/model"; value = $GeminiModel },
    @{ op = "add"; path = "/layers/llm/base_url"; value = "https://generativelanguage.googleapis.com/v1beta/openai" },
    @{ op = "add"; path = "/layers/llm/api_key"; value = $geminiKey },
    @{ op = "add"; path = "/layers/llm/speculative_inference"; value = $true }
)
$body = ConvertTo-Json -InputObject $ops -Depth 20 -Compress
Invoke-RestMethod -Uri $uri -Headers $headers -Method Patch -ContentType "application/json" -Body $body | Out-Null

$verified = Invoke-RestMethod -Uri $uri -Headers $headers -Method Get
$mode = $verified.pipeline_mode
$llm = $verified.layers.llm
if ($mode -ne "full" -or $llm.model -ne $GeminiModel -or $llm.base_url -notlike "*generativelanguage.googleapis.com/v1beta/openai*") {
    throw "PAL update returned, but verification did not match. Inspect the PAL with GET /v2/pals/$PalId before using it."
}
Write-Host "Verified Full PAL configured with Gemini custom LLM." -ForegroundColor Green
Write-Host "PAL ID: $PalId"
Write-Host "Mode: $mode"
Write-Host "Model: $($llm.model)"
Write-Host "Base URL: $($llm.base_url)"
Write-Host "The Gemini key is not displayed."
