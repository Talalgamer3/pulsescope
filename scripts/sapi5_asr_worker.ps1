<#
.SYNOPSIS
    100% Offline Windows SAPI5 Dictation ASR child worker (Microsoft-signed, Smart App Control safe).
    Supports auto-culture selection (en-US, fr-FR, etc.) and confidence filtering against noise hallucinations.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$WavPath,
    [string]$Culture = "auto",
    [double]$MinConfidence = 0.42
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$installed = @([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers())
$chosen = $null
if ($Culture -and $Culture -ne "auto") {
    $chosen = $installed | Where-Object { $_.Culture.Name -ieq $Culture } | Select-Object -First 1
    if (-not $chosen -and $Culture.Length -ge 2) {
        $iso2 = $Culture.Substring(0, 2).ToLowerInvariant()
        $chosen = $installed | Where-Object { $_.Culture.TwoLetterISOLanguageName -ieq $iso2 } | Select-Object -First 1
    }
}
if (-not $chosen) {
    $chosen = $installed | Where-Object { $_.Culture.Name -ieq "en-US" } | Select-Object -First 1
}
if (-not $chosen) {
    $chosen = $installed | Where-Object { $_.Culture.TwoLetterISOLanguageName -ieq "en" } | Select-Object -First 1
}
if (-not $chosen) {
    $chosen = $installed | Select-Object -First 1
}
if (-not $chosen) {
    Write-Output '{"engine":"windows_sapi5_offline","culture":"none","error":"no_recognizer_installed","segments":[],"words":[]}'
    exit 0
}

$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine($chosen)
$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$rec.SetInputToWaveFile($WavPath)

$segments = New-Object System.Collections.ArrayList
$words = New-Object System.Collections.ArrayList
$streamCursor = 0.0

try {
    while ($true) {
        $res = $null
        try {
            $res = $rec.Recognize()
        } catch [System.InvalidOperationException] {
            break
        }
        if ($null -eq $res) {
            break
        }

        $relPos = 0.0
        $segDur = 0.3
        if ($null -ne $res.Audio) {
            $relPos = [Math]::Max(0.0, [double]$res.Audio.AudioPosition.TotalSeconds)
            $segDur = [Math]::Max(0.05, [double]$res.Audio.Duration.TotalSeconds)
        }
        $segStart = $streamCursor + $relPos
        $segEnd = $segStart + $segDur
        $streamCursor = $segEnd

        if ([string]::IsNullOrWhiteSpace($res.Text)) { continue }
        $rawWords = @($res.Words | ForEach-Object { $_.Text } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        if ($rawWords.Count -eq 0) {
            $rawWords = @($res.Text.Trim() -split '\s+')
        }

        $conf = [double]$res.Confidence
        # Strict >= MinConfidence (0.42) on short 1-3 word bursts to kill noise hallucinations like "ten";
        # permit >= 0.34 only on long connected multi-word spoken phrases (>= 4 words).
        $effectiveFloor = if ($rawWords.Count -ge 4) { [Math]::Min($MinConfidence, 0.34) } else { $MinConfidence }
        if ($conf -lt $effectiveFloor) { continue }

        $null = $segments.Add([ordered]@{
            text = $res.Text.Trim()
            start_sec = [Math]::Round($segStart, 3)
            end_sec = [Math]::Round($segEnd, 3)
            confidence = [Math]::Round($conf, 3)
        })

        $totalWeight = 0.0
        foreach ($rw in $rawWords) { $totalWeight += [Math]::Max(2, $rw.Length) }
        $cursor = $segStart
        foreach ($rw in $rawWords) {
            $wDur = $segDur * ([Math]::Max(2, $rw.Length) / [Math]::Max(1.0, $totalWeight))
            $wEnd = [Math]::Min($segEnd, $cursor + $wDur)
            $null = $words.Add([ordered]@{
                word = $rw
                start_sec = [Math]::Round($cursor, 3)
                end_sec = [Math]::Round($wEnd, 3)
                confidence = [Math]::Round($conf, 3)
            })
            $cursor = $wEnd
        }
    }
} finally {
    $rec.Dispose()
}

$payload = [ordered]@{
    engine = "windows_sapi5_offline:$($chosen.Culture.Name)"
    culture = $chosen.Culture.Name
    segments = @($segments)
    words = @($words)
}
$payload | ConvertTo-Json -Depth 5 -Compress
