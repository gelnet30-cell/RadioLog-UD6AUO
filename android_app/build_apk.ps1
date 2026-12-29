$ErrorActionPreference = 'Stop'

$project = Split-Path -Parent $PSScriptRoot
$work = $PSScriptRoot
$sdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
$platform = Join-Path $sdk 'platforms\android-34\android.jar'
$buildTools = Join-Path $sdk 'build-tools\34.0.0'
$compiled = Join-Path $work 'compiled'
$classes = Join-Path $work 'classes'
$dex = Join-Path $work 'dex'
$unsigned = Join-Path $work 'unsigned.apk'
$aligned = Join-Path $work 'aligned.apk'
$keystore = Join-Path $work 'field.jks'
$apk = Join-Path $project 'phone_qso.apk'

foreach ($dir in @($compiled, $classes, $dex)) {
    if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
    New-Item -ItemType Directory -Path $dir | Out-Null
}
foreach ($file in @($unsigned, $aligned, $apk)) {
    if (Test-Path $file) { Remove-Item $file -Force }
}
$assets = Join-Path $work 'assets'
New-Item -ItemType Directory -Path $assets -Force | Out-Null
Copy-Item (Join-Path $project 'phone_qso.html') (Join-Path $assets 'phone_qso.html') -Force
# aapt2 на Windows не принимает кириллицу в пути -A: используем ASCII-путь.
$assetsTemp = Join-Path $env:TEMP 'opencode\radio_apk_assets'
New-Item -ItemType Directory -Path $assetsTemp -Force | Out-Null
Copy-Item (Join-Path $project 'phone_qso.html') (Join-Path $assetsTemp 'phone_qso.html') -Force
$resTemp = Join-Path $env:TEMP 'opencode\radio_apk_res'
if (Test-Path $resTemp) { Remove-Item $resTemp -Recurse -Force }
Copy-Item (Join-Path $work 'res') $resTemp -Recurse -Force

Write-Host '==> javac'
& javac -source 8 -target 8 -classpath $platform -d $classes `
    (Join-Path $work 'src\ud6auo\fieldjournal\MainActivity.java')

Write-Host '==> d8'
& java -cp (Join-Path $buildTools 'lib\d8.jar') com.android.tools.r8.D8 `
    --lib $platform --min-api 21 --output $dex `
    (Join-Path $classes 'ud6auo\fieldjournal\MainActivity.class')

Write-Host '==> aapt2 compile'
& (Join-Path $buildTools 'aapt2.exe') compile --dir $resTemp -o $compiled

$flats = @(Get-ChildItem $compiled -Recurse -Filter '*.flat' | ForEach-Object { $_.FullName })
if ($flats.Count -eq 0) { throw 'aapt2 не создал скомпилированные ресурсы' }

Write-Host '==> aapt2 link'
$linkArgs = @(
    'link', '-o', $unsigned, '-I', $platform,
    '--manifest', (Join-Path $work 'AndroidManifest.xml'),
    '--auto-add-overlay', '--version-code', '1', '--version-name', '1.0'
)
foreach ($flat in $flats) { $linkArgs += @('-R', $flat) }
$linkArgs += @('-A', $assetsTemp)
& (Join-Path $buildTools 'aapt2.exe') @linkArgs

Write-Host '==> add classes.dex'
Push-Location $dex
& jar uf $unsigned 'classes.dex'
Pop-Location

Write-Host '==> zipalign'
& (Join-Path $buildTools 'zipalign.exe') -f -p 4 $unsigned $aligned

if (-not (Test-Path $keystore)) {
    Write-Host '==> keytool'
    & keytool -genkeypair -v -keystore $keystore -storepass 123456 -keypass 123456 `
        -alias field -keyalg RSA -keysize 2048 -validity 10000 `
        -dname 'CN=FieldJournal, OU=UD6AUO, O=UD6AUO, L=Unknown, ST=Unknown, C=RU' | Out-Null
}

Write-Host '==> apksigner'
$signer = Join-Path $buildTools 'lib\apksigner.jar'
& java -jar $signer sign --ks $keystore --ks-pass 'pass:123456' `
    --key-pass 'pass:123456' --out $apk $aligned
& java -jar $signer verify --verbose $apk

Write-Host "APK: $apk"
