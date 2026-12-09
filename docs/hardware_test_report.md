# Hardware discovery test report — 2026-12-08

Evidence: owner-executed PowerShell commands and physical observations, not automated Python tests. Household identifiers and credentials are deliberately omitted.

| Phase | Experiment | Result |
|---|---|---|
| 1 initial | Ping and neighbor discovery | Intermittent 2/4 replies; runner blocked TCP/HTTP |
| 1 resumed | LAN ping and TCP | 10/10 replies, 6–17 ms, mean 10 ms; ports 80, 8008, 8009 open; 443 and 20060 not reachable. Cast not verified |
| Authentication | getSystemInformation | HTTP 403 without authentication; HTTP 200 with PSK, model confirmed |
| Audio discovery | getVolumeInformation / getSoundSettings | Speaker 12, headphone 20, mute false; outputTerminal audioSystem |
| 1.6 | IRCC down then up | HTTP 200 SOAP acknowledgements; TV display 20→17→20, soundbar 8→7→8 (scale 40); API volume unchanged |
| 1.7 | Method/version introspection | Audio 1.0/1.1/1.2, system 1.0/1.1; WOL advertised and enabled, not tested |
| 1.8 | setAudioVolume target audioSystem, volume 17 | HTTP 200 but RPC error 40800; no physical change; other targets/versions not tested |
| 1.9 | Mute/unmute | Physical silence/restoration; API mute flags true/false; reported volumes 0/0 then 12/20; initial mute response not captured until later regression |
| 1.10 | Immediate standby | Active→standby→active; 4/4 ping, 5–7 ms, mean 6 ms; port 80 reachable; soundbar follows |
| 1.10.1 | Five-minute standby | 300 seconds without deliberate test traffic; 4/4 ping, 4–5 ms, mean 4 ms; RPC wake and audio restoration |
| 1.11 | First offline attempt | All hardware operations passed; external TCP true at both checkpoints, isolation initially inconclusive |
| 1.11.1 | Network diagnosis | Single IPv4 default route via Wi-Fi; virtual adapter no gateway; diagnostics after restoration |
| 1.11.2 | Controlled WAN isolation | Physical WAN unplugged, phone internet unavailable with mobile data disabled; router destination-net-unreachable, TCP true, HTTPS certificate rejection (curl 60), local authenticated API active; HTTPS restored after reconnect |
| 1.11.3 | Final offline mutations | All 15 checklist items supported by owner observations and transcript; tested operations passed under WAN isolation |

## Final offline evidence

Online baseline 15:38:55: Cloudflare HTTPS exit 0, TV active. WAN-disconnected checkpoint 15:42:15: router reports destination network unreachable; both Cloudflare and Google HTTPS exit 60 (untrusted certificate); TCP still true. Local ping 2/2, API active. Owner confirms WAN physically disconnected throughout and phone internet unavailable with mobile data disabled.

IRCC VolumeDown and VolumeUp each HTTP 200 with SOAP acknowledgement; owner confirms decrease and restoration. RPC IDs 56/58 mute/unmute return [0]; IDs 57/59 show mute true/false and volumes 0/0 then 12/20. IDs 60/62/64 report active/standby/active; IDs 61/63 return empty result arrays for power off/on. Port 80 reachable in standby. Owner confirms both devices power cycle and original audio returns. ID 65 restores baseline API audio values.

Final isolation checkpoint 15:45:07: both HTTPS tests again exit 60, router reports unreachable, local API active. Observation window 172 seconds, not exact total WAN downtime. At 15:47:52 Cloudflare HTTPS exit 0 and TV active after WAN reconnection. Local ping loss 0% at all four checkpoints. Google online baseline/restoration not tested. Exact offline standby wait not captured.

## Interpretation and boundaries

Practical evidence supports offline operation of tested commands with existing authentication. TCP success during isolation remains unexplained; local interception is a hypothesis, not established. ICMP unreachable messages can count as received packets in Windows ping statistics. TLS failure alone does not prove isolation; never disable certificate validation or install an unknown root. No packet capture or independent router WAN telemetry. No claim of complete deployed application independence, cold-start provisioning, offline five-minute/overnight standby, WOL or production reliability. Soundbar control is indirect, likely HDMI-CEC, not independently authenticated or measured. Numerical external volume is unknown; API speaker/headphone values are not authoritative. No raw transcripts containing identifiers are published.


### Supervised Python hardware verification — 2026-12-09

Owner verification passed: 176 automated tests, virtual demo, supervised physical TV/audio control, five-minute standby recovery, manual remote coexistence, cross-room diagnostics and offline physical control. See [the detailed verification record](sony_tv_manual_test.md). Extended terrace reliability testing is deferred. Physical adapter integration, hardware safety/permissions and full standalone deployment acceptance remain pending. No runtime code changed during documentation finalization.
