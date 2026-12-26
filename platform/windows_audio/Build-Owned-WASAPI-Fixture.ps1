param([Parameter(Mandatory=$true)][string]$OutputDirectory)
$ErrorActionPreference='Stop'
if (-not $IsWindows) { throw 'Actual Windows MSVC environment required (PowerShell 7).' }
if (-not $env:VCToolsInstallDir -or -not $env:WindowsSdkDir) { throw 'Official MSVC and Windows SDK developer environment required.' }
$compiler=(Get-Command cl.exe -ErrorAction Stop).Source
$out=New-Item -ItemType Directory -Force -Path $OutputDirectory
$src=Join-Path $PSScriptRoot 'owned_wasapi_fixture.cpp'
$obj=Join-Path $out.FullName 'owned_wasapi_fixture.obj'
$exe=Join-Path $out.FullName 'owned_wasapi_fixture.exe'
if ((Test-Path -LiteralPath $exe) -or (Test-Path -LiteralPath $obj)) { throw 'Choose empty owned output directory' }
& $compiler /nologo /std:c++17 /EHsc /W4 /permissive- /DUNICODE /D_UNICODE "/Fo$obj" "/Fe$exe" $src /link Ole32.lib Mmdevapi.lib Uuid.lib
if($LASTEXITCODE -or !(Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Owned WASAPI fixture compilation failed'}
# Deliberately compile only. Do not execute this fixture automatically.
