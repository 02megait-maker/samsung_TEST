# 로컬 변경 → GitHub 자동 반영 (.gitignore에 허용된 파일만 대상).
# 10초마다 확인. 변경이 감지된 뒤 한 번 더(10초 뒤) 상태가 같을 때만 올려, 저장 중인 파일이 올라가는 것을 막는다.
# 작업 스케줄러가 로그온 시 + 5분마다 실행(이미 실행 중이면 무시).
$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot
$log = Join-Path $PSScriptRoot "sync.log"
function Log($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }
Log "watcher started"

$prev = ""
while ($true) {
    $state = (git -c core.quotepath=false status --porcelain --untracked-files=all 2>$null) -join "|"
    if ($state) {
        # 파일 크기·수정시각까지 포함해 저장 중 여부 판단
        $sig = $state + "|" + ((git ls-files -m -o --exclude-standard 2>$null | ForEach-Object { (Get-Item -LiteralPath $_ -ErrorAction SilentlyContinue) } | ForEach-Object { "$($_.Length):$($_.LastWriteTimeUtc.Ticks)" }) -join ",")
        if ($sig -eq $prev) {
            git add -A 2>$null
            git diff --cached --quiet
            if ($LASTEXITCODE -ne 0) {
                $files = (git -c core.quotepath=false diff --cached --name-only) -join ", "
                git commit -q -m "Auto-sync $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" 2>$null
                git push -q origin main 2>$null
                if ($LASTEXITCODE -eq 0) { Log "pushed: $files" } else { Log "push FAILED: $files" }
            }
            $prev = ""
        } else { $prev = $sig }
    } else { $prev = "" }
    Start-Sleep -Seconds 10
}
