# SPDX-License-Identifier: GPL-3.0-or-later
[CmdletBinding(DefaultParameterSetName='Fixture')]
param(
    [Parameter(Mandatory, ParameterSetName='Package')][string]$Iso,
    [Parameter(Mandatory, ParameterSetName='Package')][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedSha256,
    [Parameter(ParameterSetName='Package')][ValidatePattern('^[A-Za-z0-9 .-]{2,36}$')][string]$Label='1.0 Test 10',
    [Parameter(Mandatory, ParameterSetName='Fixture')][switch]$Test,
    [string]$Rufus = '.work\rufus-4.16.exe',
    [string]$Source = '.work\rufus-4.16-source.zip'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location -LiteralPath $root
try {
    $project = Join-Path $root 'windows\compatibility'
    $sdk = (& dotnet --list-sdks | Select-Object -Last 1)
    if ($sdk -notmatch '^(\S+) \[(.+)\]$') { throw 'A local .NET SDK with Roslyn is required to build the helper.' }
    $compiler = Join-Path $Matches[2] "$($Matches[1])\Roslyn\bincore\csc.dll"
    $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
    $target = Join-Path $root '.work\compatibility'
    [void][IO.Directory]::CreateDirectory($target)
    $tool = (Resolve-Path -LiteralPath $Rufus).Path
    if ((Get-FileHash -LiteralPath $tool -Algorithm SHA256).Hash -ne '8351a56c134aa6dd26a930d702cc3fd57f11ef90b17e55a8de960d5a73d46cfc') {
        throw 'Rufus 4.16 x64 checksum mismatch'
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $tool
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne 'FC4686753937A93FDCD48C2BB4375E239AF92DCB') {
        throw 'Rufus publisher verification failed'
    }
    $entry = 'DebianMove.ComponentTests'
    $output = Join-Path $target 'ComponentTests.exe'
    $kind = 'exe'
    $bytes = 0
    $digest = '0' * 64
    $labelValue = 'Component preview'
    $files = @(Get-ChildItem -LiteralPath $project -Filter '*.cs' -File | Sort-Object Name | ForEach-Object FullName)
    if ($Test) {
        $files += Join-Path $root 'tests\windows\ComponentTests.cs'
    } else {
        $entry = 'DebianMove.Program'
        $kind = 'winexe'
        $labelValue = $Label
        $image = Get-Item -LiteralPath $Iso
        if ($image.Extension -ne '.iso' -or $image.Length -lt 1GB -or ($image.Attributes -band [IO.FileAttributes]::Offline)) {
            throw 'Provide the local ISO from the matching hardware build.'
        }
        $bytes = $image.Length
        $digest = (Get-FileHash -LiteralPath $image.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($digest -ne $ExpectedSha256) { throw 'ISO checksum mismatch' }
        if ((Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash -ne 'eace3077001795231944cecb84cbee048bf366d366a2994b62b0617e6c1227de') {
            throw 'Use the reviewed Rufus v4.16 source archive. Do not distribute a binary without matching source.'
        }
        $bundle = Join-Path $image.Directory.FullName 'Windows Compatibility'
        [void][IO.Directory]::CreateDirectory($bundle)
        $output = Join-Path $target 'Companion.exe'
        $product = Join-Path $bundle 'Debian Move Companion.exe'
        Copy-Item -LiteralPath $Source -Destination (Join-Path $bundle 'rufus-4.16-source.zip')
        Copy-Item -LiteralPath (Join-Path $project 'NOTICE.txt') -Destination $bundle
        Copy-Item -LiteralPath (Join-Path $root 'LICENSE') -Destination (Join-Path $bundle 'Debian-Move-LICENSE.txt')
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Source).Path)
        try {
            [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry('rufus-4.16/LICENSE.txt'),
                (Join-Path $bundle 'Rufus-LICENSE.txt'), $true)
        } finally { $archive.Dispose() }
    }
    $constants = Join-Path $target 'Build.cs'
    [IO.File]::WriteAllText($constants, "namespace DebianMove { static class Build { internal const string IsoHash = ""$digest""; internal const long IsoBytes = $($bytes)L; internal const string Label = ""$labelValue""; } }")
    $references = @('mscorlib','System','System.Core','System.Xml','System.Management','System.Web.Extensions',
        'System.Security','System.Xaml','Microsoft.CSharp','WPF\PresentationFramework','WPF\PresentationCore','WPF\WindowsBase') |
        ForEach-Object { "/r:$framework\$_.dll" }
    $options = @('/noconfig','/nostdlib+','/nologo','/warnaserror+','/deterministic+','/optimize+','/checked+',
        '/langversion:7.3','/platform:x64','/codepage:65001',"/target:$kind","/out:$output","/main:$entry",
        "/win32icon:$project\Move.ico","/win32manifest:$project\app.manifest","/resource:$project\Window.xaml,Window.xaml","/resource:$tool,Rufus.exe")
    & dotnet $compiler @options @references @files $constants
    if ($LASTEXITCODE) { throw 'Companion build failed.' }
    if ($Test) {
        & $output $target
        if ($LASTEXITCODE) { throw 'Windows component checks failed.' }
    } else {
        $suffix = [Text.Encoding]::ASCII.GetBytes('DebianMove.ISO.1')
        $tempPath = "$product.$([guid]::NewGuid().ToString('N')).tmp"
        $all = [IO.File]::Open($tempPath,'CreateNew','ReadWrite','None')
        try {
            $app = [IO.File]::OpenRead($output)
            try { $app.CopyTo($all) } finally { $app.Dispose() }
            $all.Write($suffix,0,$suffix.Length)
            $offset = $all.Position
            $inputFile = [IO.File]::OpenRead($image.FullName)
            try { $inputFile.CopyTo($all,1048576) } finally { $inputFile.Dispose() }
            $all.Flush($true)
            $all.Position = $offset
            $sha = [Security.Cryptography.SHA256]::Create()
            try { $embedded = [BitConverter]::ToString($sha.ComputeHash($all)).Replace('-','') } finally { $sha.Dispose() }
            if ($embedded -ne $digest -or ($all.Length - $offset) -ne $bytes) { throw 'Embedded image verification failed.' }
            if ($all.Length -ge 2GB) { throw 'Companion exceeds the single-file distribution limit.' }
        } finally { $all.Dispose() }
        if ([IO.File]::Exists($product)) { [IO.File]::Replace($tempPath,$product,$null) }
        else { [IO.File]::Move($tempPath,$product) }
        Get-FileHash -LiteralPath $product -Algorithm SHA256 | Format-List
    }
} finally { Pop-Location }
