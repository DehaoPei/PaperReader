param(
    [Parameter(Mandatory = $true)][string]$Transcript,
    [Parameter(Mandatory = $true)][string]$Output,
    [ValidateSet('David','Mark','Zira')][string]$Voice = 'David'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1

$scriptText = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $Transcript).Path)
if ([string]::IsNullOrWhiteSpace($scriptText)) { throw 'Transcript is empty.' }
$selected = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object {
    $_.Language -eq 'en-US' -and $_.DisplayName -match "\b$Voice\b"
} | Select-Object -First 1
if (-not $selected) { throw "No installed en-US voice matches $Voice." }

$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
$null = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($destination))
$temporary = "$destination.$([guid]::NewGuid()).wav"
$speaker = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
try {
    $speaker.Voice = $selected
    $operation = $speaker.SynthesizeTextToStreamAsync($scriptText)
    $task = $asTask.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,@($operation))
    $task.GetAwaiter().GetResult() | Out-Null
    $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($task.Result)
    try {
        $file = [IO.File]::Create($temporary)
        try { $stream.CopyTo($file) } finally { $file.Dispose() }
    } finally { $stream.Dispose() }
    if ((Get-Item -LiteralPath $temporary).Length -le 44) { throw 'Speech output is empty.' }
    Move-Item -LiteralPath $temporary -Destination $destination -Force
} finally {
    $speaker.Dispose()
    if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
}
