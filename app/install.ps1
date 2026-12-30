# Installs Gizmo for this Windows user: its own private Python, speech parts, a desktop icon. No admin needed.
param([string]$Source)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$G = Join-Path $env:USERPROFILE 'Gizmo'
# Run as one line in PowerShell (irm ... | iex), it fetches Gizmo itself. Keeping the installer out of the zip
# keeps antivirus from mistaking the zip for malware.
# Run from an unzipped Gizmo folder (right-click, Run with PowerShell): install from the files beside it
if (-not $Source -and $PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'server.py'))) { $Source = $PSScriptRoot }
if (-not $Source) {
  Write-Host 'Downloading Gizmo...' -ForegroundColor Cyan
  $tmp = Join-Path $env:TEMP 'gizmo-download'
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force $tmp | Out-Null
  Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/Meador793/Gizmo-Local-AI-Harness/raw/main/downloads/Gizmo-Windows.zip' -OutFile (Join-Path $tmp 'Gizmo.zip')
  Expand-Archive (Join-Path $tmp 'Gizmo.zip') -DestinationPath $tmp -Force
  $Source = Join-Path $tmp 'Gizmo\app'
}
function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Run($exe, [string[]]$arguments) { & $exe @arguments; if ($LASTEXITCODE) { throw "$exe failed ($LASTEXITCODE)." } }

Step 'Copying Gizmo to your user folder (your settings, memory and files are kept)'
New-Item -ItemType Directory -Force $G | Out-Null
robocopy $Source $G /E /XF settings.json /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copying Gizmo's files failed ($LASTEXITCODE)." }
if (-not (Test-Path (Join-Path $G 'settings.json'))) { Copy-Item (Join-Path $Source 'settings.json') $G }
Set-Location $G
# a Gizmo window left open from an older version must restart to use the new files
Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" |
  Where-Object { $_.CommandLine -like "*$G*server.py*" -or $_.CommandLine -like "*$G*robot.py*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Remove-Item (Join-Path $G '.server.json') -ErrorAction SilentlyContinue

Step 'Checking for Ollama (the AI engine)'
$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
$installed = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'  # where Ollama's own installer puts it
if (-not $ollama -and (Test-Path $installed)) { $ollama = $installed }
if (-not $ollama) {
  # Through winget, Windows' own installer: downloading an .exe and running it silently looks like malware to antivirus
  $winget = (Get-Command winget -ErrorAction SilentlyContinue).Source
  if (-not $winget) {
    Start-Process 'https://ollama.com/download'
    throw 'Install Ollama from the page that just opened, then run the install line in PowerShell again.'
  }
  Step 'Installing Ollama with winget (about 1 GB, no admin needed)'
  & $winget install --id Ollama.Ollama --exact --accept-source-agreements --accept-package-agreements
  if (-not (Test-Path $installed)) { throw 'Ollama did not install. Install it from https://ollama.com/download, then run the install line in PowerShell again.' }
  $ollama = $installed
}

Step 'Getting a private copy of Python (it does not touch any other Python)'
$uv = Join-Path $G 'uv\uv.exe'
if (-not (Test-Path $uv) -or -not (Test-Path (Join-Path $G 'uv\uvx.exe'))) {  # uvx starts many MCP servers
  # uv fetches Python for Gizmo alone; the checksum is PyPI's for this exact file
  $url = 'https://files.pythonhosted.org/packages/c6/3b/0c1e2fe29bb0d87f6ba80b278c70f1d6b773646b548c56e8c99c5e48ac4c/uv-0.13.15-py3-none-win_amd64.whl'
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile uv.zip
  if ((Get-FileHash uv.zip -Algorithm SHA256).Hash -ne '6183584b554ee33119f58fde4fb7b30bbabc31515a8b4f6bcc7933dc9810c97b') {
    Remove-Item uv.zip; throw 'The download did not match its checksum, so it was not used. Try again later.'
  }
  Expand-Archive uv.zip -DestinationPath uvpkg -Force
  New-Item -ItemType Directory -Force uv | Out-Null
  Move-Item -Force uvpkg\uv-0.13.15.data\scripts\uv.exe $uv
  Move-Item -Force uvpkg\uv-0.13.15.data\scripts\uvx.exe (Join-Path $G 'uv\uvx.exe')
  Remove-Item -Recurse -Force uv.zip, uvpkg
}
Run $uv @('venv', '--python', '3.13', '--allow-existing', 'venv')

Step 'Installing the speech and helper software (about 1 GB, first time only)'
Run $uv @('pip', 'install', '--python', 'venv\Scripts\python.exe',
  'faster-whisper==1.2.1', 'ollama==0.6.5', 'openwakeword==0.6.0', 'piper-tts==1.9.1', 'sounddevice==0.5.6',
  'pypdf==7.4.0', 'pillow==13.0.0', 'send2trash==1.8.3', 'mcp==2.4.0',
  'python-docx==1.2.0', 'python-pptx==1.0.2', 'openpyxl==3.1.5')
# reads the offline Wikipedia; Gizmo works without it, so a PC it isn't made for goes on
& $uv pip install --python 'venv\Scripts\python.exe' --only-binary libzim 'libzim==4.1.0'
if ($LASTEXITCODE) { Write-Host 'The offline Wikipedia reader is not available for this PC. Everything else works.' }
# reads PDFs and scans; without it Gizmo reads PDFs in a simpler way
& $uv pip install --python 'venv\Scripts\python.exe' --only-binary liteparse 'liteparse==2.26.0'
if ($LASTEXITCODE) { Write-Host 'The better PDF reader is not available for this PC. Gizmo uses its simpler one.' }

Step 'Downloading the voice and the ears'
if (-not (Test-Path 'en_US-lessac-medium.onnx')) { Run 'venv\Scripts\python.exe' @('-m', 'piper_tts.download_voices', 'en_US-lessac-medium') }
Run 'venv\Scripts\python.exe' @('-c', "from openwakeword.utils import download_models as d; d(['hey_jarvis_v0.1']); from faster_whisper import WhisperModel; WhisperModel('base.en')")

Step 'Checking for an AI model'
# Asked over its local address, never with `ollama list`: that opens Ollama's app when it's closed, and PowerShell then waits for the app to close
function Get-Models { (Invoke-RestMethod -UseBasicParsing -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5).models }
$started = $false; $models = $null
foreach ($try in 1..300) {
  try { $models = @(Get-Models | Where-Object { $_ }); break } catch { }
  if ($try -eq 300) { throw 'Ollama is not answering. Open Ollama from the Start menu, then run the install line again.' }
  if (-not $started -and -not (Get-Process 'OllamaSetup*' -ErrorAction SilentlyContinue)) {  # not while Ollama updates itself
    Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden; $started = $true
  }
  Start-Sleep 1
}
if (-not $models) { Run $ollama @('pull', 'qwen3.5:4b') }

Step 'Putting a Gizmo icon on your desktop'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Gizmo.lnk'))
$link.TargetPath = Join-Path $G 'venv\Scripts\pythonw.exe'
$link.Arguments = '"' + (Join-Path $G 'server.py') + '"'
$link.WorkingDirectory = $G
$link.IconLocation = Join-Path $G 'gizmo.ico'
$link.Description = 'Gizmo, your AI assistant'
$link.Save()

Step 'Done! Opening Gizmo. Next time, just double-click the Gizmo icon on your desktop.'
Start-Process $link.TargetPath -ArgumentList $link.Arguments -WorkingDirectory $G
