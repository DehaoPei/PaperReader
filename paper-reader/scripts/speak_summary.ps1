param(
    [Parameter(Mandatory = $true)][string]$Transcript,
    [Parameter(Mandatory = $true)][string]$Output
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$scriptText = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $Transcript).Path)
if ([string]::IsNullOrWhiteSpace($scriptText)) { throw 'Transcript is empty.' }
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
$null = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($destination))
$temporary = "$destination.$([guid]::NewGuid()).wav"
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $speaker.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en'
    } | Select-Object -First 1
    if (-not $voice) { throw 'No enabled English SAPI voice is installed.' }
    $speaker.SelectVoice($voice.VoiceInfo.Name)
    $speaker.Rate = -2
    $speaker.SetOutputToWaveFile($temporary)
    $speaker.Speak($scriptText)
    $speaker.SetOutputToNull()
    if ((Get-Item -LiteralPath $temporary).Length -le 44) { throw 'Speech output is empty.' }
    Move-Item -LiteralPath $temporary -Destination $destination -Force
} finally {
    $speaker.Dispose()
    if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
}
