param([string]$Action = 'check-env')
$projectPath = $PSScriptRoot
Push-Location -LiteralPath $projectPath
try {
    $buildArgs = @($Action) + $args
    wsl bash scripts/build.sh @buildArgs
    $status = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($status -ne 0) { exit $status }
