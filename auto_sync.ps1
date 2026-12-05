# 로컬 변경 → GitHub 자동 반영 (.gitignore에 허용된 파일만 대상). 작업 스케줄러가 5분마다 실행.
$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot
$log = Join-Path $PSScriptRoot "sync.log"
function Log($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }

git add -A 2>$null
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) { exit 0 }          # 변경 없음

$files = (git -c core.quotepath=false diff --cached --name-only) -join ", "
git commit -q -m "Auto-sync $(Get-Date -Format 'yyyy-MM-dd HH:mm')" 2>$null
git push -q origin main 2>$null
if ($LASTEXITCODE -eq 0) { Log "pushed: $files" } else { Log "push FAILED: $files" }
