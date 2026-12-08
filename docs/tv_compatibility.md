# Physical TV compatibility

Initial discovery was blocked by the command runner after intermittent ping and neighbor discovery. Owner-executed tests on 2026-12-08 verified local control; see [hardware test report](hardware_test_report.md). Python integration remains pending.

## Equipment and configuration

Sony BRAVIA KDL-50W800D, Android 8.0.0, firmware 6.827, January 2020 security patch. Zebronics ZEB 9510WS Pro Dolby soundbar follows TV power and audio controls. Remote start/control enabled, Simple IP Control and ADB debugging off, authentication Normal and Pre-Shared Key. WOL advertised/enabled but untested.

## Protocol contract

HTTP POST to http://<TV_HOST>/sony/system or /sony/audio, Content-Type application/json, X-Auth-PSK from private configuration. Example:

```json
{"method":"getPowerStatus","params":[],"id":1,"version":"1.0"}
```

Response {"result":[{"status":"active"}],"id":1}; standby is "standby". setPowerStatus params [{"status":true}] or false, success result []. getVolumeInformation params [] returns nested target records. setAudioMute params [{"status":true}] or false, success [0]. These use 1.0. getSoundSettings 1.1 params [{"target":"outputTerminal"}] reports audioSystem. getMethodTypes 1.0 takes version string in params; getVersions takes []. Audio versions 1.0/1.1/1.2, system 1.0/1.1. Audio 1.2 setAudioVolume adds ui string (untested). getSpeakerSettings returned TV position and subwoofer settings, not established external master volume.

IRCC POST /sony/IRCC, Content-Type text/xml; charset=UTF-8, SOAPACTION quoted "urn:schemas-sony-com:service:IRCC:1#X_SendIRCC", same PSK. Discover codes via getRemoteControllerInfo 1.0, result[1] name/value records. Allowlist VolumeDown/VolumeUp. SOAP envelope namespace http://schemas.xmlsoap.org/soap/envelope/, Body contains X_SendIRCC in urn:schemas-sony-com:service:IRCC:1 with IRCCCode child. HTTP 200 and X_SendIRCCResponse acknowledge receipt, not physical volume.

## Capabilities

Power on/off/status and mute/unmute verified online and WAN disconnected with read-back (mute feedback correlated with physical audio). Relative volume verified physically online/offline, no reliable numerical feedback. Absolute external volume target audioSystem rejected with RPC 40800; do not expose absolute control. External volume unknown, never substitute speaker/headphone values. Soundbar control indirect, likely HDMI-CEC. Five-minute standby verified online only; longer standby, WOL and cold provisioning pending.

## Security and recovery

HTTP PSK is unencrypted on the wire: trusted LAN only, no port forwarding. Store host and credentials privately under ignored config/local/ or equivalent; rotate previously exposed key before permanent configuration. Never log headers or unique identifiers. Bound timeouts, validate RPC ID/result/error and SOAP acknowledgement, distinguish rejection from uncertain execution. No blind mutation retries. Physical remote fallback. Block automatic power-on, unmute and volume increase where applicable safety limits cannot be verified. Never replay saved physical state on startup. Existing virtual core unchanged.
