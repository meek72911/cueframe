param([Parameter(Mandatory=$true)][string]$OutputDirectory)
$ErrorActionPreference='Stop'
# Compile only. No capture is started by this script. Use genuine x64 VS
# Developer PowerShell and the installed official Windows SDK/C++ WinRT headers.
if (!$env:WindowsSdkDir -or !$env:WindowsSDKVersion) { throw 'Official Windows SDK developer environment required' }
$compiler=Get-Command cl.exe -ErrorAction Stop
$version=$env:WindowsSDKVersion.TrimEnd('\','/')
$cppwinrt=Join-Path $env:WindowsSdkDir "Include\$version\cppwinrt"
if (!(Test-Path -LiteralPath (Join-Path $cppwinrt 'winrt\Windows.Graphics.Capture.h'))) { throw 'Official C++/WinRT SDK projection unavailable' }
$dir=New-Item -Path $OutputDirectory -ItemType Directory -ErrorAction Stop
$src=Join-Path $PSScriptRoot 'owned_wgc_fixture.cpp'
$exe=Join-Path $dir.FullName 'cueframe-owned-wgc-fixture.exe'
$obj=Join-Path $dir.FullName 'owned_wgc_fixture.obj'
& $compiler.Source /nologo /std:c++20 /EHsc /O2 /W4 /DUNICODE /D_UNICODE "/I$cppwinrt" $src "/Fo$obj" "/Fe$exe" /link d3d11.lib dxgi.lib runtimeobject.lib windowsapp.lib user32.lib gdi32.lib
if ($LASTEXITCODE -or !(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Native WGC fixture compile/link failed' }
@{scope='owned synthetic WGC source build only; runtime not executed';sha256=(Get-FileHash -Algorithm SHA256 -LiteralPath $exe).Hash.ToLowerInvariant()} | ConvertTo-Json
