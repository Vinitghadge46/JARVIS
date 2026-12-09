# Supervised Sony TV verification

This runbook covers the Python communication path for the Sony BRAVIA KDL-50W800D and its connected soundbar. The earlier discovery report records owner-observed hardware results. Use this session after approving the Python hardware run.

## Before the session

- From the repository root, use the project Python 3.12 interpreter. Run the automated tests and original virtual demo first. They require no TV credentials.
- Keep the TV, computer, and existing soundbar setup on the trusted local network. The TV's HTTP interface sends its PSK without transport encryption. Confirm the TV's existing Remote Start and pre-shared-key settings locally.
- Copy the example to a new ignored file only if the private file is absent. The commands below verify the ignore rule and tracked-file status, then copy the example without overwriting an existing private file.

```powershell
git check-ignore -v -- config/local/tv.json
git ls-files -- config/local/tv.json
if (-not (Test-Path -LiteralPath 'config/local/tv.json')) {
    New-Item -ItemType Directory -Force -Path 'config/local' | Out-Null
    Copy-Item -LiteralPath 'config/tv.example.json' -Destination 'config/local/tv.json'
}
```

The first command should match the ignore rule. The second should print nothing. Edit the ignored file privately with the TV's private IPv4 address and PSK. Keep the values out of terminal commands, transcripts and screenshots. Record the starting power and mute state and, if visible, the physical soundbar volume. Use a familiar audio source at a comfortable level for the audio portion.

## Read-only diagnostic

```powershell
.\.venv\Scripts\python.exe -m src.sony_tv_diagnostic
```

The utility calls `getSystemInformation`, `getPowerStatus`, `getSoundSettings`, `getVolumeInformation`, and `getRemoteControllerInfo`. On the previously tested setup, expect the recognized model, an `active` or `standby` power report, external audio output, the TV mute indicator, and the advertised `VolumeDown` and `VolumeUp` commands. Fields can depend on the current TV state. The CLI prints no raw replies or credentials. Exit codes are 0 for completed checks, 1 for a device or communication failure, 2 for configuration or invocation errors, and 130 for an interrupted check.

## Manual control session

After the owner authorizes the planned mutations, start an interactive terminal session.

```powershell
.\.venv\Scripts\python.exe -m src.sony_tv_manual --allow-mutations
```

The manual utility also works with read commands when launched without the flag. Each row below requires an explicit command from the owner. Run the rows only when their starting conditions are satisfied.

| Command | Expected API response or report | Owner observation |
|---|---|---|
| `info`, `status`, `audio`, `capabilities` | Same reported fields as the diagnostic | Compare power and mute indicators with the current physical state. |
| `mute`, then `audio` | `setAudioMute` acknowledges with `[0]`. The separate read should report a muted TV indicator. | Confirm audio becomes silent if the device was playing. |
| `unmute`, then `audio` | The request acknowledges with `[0]`. The read should report an unmuted TV indicator. | Confirm audible playback returns at the expected level. |
| `volume down` | Discovery advertises the command and a SOAP acknowledgement follows. | Confirm one audible or visible decrease. |
| `volume up` | Discovery advertises the command and a SOAP acknowledgement follows. | Confirm the opposite step and use the physical display or audio to check restoration. |
| `power off`, then `status` | `setPowerStatus` acknowledges with `[]`. A later read should report standby. | Confirm TV goes into standby and observe what the soundbar does. |
| `power on`, then `status` | `setPowerStatus` acknowledges with `[]`. A later read should report active. | Confirm TV wakes and observe the soundbar and playback. |
| `quit` | The console exits without a TV request. | Verify the starting state has been restored where safely possible. |

If the TV begins in standby, run the authorized wake test before the active-state audio checks and return it to standby at the end. If audio begins muted, restore mute before ending. After an ambiguous mutation failure, check the physical device and optionally use a read command before deciding on any further mutation. Use the physical remote if safe restoration through Python is uncertain.

## Record the results

Copy only the sanitized status lines for this session. For each tested mutation, record the request acknowledgement, any separate read-back, and the visual or audible outcome you observed. Mark missing observations as pending. External numeric volume and independently reported soundbar state are unavailable through the tested interface. Prior discovery already covers offline operation of the tested hardware commands. Repeat WAN isolation only when verifying an offline regression.
