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

## Verification results — 2026-12-09

Owner ran 176 automated tests successfully (3.301 seconds), the original virtual demo, a clean diff check and private configuration ignore/tracked-file checks. Exact local commit SHA was not printed. The live diagnostic identified the expected TV and external audio output. An initial read timed out; subsequent reads succeeded without restarting. Unsupported shell-like commands were rejected by the manual console.

Owner confirmed physical mute/unmute, relative volume changes, repeated standby/wake, five-minute standby recovery (duration owner-confirmed, not timestamped), and live read-back of physical remote changes. Main and extender Wi-Fi diagnostics succeeded without configuration changes. Both ten-packet samples had zero loss; main average/max 7/23 ms, extender 255/1053 ms. Extended latency and comprehensive cross-room mutation testing deferred.

Offline experiment: online baseline 15:52:11, offline checkpoint 15:53:50, restoration checkpoint 15:58:18 local time. Owner confirmed physical WAN disconnection throughout the offline commands with no alternate internet path. External ping returned unreachable/timeouts; two HTTPS requests failed certificate validation (cause unknown). Local ping 4/4, average 5 ms; TCP port 80 and Python diagnostic succeeded. Six mutations (volume up/down, mute/unmute, power off/on) acknowledged and owner confirmed physical outcomes. Mute and standby/active read-back recorded; post-restoration diagnostic reported active and unmuted. Owner confirmed original state restored. Internet HTTPS succeeded after restoration. Final pre-restoration external check was not recorded; checkpoint interval is not exact WAN downtime. No network identifiers or secrets retained here.

Scope: supervised manual control only; no autonomous hardware control, absolute external volume feedback, independent soundbar state, or full deployment acceptance. Hardware safety and permission integration remain pending. No Python code changed in this documentation update.


### Phase 1.16I.2 — Shared physical safety boundary

I.1 owner verification: 254 tests in 2.462s, exit 0, clean diff/tree after correcting integration HTTP header fixtures. I.2 standalone manual console now maps its existing commands through CommandDispatcher and SonyTVDevice, shares the default durable marker with integrated CLI, and adds `recover` (type RECOVER after physical inspection). Power on, unmute and volume up require CONFIRM. Both terminal streams must be interactive. Supported builder and standalone session reject mutation mode without a store; adapter without store is read-only. Status uses SQLite read-only URI and missing marker is blocked without creating files. Existing mutation tests now use isolated initialized temporary stores; seven new process/interface tests expected 261 total, not executed here. Child os._exit tests committed marker survival and lock release, not power loss or a crash during real transmission. Low-level controller remains trusted protocol API, not an authorization boundary; direct adapter calls with a store do not enforce operator confirmation, which belongs to dispatcher. Arbitrary Python, remote control, alternate paths and local tampering remain outside protection. Older manual instructions above are superseded by these recovery/confirmation requirements. No physical mutations until local verification and final review.


## Phase 1.16J–L — Owner hardware acceptance (2026-12-10)

Owner ran seven process safety tests (0.333 s) and all 261 regression tests (4.887 s), both exit 0. Expected argparse rejection appeared in tests. Exact local SHA and final repeated regression output not supplied. Earlier I.2 manual shared-marker demonstration, original virtual demo, ignored private paths and clean diff/tree passed. Final source review covered dispatcher, adapter, recovery store and both consoles. No production code changed in this acceptance update.

Integrated CLI registered virtual TV/light and physical Sony TV; initial observations unknown, absolute external volume unsupported. Read-only mutations denied; blocked marker prevented physical commands. Recovery initially failed, later succeeded with explicit RECOVER; incorrect confirmation casing rejected. All six supported mutations succeeded: relative volume acknowledged, power and mute matched TV readback. Owner confirmed physical effects, remote reconciliation, laptop Wi-Fi interruption and restoration, virtual independence and normal final hardware state. Standby full status refresh failed safely; active refresh recovered. No actual interrupted mutation transmission tested; subprocess/fault injection covers modeled uncertainty, not physical power loss.

Offline baseline 16:06:56, isolation checkpoint 16:08:42, restored checkpoint 16:15:50 local time. Both external HTTPS endpoints succeeded before/after and failed certificate trust validation during isolation (curl 60, cause unknown; not proof alone). Owner confirmed continuous physical WAN disconnection, no alternative connection, all six physical effects and fresh process startup before reconnection. Local ping 4/4, mean 5 ms, TCP 80 and diagnostic successful. Virtual volume 45 and brightness 75 verified; fresh CLI starts with default virtual state by design. Final pre-reconnection external probe not supplied; 7m08s checkpoint interval is not exact outage duration. Raw logs, cookies, credentials and private network identifiers excluded.

Accepted scope: supervised manual local control only. Standby partial-state reconciliation and recovery rejection diagnostics remain improvement items; ten-second recovery freshness is cached age, not proof of unchanged physical state. Absolute soundbar volume and independent soundbar telemetry unavailable. Physical automation remains disabled; persistent manager virtual-only. HTTP plaintext on trusted LAN, no port forwarding; low-level trusted callers and physical remote outside dispatcher boundary. No mandatory cloud or LLM runtime for tested control. Full deployment acceptance remains separate. Owner confirmed physical acceptance and requested Phase 1 completion; repository merge awaits explicit review approval and final local revision checks. Phase 3 draft PR remains frozen until merge.
