$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/hjun1052/modu-ai-cli.git"
$InstallDir = if ($env:MODU_INSTALL_DIR) { $env:MODU_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "modu-ai-cli" }
$BinDir = Join-Path $InstallDir "bin"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python 3.9+ 가 필요합니다."
    exit 1
}

if (Test-Path (Join-Path $InstallDir ".git")) {
    git -C $InstallDir pull --ff-only
} else {
    git clone --depth 1 $RepoUrl $InstallDir
}

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath -notlike "*$BinDir*") {
    [Environment]::SetEnvironmentVariable("Path", "$UserPath;$BinDir", "User")
}
& (Join-Path $BinDir "modu.cmd") --version
