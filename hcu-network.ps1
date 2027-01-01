$ErrorActionPreference = 'Stop'
# ONLY executed in the disposable hosted Windows runner. Do not run on production.
function Snapshot {
    $run = @()
    foreach ($path in @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Run','HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce','HKLM:\Software\Microsoft\Windows\CurrentVersion\Run','HKLM:\Software\Microsoft\Windows\CurrentVersion\RunOnce')) {
        if (Test-Path $path) { $run += (Get-Item $path).GetValueNames() | ForEach-Object { "$path|$_" } }
    }
    $tasks = @(Get-ScheduledTask | ForEach-Object { $_.TaskPath + $_.TaskName })
    $services = @(Get-Service | Select-Object -ExpandProperty Name)
    [pscustomobject]@{Run=$run;Tasks=$tasks;Services=$services}
}
$before=Snapshot
$auditOk=$false
try {
    & auditpol.exe /set /subcategory:'Filtering Platform Connection' /success:enable /failure:enable | Out-Null
    $auditOk=($LASTEXITCODE -eq 0)
} catch { $auditOk=$false }
Write-Output "WFP_AUDIT_ENABLED $auditOk"
$begin=Get-Date
$probeOutput=@(python hcu-probe.py candidate/artifacts/windows/computer-use.exe)
$probeCode=$LASTEXITCODE
$probeOutput | ForEach-Object { Write-Output $_ }
Write-Output "PROBE_EXIT $probeCode"
$after=Snapshot
foreach($kind in @('Run','Tasks','Services')) {
    $delta=@($after.$kind | Where-Object { $_ -notin $before.$kind })
    Write-Output "PERSISTENCE_NEW_ENTRY_COUNT $kind $($delta.Count)"
}
if($auditOk) {
    Start-Sleep -Seconds 3
    try {
        $events=@(Get-WinEvent -FilterHashtable @{LogName='Security'; Id=5154,5155,5156,5157,5158,5159; StartTime=$begin} -ErrorAction Stop)
        $controlPid=($probeOutput | Where-Object { $_ -match '^LOOPBACK_CONTROL_PID ' } | Select-Object -First 1) -replace '^LOOPBACK_CONTROL_PID ',''
        $candidate=0; $control=0; $node=0; $other=0
        foreach($event in $events) {
            $xml=[xml]$event.ToXml(); $values=@{}; foreach($v in $xml.Event.EventData.Data){$values[[string]$v.Name]=[string]$v.'#text'}
            $app=[string]$values['Application']; $procId=[string]$values['ProcessID'];
            if($procId -eq $controlPid){$control++}
            if($app -match '(?i)\\(computer-use|computer-use-windows-provider)\.exe$'){$candidate++; Write-Output "CANDIDATE_WFP_EVENT $($event.Id) $([IO.Path]::GetFileName($app))"}
            elseif($app -match '(?i)\\node\.exe$'){$node++}
            else{$other++}
        }
        Write-Output "WFP_EVENTS control=$control candidate=$candidate node_all=$node other=$other"
        if($control -eq 0){Write-Output 'WFP_SENSOR_UNVERIFIED: control not observed; cannot assert no network'}
    } catch { Write-Output 'WFP_SENSOR_UNVERIFIED: security log unavailable or empty' }
} else { Write-Output 'WFP_SENSOR_UNVERIFIED: audit policy unavailable' }
$remaining=@(Get-Process -Name 'computer-use','computer-use-windows-provider' -ErrorAction SilentlyContinue)
Write-Output "HCU_REMAINING_PROCESS_COUNT $($remaining.Count)"
if($remaining.Count -gt 0){$remaining | Stop-Process -Force; if($probeCode -eq 0){$probeCode=2}}
exit $probeCode
