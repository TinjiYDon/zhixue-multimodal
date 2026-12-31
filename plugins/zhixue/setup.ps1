$ErrorActionPreference = 'Stop'
foreach ($exe in @('ffmpeg','ffprobe','python')) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { throw "Install $exe and add it to PATH before setup." }
}
$runtime = Join-Path $env:USERPROFILE '.zhixue/runtime'
python -m venv $runtime
if ($LASTEXITCODE) {throw 'Python environment creation failed'}
& (Join-Path $runtime 'Scripts/python.exe') -m pip install faster-whisper yt-dlp
if ($LASTEXITCODE) {throw 'Media dependency installation failed'}
