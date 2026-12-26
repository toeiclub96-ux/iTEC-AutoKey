# Builds the two files that go on the GitHub "Releases" page. Code changes in app\ do not need this.
#   iTEC AutoKey.exe       the launcher, the only file users need
#   runtime-<number>.zip   Python, libraries and Tesseract
# Run it again only when a library changes. Raise -Runtime by one each time: it also updates version.json.
# Usage:  powershell -ExecutionPolicy Bypass -File build.ps1 -Runtime 1
param(
    [Parameter(Mandatory)][int]$Runtime,
    [string]$Output = (Join-Path $env:TEMP 'iTEC AutoKey-build\release')
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$work = Join-Path $env:TEMP 'iTEC AutoKey-build'
$icon = Join-Path $root 'app\logo.ico'
$name = 'iTEC AutoKey Runtime'
New-Item -ItemType Directory -Force $work, $Output | Out-Null

function Invoke-Build([string[]]$Options) {
    & python -m PyInstaller --noconfirm --clean --windowed --icon $icon --specpath $work `
        --distpath (Join-Path $work 'dist') --log-level ERROR @Options
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with code $LASTEXITCODE" }
}

# The runtime does not contain app\, so PyInstaller cannot see which modules it needs. Include the whole
# standard library, so later code changes can use any of it.
$skip = 'test', 'idlelib', 'turtledemo', 'ensurepip', 'antigravity', 'this', 'venv', 'lib2to3', 'pydoc_data'
$standard = (& python -c "import sys; print(' '.join(m for m in sorted(sys.stdlib_module_names) if m[0] != '_'))").Split(' ') |
    Where-Object { $_ -notin $skip }
$options = @('--onedir', '--name', $name, '--workpath', (Join-Path $work 'work-runtime'),
    '--collect-all', 'tkinterdnd2', '--collect-data', 'pdfminer', '--collect-all', 'customtkinter')
$options += $standard + 'fitz', 'pdfplumber', 'pytesseract' | ForEach-Object { '--hidden-import', $_ }
$options += 'PIL', 'tkinter', 'concurrent', 'ctypes', 'email', 'http', 'importlib', 'json', 'logging', 'urllib', 'xml' |
    ForEach-Object { '--collect-submodules', $_ }
# Optional extras of the libraries that this program never uses. They add hundreds of MB.
$options += 'torch', 'numpy', 'pandas', 'scipy', 'sympy', 'matplotlib', 'IPython', 'pytest', 'flask', 'pywinauto' |
    ForEach-Object { '--exclude-module', $_ }
Invoke-Build ($options + (Join-Path $root 'launcher\host.py'))

# Ship Tesseract too, so other computers need no separate install.
$ocr = 'C:\Program Files\Tesseract-OCR'
$folder = Join-Path $work "dist\$name"
$ocrTarget = Join-Path $folder '_internal\tesseract'
New-Item -ItemType Directory -Force (Join-Path $ocrTarget 'tessdata') | Out-Null
Copy-Item (Join-Path $ocr 'tesseract.exe'), (Join-Path $ocr '*.dll'), (Join-Path $ocr 'doc\LICENSE') $ocrTarget
Copy-Item (Join-Path $ocr 'tessdata\eng.traineddata'), (Join-Path $ocr 'tessdata\tha.traineddata') (Join-Path $ocrTarget 'tessdata')
Copy-Item -Recurse (Join-Path $ocr 'tessdata\configs') (Join-Path $ocrTarget 'tessdata')

Invoke-Build @('--onefile', '--name', 'iTEC AutoKey', '--workpath', (Join-Path $work 'work-launcher'),
    '--paths', (Join-Path $root 'launcher'), (Join-Path $root 'launcher\launcher.py'))
Copy-Item -Force (Join-Path $work 'dist\iTEC AutoKey.exe') $Output

$zip = Join-Path $Output "runtime-$Runtime.zip"
if (Test-Path $zip) { Remove-Item $zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($folder, $zip)

$versionFile = Join-Path $root 'version.json'
$version = (Get-Content $versionFile -Raw | ConvertFrom-Json).version
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
$text = "{`n  `"version`": `"$version`",`n  `"runtime`": $Runtime,`n  `"runtime_sha256`": `"$hash`",`n  `"runtime_size`": $((Get-Item $zip).Length)`n}`n"
[IO.File]::WriteAllText($versionFile, $text)
Get-ChildItem $Output | ForEach-Object { '{0}  {1:N1} MB' -f $_.Name, ($_.Length / 1MB) }
