param(
    [string]$SdkDir = "E:\Android\Sdk",
    [string]$BuildToolsVersion = "36.0.0",
    [string]$PlatformVersion = "android-36"
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = Join-Path $Root "build"
$ResFlat = Join-Path $BuildDir "res_flat"
$GenDir = Join-Path $BuildDir "gen"
$ObjDir = Join-Path $BuildDir "obj"
$DexDir = Join-Path $BuildDir "dex"

$BuildTools = Join-Path $SdkDir "build-tools\$BuildToolsVersion"
$AndroidJar = Join-Path $SdkDir "platforms\$PlatformVersion\android.jar"
$Aapt2 = Join-Path $BuildTools "aapt2.exe"
$D8 = Join-Path $BuildTools "d8.bat"
$ZipAlign = Join-Path $BuildTools "zipalign.exe"
$ApkSigner = Join-Path $BuildTools "apksigner.bat"
$JavaHome = $env:JAVA_HOME
if (-not $JavaHome) { $JavaHome = "C:\Program Files\Microsoft\jdk-21.0.11.10-hotspot" }
$Javac = Join-Path $JavaHome "bin\javac.exe"
$Keytool = Join-Path $JavaHome "bin\keytool.exe"

foreach ($tool in @($AndroidJar, $Aapt2, $D8, $ZipAlign, $ApkSigner, $Javac, $Keytool)) {
    if (-not (Test-Path $tool)) {
        throw "Required Android build tool not found: $tool"
    }
}

foreach ($d in @($ResFlat, $GenDir, $ObjDir, $DexDir)) {
    if (Test-Path $d) { Remove-Item -Recurse -Force $d }
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}

Write-Host "[1/6] Compiling Android resources with aapt2..."
& $Aapt2 compile --dir (Join-Path $Root "res") -o (Join-Path $ResFlat "resources.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "[2/6] Linking resources and manifest..."
$BaseApk = Join-Path $BuildDir "base.apk"
& $Aapt2 link `
    -o $BaseApk `
    -I $AndroidJar `
    --manifest (Join-Path $Root "AndroidManifest.xml") `
    --java $GenDir `
    --auto-add-overlay `
    (Join-Path $ResFlat "resources.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[3/6] Compiling Java sources..."
$JavaFiles = @(Get-ChildItem -Recurse -Path (Join-Path $Root "src"), $GenDir -Filter "*.java" | ForEach-Object { $_.FullName })
& $Javac --release 11 -classpath $AndroidJar -d $ObjDir @JavaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[4/6] Converting bytecode to DEX with d8..."
$ClassFiles = @(Get-ChildItem -Recurse -Path $ObjDir -Filter "*.class" | ForEach-Object { $_.FullName })
& $D8 --min-api 26 --lib $AndroidJar --output $DexDir @ClassFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[5/6] Packaging and aligning APK..."
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$UnalignedApk = Join-Path $BuildDir "unaligned.apk"
Copy-Item -Force $BaseApk $UnalignedApk
$Zip = [System.IO.Compression.ZipFile]::Open($UnalignedApk, [System.IO.Compression.ZipArchiveMode]::Update)
try {
    [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($Zip, (Join-Path $DexDir "classes.dex"), "classes.dex", [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
} finally {
    $Zip.Dispose()
}

$AlignedApk = Join-Path $BuildDir "aligned.apk"
if (Test-Path $AlignedApk) { Remove-Item -Force $AlignedApk }
& $ZipAlign -f 4 $UnalignedApk $AlignedApk
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "[6/6] Signing and verifying debug APK..."
$Keystore = Join-Path $BuildDir "debug.keystore"
if (-not (Test-Path $Keystore)) {
    & $Keytool -genkeypair -v -keystore $Keystore -storepass android -alias stockproofdebug -keypass android -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=StockProof Debug, O=StockProof, C=IN" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "keytool failed" }
}

$FinalApk = Join-Path $BuildDir "stockproof-debug.apk"
if (Test-Path $FinalApk) { Remove-Item -Force $FinalApk }
& $ApkSigner sign --ks $Keystore --ks-pass pass:android --key-pass pass:android --ks-key-alias stockproofdebug --out $FinalApk $AlignedApk
if ($LASTEXITCODE -ne 0) { throw "apksigner sign failed" }

& $ApkSigner verify --print-certs $FinalApk
if ($LASTEXITCODE -ne 0) { throw "apksigner verify failed" }

$SizeKb = [Math]::Round((Get-Item $FinalApk).Length / 1KB, 1)
Write-Host "Built and verified APK: $FinalApk ($SizeKb KB)"
