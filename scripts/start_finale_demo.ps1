# StockProof finale demo launcher
# One-click setup for the in-person demo at the Paytm hackathon
# Usage: .\scripts\start_finale_demo.ps1

param(
    [switch]$SkipAdb,
    [switch]$UsbOnly,
    [int]$Port = 8780
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $projectRoot

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  StockProof Finale Demo Launcher" -ForegroundColor Cyan
Write-Host "  Paytm Build for India AI Hackathon" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# --- Step 1: Check Python environment ---
Write-Host "[1/6] Checking Python environment..." -ForegroundColor Yellow
$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "  ERROR: .venv not found. Run: python -m venv .venv && .\.venv\Scripts\pip install -r requirements-stockproof.txt" -ForegroundColor Red
    exit 1
}
$version = & $python --version 2>&1
Write-Host "  OK: $version" -ForegroundColor Green

# --- Step 2: Check offline OCR readiness ---
Write-Host "[2/6] Checking offline RapidOCR readiness..." -ForegroundColor Yellow
$ocrCheck = & $python -c "import rapidocr_onnxruntime; print('rapidocr OK')" 2>&1
if ($ocrCheck -match "rapidocr OK") {
    Write-Host "  OK: RapidOCR + ONNX Runtime available (offline fallback ready)" -ForegroundColor Green
} else {
    Write-Host "  WARN: RapidOCR not available. OCR will depend on LLM providers only." -ForegroundColor DarkYellow
}

# --- Step 3: Check LLM provider keys ---
Write-Host "[3/6] Checking LLM provider API keys..." -ForegroundColor Yellow
$envFile = Join-Path $projectRoot ".env"
$providerCount = 0
$providers = @(
    @{Name="NVIDIA NIM"; Var="NVIDIA_API_KEY"},
    @{Name="Groq"; Var="GROQ_API_KEY"},
    @{Name="Gemini"; Var="GEMINI_API_KEY"},
    @{Name="OpenRouter"; Var="OPENROUTER_API_KEY"},
    @{Name="Together"; Var="TOGETHER_API_KEY"},
    @{Name="Fireworks"; Var="FIREWORKS_API_KEY"},
    @{Name="Mistral"; Var="MISTRAL_API_KEY"},
    @{Name="OpenAI"; Var="OPENAI_API_KEY"},
    @{Name="HuggingFace"; Var="HF_API_KEY"},
    @{Name="Anthropic"; Var="ANTHROPIC_API_KEY"},
    @{Name="xAI Grok"; Var="XAI_API_KEY"},
    @{Name="SambaNova"; Var="SAMBANOVA_API_KEY"},
    @{Name="Cerebras"; Var="CEREBRAS_API_KEY"},
    @{Name="DeepSeek"; Var="DEEPSEEK_API_KEY"},
    @{Name="GitHub Models"; Var="GITHUB_TOKEN"}
)

foreach ($p in $providers) {
    $val = [System.Environment]::GetEnvironmentVariable($p.Var)
    if (-not $val -and (Test-Path $envFile)) {
        $line = Get-Content $envFile | Where-Object { $_ -match "^$($p.Var)=" }
        if ($line) { $val = ($line -split "=", 2)[1].Trim('"').Trim("'") }
    }
    if ($val) {
        Write-Host "  OK: $($p.Name)" -ForegroundColor Green
        $providerCount++
    }
}

if ($providerCount -eq 0) {
    Write-Host "  WARN: No LLM API keys found. Vision extraction will use offline OCR only." -ForegroundColor DarkYellow
} else {
    Write-Host "  $providerCount provider(s) configured for Vision LLM cascade" -ForegroundColor Cyan
}

# --- Step 4: ADB reverse for Android phone ---
if (-not $SkipAdb) {
    Write-Host "[4/6] Setting up ADB for phone demo..." -ForegroundColor Yellow
    $adb = Get-Command adb -ErrorAction SilentlyContinue
    if ($adb) {
        $devices = & adb devices 2>&1
        $connected = ($devices | Select-String -Pattern "device$").Count
        if ($connected -gt 0) {
            & adb reverse tcp:$Port tcp:$Port 2>&1 | Out-Null
            Write-Host "  OK: ADB reverse port $Port bound. Phone can reach server at http://localhost:$Port" -ForegroundColor Green

            # Check if APK is installed
            $pkg = & adb shell pm list packages 2>&1 | Select-String "stockproof"
            if ($pkg) {
                Write-Host "  OK: StockProof APK installed on device" -ForegroundColor Green
            } else {
                $apk = Join-Path $projectRoot "android\build\stockproof-debug.apk"
                if (Test-Path $apk) {
                    Write-Host "  Installing StockProof APK..." -ForegroundColor Yellow
                    & adb install $apk 2>&1 | Out-Null
                    Write-Host "  OK: APK installed" -ForegroundColor Green
                } else {
                    Write-Host "  WARN: APK not found at $apk. Install manually." -ForegroundColor DarkYellow
                }
            }
        } else {
            Write-Host "  WARN: No Android device connected. Plug in USB or skip with -SkipAdb" -ForegroundColor DarkYellow
        }
    } else {
        Write-Host "  WARN: adb not found in PATH. Install Android SDK platform-tools." -ForegroundColor DarkYellow
    }
} else {
    Write-Host "[4/6] Skipping ADB setup (-SkipAdb)" -ForegroundColor DarkGray
}

# --- Step 5: Kill any existing server on the port ---
Write-Host "[5/6] Checking port $Port..." -ForegroundColor Yellow
$existing = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "  Port $Port is in use. Stopping existing process..." -ForegroundColor DarkYellow
    Stop-Process -Id (Get-Process -Id $existing.OwningProcess).Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
}
Write-Host "  OK: Port $Port is free" -ForegroundColor Green

# --- Step 6: Start the server ---
Write-Host "[6/6] Starting StockProof server on port $Port..." -ForegroundColor Yellow
Write-Host ""
Write-Host "============================================" -ForegroundColor Green
Write-Host "  DEMO READY" -ForegroundColor Green
Write-Host "  Browser:  http://127.0.0.1:$Port" -ForegroundColor Green
Write-Host "  Phone:    http://localhost:$Port (via ADB reverse)" -ForegroundColor Green
Write-Host "  Stop:     Ctrl+C" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Green
Write-Host ""
Write-Host "Quick demo steps:" -ForegroundColor Cyan
Write-Host "  1. Click 'Load sample case' on browser" -ForegroundColor White
Write-Host "  2. Show reconciliation: Tea 250g = 60 packs" -ForegroundColor White
Write-Host "  3. Open source inspection (OCR highlights)" -ForegroundColor White
Write-Host "  4. Save sealed version, show audit trail" -ForegroundColor White
Write-Host "  5. Share with surveyor, show review link" -ForegroundColor White
Write-Host "  6. On phone: scan a document with Camera2" -ForegroundColor White
Write-Host "  7. Show Stock Ledger and Cover Check tabs" -ForegroundColor White
Write-Host ""

& $python -m stockproof --port $Port
