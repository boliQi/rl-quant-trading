<#
.SYNOPSIS
    Install or refresh the current user's Zhiheng desktop shortcut.
#>
[CmdletBinding()]
param(
    [string]$Pythonw = "",
    [string]$Destination = [Environment]::GetFolderPath('DesktopDirectory'),
    [switch]$SkipNativeBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Entry = Join-Path $PSScriptRoot 'studio.pyw'
$Dist = Join-Path $Root 'studio-ui\dist\index.html'
if (-not (Test-Path -LiteralPath $Dist -PathType Leaf)) {
    throw 'Build the local interface first with npm ci and npm run build in studio-ui.'
}
if (-not $Pythonw) {
    $Candidates = @(
        (Join-Path $Root '.venv\Scripts\pythonw.exe')
        (Join-Path $env:USERPROFILE 'miniconda3\envs\quant\pythonw.exe')
        (Join-Path $env:USERPROFILE 'anaconda3\envs\quant\pythonw.exe')
    )
    if ($env:CONDA_PREFIX) { $Candidates += (Join-Path $env:CONDA_PREFIX 'pythonw.exe') }
    $Pythonw = $Candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
}
if ((-not $Pythonw) -or (-not (Test-Path -LiteralPath $Pythonw -PathType Leaf))) {
    throw 'Supply -Pythonw with the pythonw.exe path of the installed environment.'
}
$Pythonw = (Resolve-Path -LiteralPath $Pythonw).Path
$Python = Join-Path (Split-Path -Parent $Pythonw) 'python.exe'
& $Python -c 'import sys,bottleneck,bs4,requests,pandas,numpy,lightgbm,lxml,sklearn,openpyxl,xlrd,tzdata; assert sys.version_info >= (3,11)'
if ($LASTEXITCODE -ne 0) {
    throw 'Install the studio Python dependencies in this environment first.'
}
if (-not (Test-Path -LiteralPath $Destination -PathType Container)) { throw 'Desktop directory unavailable.' }
$LinkPath = Join-Path $Destination '知衡投研.lnk'
$Shell = New-Object -ComObject WScript.Shell
$Link = $Shell.CreateShortcut($LinkPath)
if ((Test-Path -LiteralPath $LinkPath) -and $Link.Arguments.Trim('"') -ne $Entry) {
    throw 'An unrelated shortcut with the same name already exists. The existing file was preserved.'
}

# Render the same geometric shapes as studio-ui/public/mark.svg at several Windows DPI sizes.
Add-Type -AssemblyName System.Drawing
function New-StudioIconFrame([int]$Pixels) {
    $Image = [Drawing.Bitmap]::new($Pixels, $Pixels)
    $Graphics = [Drawing.Graphics]::FromImage($Image)
    $Shape = [Drawing.Drawing2D.GraphicsPath]::new()
    $Green = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#60EDCE'))
    $White = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#F1FFFB'))
    $Navy = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#0B2633'))
    $Buffer = [IO.MemoryStream]::new()
    try {
        $Graphics.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $Graphics.ScaleTransform(($Pixels / 48.0), ($Pixels / 48.0))
        $Shape.AddArc(0, 0, 24, 24, 180, 90)
        $Shape.AddArc(24, 0, 24, 24, 270, 90)
        $Shape.AddArc(24, 24, 24, 24, 0, 90)
        $Shape.AddArc(0, 24, 24, 24, 90, 90)
        $Shape.CloseFigure()
        $Graphics.FillPath($Navy, $Shape)
        $Polygons = @(
            @(8,14,26,14,20,21,8,21),
            @(8,31,29,7,39,7,18,31),
            @(40,17,19,41,9,41,30,17),
            @(22,34,28,27,40,27,40,34)
        )
        for ($i = 0; $i -lt 4; $i++) {
            $Coordinates = $Polygons[$i]
            [Drawing.PointF[]]$Points = for ($j = 0; $j -lt 8; $j += 2) {
                [Drawing.PointF]::new($Coordinates[$j],$Coordinates[$j+1])
            }
            $Ink = if ($i -lt 2) { $Green } else { $White }
            $Graphics.FillPolygon($Ink,$Points)
        }
        $Image.Save($Buffer,[Drawing.Imaging.ImageFormat]::Png)
        return ,$Buffer.ToArray()
    } finally {
        $Green.Dispose()
        $White.Dispose()
        $Navy.Dispose()
        $Buffer.Dispose()
        $Shape.Dispose()
        $Graphics.Dispose()
        $Image.Dispose()
    }
}

$HomeDir = Join-Path $Root 'data\studio'
[void][IO.Directory]::CreateDirectory($HomeDir)
$Icon = Join-Path $HomeDir 'zhiheng.ico'
$Sizes = @(16, 24, 32, 48, 64, 128, 256)
$Frames = @{}
$Output = [IO.MemoryStream]::new()
$Writer = [IO.BinaryWriter]::new($Output)
try {
    $Writer.Write([uint16]0)
    $Writer.Write([uint16]1)
    $Writer.Write([uint16]$Sizes.Length)
    $Offset = 6 + 16 * $Sizes.Length
    foreach ($Size in $Sizes) {
        $Frames[$Size] = New-StudioIconFrame $Size
        $Writer.Write([byte]($Size % 256))
        $Writer.Write([byte]($Size % 256))
        $Writer.Write([uint16]0)
        $Writer.Write([uint16]1)
        $Writer.Write([uint16]32)
        $Writer.Write([uint32]$Frames[$Size].Length)
        $Writer.Write([uint32]$Offset)
        $Offset += $Frames[$Size].Length
    }
    foreach ($Size in $Sizes) { $Writer.Write([byte[]]$Frames[$Size]) }
    $Writer.Flush()
    [IO.File]::WriteAllBytes($Icon,$Output.ToArray())
} finally {
    $Writer.Dispose()
    $Output.Dispose()
}

# Build an isolated WebView2 window on x64 PCs with the optional .NET SDK.
if (-not $SkipNativeBuild) {
    $Project = Join-Path $Root 'desktop\Zhiheng\Zhiheng.csproj'
    $NativeOutput = Join-Path $Root 'build\windows'
    $NativeApp = Join-Path $NativeOutput 'Zhiheng.exe'
    $Dotnet = Get-Command dotnet.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    $CanBuild = $Dotnet -and [Environment]::Is64BitOperatingSystem -and
        ((& $Dotnet.Source --list-sdks) -match '^10\.') -and
        ((& $Dotnet.Source --list-runtimes) -match '^Microsoft\.WindowsDesktop\.App 10\.')
    $Running = Get-Process -Name Zhiheng -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $NativeApp }
    if ($Running) {
        Write-Warning 'Close the running Zhiheng window and run this script again to rebuild it.'
    } elseif ($CanBuild) {
        & $Dotnet.Source restore $Project --locked-mode --nologo
        if ($LASTEXITCODE -ne 0) {
            throw 'Unable to restore the WebView2 package. For the browser version use -SkipNativeBuild.'
        }
        & $Dotnet.Source publish $Project -c Release --no-restore --nologo --output $NativeOutput "-p:ApplicationIcon=$Icon"
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $NativeApp -PathType Leaf)) {
            throw 'Unable to build the desktop window. For the browser version use -SkipNativeBuild.'
        }
    } elseif (-not (Test-Path -LiteralPath $NativeApp)) {
        Write-Output 'Using the browser window. The optional native host requires the x64 .NET 10 SDK.'
    }
}

$Link.TargetPath = $Pythonw
$Link.Arguments = '"' + $Entry + '"'
$Link.WorkingDirectory = $Root
$Link.IconLocation = $Icon + ',0'
$Link.Description = '知衡投研 · A 股、港股、美股研究工作台'
$Link.Save()
Write-Output (Get-Item -LiteralPath $LinkPath).FullName
