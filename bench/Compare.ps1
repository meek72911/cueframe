# Optional, local 30-second comparison. Only aggregate numbers go to disk.
$ErrorActionPreference = 'Stop'
$labels = @('Idle', 'GameOnly', 'OBS', 'Isocast', 'Cueframe')
$groups = [ordered]@{
    OBS = '^obs(32|64)?$|^obs-browser-page$'
    Isocast = '^isocast(d|-ui|-capture|-browser)?$'
    Cueframe = '^cueframe$'
    Edge = '^msedge(webview2)?$'
    Chrome = '^chrome$'
}

function Get-Sample {
    $values = [ordered]@{Seconds=0; SystemCPU_pct=$null; RAMUsed_MiB=$null
        BusiestGPU_pct=$null; BusiestEncoder_pct=$null}
    try {
        $cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -Property PercentProcessorTime
        $values.SystemCPU_pct = $cpu.PercentProcessorTime
    } catch {}
    try {
        $ram = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory -Property AvailableMBytes
        if ($null -ne $ram.AvailableMBytes) {
            $values.RAMUsed_MiB = [math]::Round($totalMiB - $ram.AvailableMBytes)
        }
    } catch {}
    # Sum process contributions on each physical engine before selecting the busiest.
    try {
        $loads = @{}
        $gpu = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -Property Name,UtilizationPercentage
        foreach ($item in $gpu) {
            if ($null -ne $item.UtilizationPercentage -and
                $item.Name -match '^pid_\d+_(luid_.+_phys_\d+_eng_\d+_engtype_.+)$') {
                $loads[$Matches[1]] += [double]$item.UtilizationPercentage
            }
        }
        foreach ($key in $loads.Keys) {
            $percent = [math]::Min(100.0, [double]$loads[$key])
            if ($percent -gt $values.BusiestGPU_pct) { $values.BusiestGPU_pct = $percent }
            if ($key -match '_engtype_VideoEncode' -and $percent -gt $values.BusiestEncoder_pct) {
                $values.BusiestEncoder_pct = $percent
            }
        }
    } catch {}
    $counters = $null
    try {
        $counters = Get-CimInstance Win32_PerfFormattedData_PerfProc_Process -Property Name,WorkingSetPrivate,PercentProcessorTime
    } catch {}
    foreach ($group in $groups.Keys) {
        $values["${group}CPU_pct"] = $null
        $values["${group}Private_MiB"] = $null
        if (!$counters) { continue }
        $busy = 0.0
        $bytes = 0.0
        foreach ($item in $counters) {
            if (($item.Name -replace '#[0-9]+$', '') -match $groups[$group]) {
                $busy += $item.PercentProcessorTime
                $bytes += $item.WorkingSetPrivate
            }
        }
        $values["${group}CPU_pct"] = [math]::Round($busy / $cores, 2)
        $values["${group}Private_MiB"] = [math]::Round($bytes / 1MB, 1)
    }
    return [pscustomobject]$values
}

Write-Host 'Cueframe | 30-second comparison'
Write-Host 'Start the selected workload first. Keep settings identical for each run.'
Write-Host '1  Idle       2  Game alone       3  OBS       4  Isocast       5  Cueframe'
$choice = Read-Host 'Choose one number from 1 to 5'
if ($choice -notmatch '^[1-5]$') { throw 'No run selected.' }
$label = $labels[[int]$choice - 1]
$videos = [Environment]::GetFolderPath('MyVideos')
if (!$videos) { $videos = Join-Path $env:USERPROFILE 'Videos' }
$directory = Join-Path $videos 'Cueframe\Bench'
[void][IO.Directory]::CreateDirectory($directory)
$file = Join-Path $directory ($label + '-' + [guid]::NewGuid().ToString('N').Substring(0, 10))
$cores = [Environment]::ProcessorCount
$totalMiB = (Get-CimInstance Win32_OperatingSystem -Property TotalVisibleMemorySize).TotalVisibleMemorySize / 1024
if (!$totalMiB) { throw 'Windows memory information unavailable.' }
Write-Host 'Return to your game. Sampling starts in five seconds.'
Start-Sleep -Seconds 5
$clock = [Diagnostics.Stopwatch]::StartNew()
$samples = @(
    while ($clock.Elapsed.TotalSeconds -lt 30) {
        $start = $clock.Elapsed.TotalSeconds
        $row = Get-Sample
        $row.Seconds = [math]::Round($start, 2)
        $row
        $delay = [math]::Min(30.0, $start + 1) - $clock.Elapsed.TotalSeconds
        if ($delay -gt 0) { Start-Sleep -Milliseconds ([math]::Ceiling($delay * 1000)) }
    }
)
$clock.Stop()
$samples | Export-Csv -LiteralPath "$file.csv" -NoTypeInformation -Encoding UTF8
$summary = @(
    "Cueframe comparison | $label | $($samples.Count) samples in $([math]::Round($clock.Elapsed.TotalSeconds,1)) s"
    ''
    '{0,-25} {1,10} {2,10} {3,9}' -f 'Counter', 'Average', 'Peak', 'Samples'
    foreach ($name in $samples[0].PSObject.Properties.Name) {
        if ($name -eq 'Seconds') { continue }
        $numbers = @($samples | ForEach-Object { if ($null -ne $_.$name) { $_.$name } })
        if ($numbers.Count) {
            $result = $numbers | Measure-Object -Average -Maximum
            '{0,-25} {1,10:N2} {2,10:N2} {3,9}' -f $name, $result.Average, $result.Maximum, $numbers.Count
        } else { '{0,-25} unavailable' -f $name }
    }
    ''
    'CPU is a percent of the PC. Private MiB is private resident memory.'
    'The GPU value is the busiest engine across all adapters.'
    'Isocast includes the engine used by Cueframe. Edge and Chrome include all tabs.'
    'These counters cannot measure gameplay stutter, recording drops or audio sync.'
    'Read bench/Guide.txt for comparison steps.'
)
$summary | Set-Content -LiteralPath "$file.txt" -Encoding UTF8
$summary | Write-Host
Write-Host "Saved $label results to Videos\Cueframe\Bench as TXT and CSV."
