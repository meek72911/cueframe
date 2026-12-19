# Record a silent generated pattern. No desktop, camera, microphone or live destination.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$app = Join-Path $root 'Cueframe.exe'
$engine = Join-Path $root 'engine/isocast.exe'
$videos = [Environment]::GetFolderPath('MyVideos')
if (!$videos) { $videos = Join-Path $env:USERPROFILE 'Videos' }
$id = 'Check-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$folder = Join-Path (Join-Path $videos 'Cueframe') $id
$server = $null
$status = 1
$details = @()
$fix = 'Check that your Videos folder is writable and has free space.'

function Get-CheckPath([string]$Path) {
    # Rust returns canonical Windows paths with the extended-length prefix.
    if ($Path.StartsWith('\\?\')) { $Path = $Path.Substring(4) }
    $full = [IO.Path]::GetFullPath($Path)
    $base = [IO.Path]::GetFullPath($folder) + [IO.Path]::DirectorySeparatorChar
    if (!$full.StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Output outside this test.'
    }
    return $full
}

Write-Host 'Cueframe | Windows recording check'
Write-Host 'Direct recording of a silent 10-second 720p test pattern. Your screen and devices stay private.'
try {
    [void][IO.Directory]::CreateDirectory($folder)
    $fix = 'Extract the entire ZIP first. Keep Cueframe.exe, bench and engine together.'
    if (![IO.File]::Exists($app) -or ![IO.File]::Exists($engine)) { throw 'Missing files.' }
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $app
    $info.Arguments = 'isocast "' + $engine + '" "' + $folder + '" --headless'
    $info.WorkingDirectory = $root
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.RedirectStandardInput = $true
    $fix = 'Cueframe did not start. Check that you are using 64-bit Windows and the complete package.'
    $server = [Diagnostics.Process]::Start($info)
    $server.StandardInput.Close()
    $discard = $server.StandardError.ReadToEndAsync()
    $line = $server.StandardOutput.ReadLineAsync()
    if (!$line.Wait(15000)) { throw 'Startup timeout.' }
    $url = $line.Result
    if (!$url -or $url -cnotmatch '^http://127\.0\.0\.1:[0-9]{1,5}/[a-f0-9]{40}/$') {
        throw 'Unexpected launcher address.'
    }
    $fix = 'Native recording did not finish. Check disk space and the graphics driver, then run the hardware check in Cueframe.'
    # Direct loopback only. Keep the temporary URL and machine-specific errors out of the log.
    $req = [Net.WebRequest]::Create($url + 'native/check')
    $req.Proxy = $null
    $req.AllowAutoRedirect = $false
    $req.Timeout = 125000
    $req.ReadWriteTimeout = 125000
    $req.Method = 'POST'
    $req.ContentType = 'application/json'
    $req.Headers['Origin'] = ([uri]$url).GetLeftPart([UriPartial]::Authority)
    $req.Headers['X-Cueframe'] = '1'
    $body = [Text.Encoding]::UTF8.GetBytes('{"test_pattern":true,"composite":false,"iso":true,"height":720,"duration_seconds":10}')
    $req.ContentLength = $body.Length
    $stream = $req.GetRequestStream()
    try { $stream.Write($body, 0, $body.Length) } finally { $stream.Dispose() }
    $response = $req.GetResponse()
    try {
        $reader = [IO.StreamReader]::new($response.GetResponseStream(), [Text.Encoding]::UTF8)
        try { $result = $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
    } finally { $response.Dispose() }

    $fix = 'The recording report is missing or incomplete. Check free disk space and try again.'
    if (!$result.report_path -or @($result.files).Count -ne 1) { throw 'Missing report.' }
    $report = [IO.File]::ReadAllText((Get-CheckPath $result.report_path)) | ConvertFrom-Json
    $clip = $result.files[0]
    if (!$clip.exists -or $clip.frames -lt 1 -or $report.files[0].frames -ne $clip.frames -or
        $null -eq $result.dropped_frames -or $report.duration_seconds -ne $result.duration_seconds) {
        throw 'Incomplete result.'
    }
    $details += "Seconds recorded: $([math]::Round($result.duration_seconds, 2))"
    $details += "Video frames: $($clip.frames)    Missed frames: $($result.dropped_frames)"
    $details += "Warnings: $($result.warnings)    Errors: $($result.errors)"
    $fix = 'The file is missing or its MP4 header looks wrong. Check disk space and try another drive.'
    $path = Get-CheckPath $clip.path
    if ([IO.Path]::GetExtension($path) -ne '.mp4') { throw 'Unexpected container.' }
    $media = [IO.File]::OpenRead($path)
    try {
        $bytes = New-Object byte[] 12
        if ($media.Length -lt 1024 -or $media.Read($bytes,0,12) -ne 12 -or
            [Text.Encoding]::ASCII.GetString($bytes,4,4) -ne 'ftyp') { throw 'Invalid header.' }
        $details += "MP4 size: $($media.Length) bytes"
    } finally { $media.Dispose() }
    if ($result.ok -eq $true -and $result.dropped_frames -eq 0 -and
        $result.duration_seconds -ge 9.5 -and $clip.frames -ge 285) {
        $status = 0
        $heading = 'Recording and MP4 header checks passed.'
        $fix = 'Open the MP4 and confirm that the pattern moves smoothly. Then try your own screen and mic.'
    } else {
        $heading = 'An MP4 was created, but the run needs review.'
        $fix = 'Play the MP4. Check the local report for warnings, close heavy apps and try again.'
    }
} catch {
    $heading = 'The Windows recording check did not complete.'
} finally {
    # Only release this script's private Cueframe process. Never target processes by name.
    if ($null -ne $server) {
        try {
            if (!$server.HasExited) { $server.Kill(); [void]$server.WaitForExit(5000) }
        } finally { $server.Dispose() }
    }
}
$summary = @('Cueframe | Direct mode | Silent 720p test pattern', $heading) + $details + @(
    $fix, 'This check does not test real devices, playback, game performance or a live connection.'
)
$summary | Write-Host
try {
    $summary | Set-Content -LiteralPath (Join-Path $folder 'Result.txt') -Encoding UTF8
    Write-Host "Find the result in Videos\Cueframe\$id"
} catch {
    Write-Host 'Could not save Result.txt. Check permission to write in Videos.'
    exit 1
}
exit $status
