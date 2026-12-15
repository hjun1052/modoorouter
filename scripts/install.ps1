$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/hjun1052/modoorouter.git"
$InstallDir = if ($env:MODU_INSTALL_DIR) { $env:MODU_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "modoorouter" }
$BinDir = Join-Path $InstallDir "bin"

$Py = Get-Command python -ErrorAction SilentlyContinue
if (-not $Py) { $Py = Get-Command py -ErrorAction SilentlyContinue }
if (-not $Py) {
  Write-Error "Python 3.9+ is required. Install Python from https://www.python.org/downloads/ first."
  exit 1
}

if (Test-Path (Join-Path $InstallDir ".git")) {
  git -C $InstallDir pull --ff-only
} else {
  git clone --depth 1 $RepoUrl $InstallDir
}

# Create mor / modu / modoorouter shims
@"
@echo off
python "%~dp0mor" %*
"@ | Set-Content -Encoding ASCII (Join-Path $BinDir "mor.cmd")
@"
@echo off
python "%~dp0mor" %*
"@ | Set-Content -Encoding ASCII (Join-Path $BinDir "modu.cmd")
@"
@echo off
python "%~dp0mor" %*
"@ | Set-Content -Encoding ASCII (Join-Path $BinDir "modoorouter.cmd")

# Ensure BinDir is on User PATH
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath) { $UserPath = "" }
if ($UserPath.Split(";") -notcontains $BinDir) {
  $NewPath = if ($UserPath) { "$UserPath;$BinDir" } else { $BinDir }
  [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
  $env:Path = "$env:Path;$BinDir"
}

Write-Host ""
Write-Host "ModooRouter installed: $BinDir\mor.cmd (aliases: modu, modoorouter)" -ForegroundColor Green
& (Join-Path $BinDir "mor.cmd") --version
Write-Host ""
Write-Host "Notice: Unofficial open-source community project (not affiliated with SKT, Daum, or Kakao)." -ForegroundColor DarkGray
Write-Host "        Use for personal development & research within each service's terms." -ForegroundColor DarkGray

if (-not $env:CI -and -not $env:MODU_NONINTERACTIVE) {
  $a1 = Read-Host "`n[1/3] Run browser auto-login wizard (mor setup)? [Y/n]"
  if ([string]::IsNullOrWhiteSpace($a1) -or $a1 -match "^[Yy]") {
    & (Join-Path $BinDir "mor.cmd") setup
  }
  $a2 = Read-Host "`n[2/3] Install background API gateway & web dashboard (:8790)? [Y/n]"
  if ([string]::IsNullOrWhiteSpace($a2) -or $a2 -match "^[Yy]") {
    & (Join-Path $BinDir "mor.cmd") service install
    Write-Host "      Dashboard: http://127.0.0.1:8790/" -ForegroundColor Cyan
  }
  $a3 = Read-Host "`n[3/3] Register MCP server for Claude Desktop / Cursor / Claude Code? [y/N]"
  if ($a3 -match "^[Yy]") {
    & (Join-Path $BinDir "mor.cmd") mcp install
  }
  & (Join-Path $BinDir "mor.cmd") omniroute status --check-unregistered *>$null
  if ($LASTEXITCODE -eq 0) {
    $aOmni = Read-Host "`nOmniRoute detected! Register ModooRouter as a free Korean AI provider? [Y/n]"
    if ([string]::IsNullOrWhiteSpace($aOmni) -or $aOmni -match "^[Yy]") {
      & (Join-Path $BinDir "mor.cmd") omniroute install
    }
  }
  if (Get-Command gh -ErrorAction SilentlyContinue) {
    gh auth status *>$null
    if ($LASTEXITCODE -eq 0) {
      gh api /user/starred/hjun1052/modoorouter *>$null
      if ($LASTEXITCODE -ne 0) {
        $a4 = Read-Host "`nStar hjun1052/modoorouter on GitHub to support the project? [Y/n]"
        if ([string]::IsNullOrWhiteSpace($a4) -or $a4 -match "^[Yy]") {
          gh api -X PUT /user/starred/hjun1052/modoorouter *>$null
          if ($LASTEXITCODE -eq 0) {
            Write-Host "Starred! Thank you!" -ForegroundColor Green
          }
        }
      }
    }
  }
}

Write-Host ""
Write-Host "Quickstart:" -ForegroundColor Cyan
Write-Host '  mor "Hello!"        # Instant no-login chat'
Write-Host "  mor dashboard       # OpenRouter-style dashboard (http://127.0.0.1:8790/)"
Write-Host '  mor race "Prompt"   # Fastest-wins parallel query'
