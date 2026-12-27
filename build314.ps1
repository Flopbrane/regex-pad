param(
    [switch] $SkipWordPressRuntime,
    [ValidatePattern('^py314(?:[-_][A-Za-z0-9][A-Za-z0-9_-]*)?$')]
    [string] $DistSubdirectory = "py314",
    [string] $PythonExecutable = "D:\Dev\venvs\venv_txt_edit314\Scripts\python.exe",
    [string] $WordPressRuntimeDirectory
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {
    throw "Python 3.14 interpreter was not found: $PythonExecutable"
}
$ProbeCode = 'import json, sys; print(json.dumps({"major": sys.version_info.major, "minor": sys.version_info.minor, "version": sys.version, "executable": sys.executable}))'
$ProbeOutput = (& $PythonExecutable -c $ProbeCode | Out-String)
if ($LASTEXITCODE -ne 0) {
    throw "Could not inspect the Python 3.14 interpreter: $PythonExecutable"
}
$PythonInfo = $ProbeOutput | ConvertFrom-Json
if ($PythonInfo.major -ne 3 -or $PythonInfo.minor -ne 14) {
    throw "build314.ps1 requires Python 3.14. Selected: $($PythonInfo.version)"
}
Write-Host "Python 3.14 interpreter: $($PythonInfo.executable)"
Write-Host "Python version: $($PythonInfo.version)"

# Delegate all auditing, portable-data preservation and resource verification.
# Output stays separate from the existing dist\regex-pad distribution.
$BuildArguments = @{
    PythonExecutable = $PythonExecutable
    DistSubdirectory = $DistSubdirectory
    SpecFileName = "regex-pad314.spec"
    RequirementsFileName = "requirements_314.txt"
    SkipWordPressRuntime = $SkipWordPressRuntime.IsPresent
}
if ($WordPressRuntimeDirectory) {
    $BuildArguments.WordPressRuntimeDirectory = $WordPressRuntimeDirectory
}
& (Join-Path $ProjectRoot "build.ps1") @BuildArguments
