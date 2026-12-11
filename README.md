# JARVIS

JARVIS is a project to build a fully independent, local-first intelligent home automation system and teach its owner the complete engineering process from the bottom up. Phases 2A–2C passed local testing; Phase 3A adds local events pending verification.

## What JARVIS must deliver

- **Local operation.** ChatGPT and Codex are tools for development only. The deployed application requires no ChatGPT subscription, OpenAI API key, paid AI API, mandatory cloud service, or recurring software fee. Essential AI inference runs locally, and household data, configuration, and memory stay local. Prefer free, open-source, locally executable software with suitable licenses.
- **Reliable device control.** AI intelligence and device control have separate responsibilities. Lightweight deterministic rules handle routine tasks. Local AI handles complex reasoning and conversation. Basic automation and device control continue when the local LLM stops or fails, and manual control is available if automation is down. Permission checks apply to AI requests, and modules must be replaceable within the laptop's RAM and processing limits.
- **Independent installation and operation.** JARVIS must offer standalone startup without VS Code or Codex and support automatic startup after Windows boots. The deployment documentation must cover dependencies and their licenses, installation, recovery, reinstallation on another computer, and backup and restoration.

Project completion requires passing all six [acceptance tests](docs/architecture.md#acceptance-tests), including offline operation over the local network and a rebuild by the project owner using the documentation alone.

## Windows development environment

These steps are for development. The deployed application will have its own startup mechanism.

Open your local JARVIS repository folder in VS Code. The Python workspace setting points to `.venv/Scripts/python.exe`. A virtual environment gives the project its own packages so its dependencies can be managed independently of the base Python installation.

From PowerShell in the project folder, run the following checks. The first command reports the Python version. The second reports the version and installation path of pip, the Python package installer. The third checks the installed packages for dependency conflicts. Each command starts the virtual environment's interpreter directly, so no activation script is needed.

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip --version
.\.venv\Scripts\python.exe -m pip check
```

For a fresh workspace, if `.venv` is absent, use a verified Python 3.12 executable with `-m venv` to create it. Replace the example path with the full path to that executable. The second command installs or upgrades the packaging tools inside that environment and normally needs access to a package index.

```powershell
& 'C:\path\to\Python312\python.exe' -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
```

The configured environment uses Python 3.12.10. Git is installed, and `.gitignore` defines which local files should be excluded when the workspace is put under version control. If a future feature requires Node.js, review the installed version and the feature's dependencies first. The setup findings are in the [development log](docs/development_log.md).

## Project documentation

- [Development guidelines](AGENTS.md) explain the teaching, implementation, testing, and review process.
- [Architecture notes](docs/architecture.md) describe the current workspace and identify decisions that need approval.
- [Development log](docs/development_log.md) records changes, checks, issues, and next steps.

## Phase 2A: virtual devices

From the repository root, run `python -m src.main` and `python -m unittest discover -s tests -v` using the project interpreter. No third-party packages are needed. The demo registers a virtual TV and light, changes their state, simulates a TV outage and continues controlling the light. State is in memory only. Use feature branches and review tests before merging; GitHub is not needed at runtime.

## Phase 2B: interactive command engine

Run `python -m src.cli` using the project interpreter from the repository root. The original `python -m src.main` demo remains unchanged. Type `help`, `list`, `status tv`, `turn on tv`, `set tv volume 45`, `mute tv`, `unmute tv`, `turn on light`, `set light brightness 70`, or `exit`. Commands are case-insensitive and whitespace-tolerant. Values are integers from 0 to 100. Unknown commands and offline devices produce errors without ending the session. State is in memory only. Run `python -m unittest discover -s tests -v` before approving a merge.

## Phase 2C: persistent virtual devices

Run `python -m src.persistent_cli` from the repository root. The default local database is `data/jarvis.sqlite3`; use `--db data/test.sqlite3` for an isolated manual test. Commands match Phase 2B. Exit and restart using the same database to restore simulated power, volume, mute and brightness. The original CLI and demo remain in-memory. History stores UTC timestamps, action categories and success flags, not raw input. Use only one persistent session per database. Database files must remain local. Run the full unittest suite before merging.

## Phase 3A: local events

Run `python -m src.persistent_cli --db data/phase3a-test.sqlite3 --trace-events` to display events. A changed setting emits `device.changed` after SQLite commits, followed by `command.completed`. Read-only and idempotent commands emit only completion; rejected input emits sanitized completion with `ok=False`. A failed storage transaction emits `storage.failed` instead. The original entry points remain available. Run the full unittest suite (46 expected) before merge.

## Phase 3B: opt-in automation

Run `python -m src.persistent_cli --db data/phase3b-test.sqlite3 --trace-events --movie-mode`. Turn on the light, then turn on the TV: movie mode sets brightness to 20. Without `--movie-mode`, no rules run. Rules are in-memory only. Run the full unittest suite (56 expected) before merge.

## Phase 3C: local scheduler

Run `python -m src.scheduler_cli --db data/phase3c-test.sqlite3 --demo-after 10` and wait ten seconds without entering a command. The light turns on automatically. Enter `status light`, then `exit`. Optional `--movie-mode` enables device rules. The demo is opt-in and schedules are not saved. Run all 66 expected tests before merge.

Scheduler console stabilization: interactive Windows terminals use nonblocking keyboard polling and prompt redraw. Enter and Backspace are supported; arrow-key editing/history are not. Keep commands on one display line. Portable fallback may still show asynchronous notifications beside input. Run 73 expected tests and manually verify partial input during scheduled notifications before merge.

## Phase 3D: saved automation

Use a fresh test database: `python -m src.scheduler_cli --db data/phase3d-test.sqlite3 --seed-demo --demo-after 10` saves Movie Mode and a one-shot light-on schedule without executing them. Then run `python -m src.scheduler_cli --db data/phase3d-test.sqlite3 --saved`. After the schedule executes, turn off light, exit, restart with --saved and verify it stays off. Saved rules activate only in explicit saved mode. Duplicate seed is rejected. Expected 85 tests. Schema upgrades to v2; back up existing databases before opening with this version. Older code cannot open v2.

## Phase 3E.1 permissions

Trusted Python callers label manual, automation and schedule requests. Default policy preserves existing device actions; automatic callers cannot request help/list/status/exit. An owner can inject `PermissionPolicy(automation_actions=frozenset(), schedule_actions=frozenset())` into PersistentSession to disable automatic actions without disabling manual commands. Origins are present on session events, not persisted in SQLite history yet. This is not authentication or a sandbox. Expected 94 tests.

## Phase 1 hardware discovery

Owner experiments verified local Sony BRAVIA KDL-50W800D power, mute and relative volume control with a connected soundbar, including WAN-disconnected operation. See [compatibility](docs/tv_compatibility.md) and [test evidence](docs/hardware_test_report.md). External numerical volume is not reliably readable or settable by the tested interface. Python adapter and physical safety integration remain pending; current CLI controls virtual devices only. Full release acceptance tests remain pending.

## Phase 1.13A — HTTP transport

The standalone `src.communication.http_transport.HTTPTransport` accepts a trusted private IPv4 address and runtime PSK, sends direct HTTP POST requests and returns status/body. No physical CLI integration yet. Run `python -m unittest discover -s tests -p test_http_transport.py -v` (14 expected), then the full suite (108 expected). No new packages. Never use real credentials in tests or logs.

## Phase 1.13B — Sony JSON-RPC

`SonyJsonRpcClient(transport).call(service, method, params=None, version="1.0")` returns a validated Sony result array. Supports system/audio and versions 1.0–1.2; no physical CLI integration. Run `python -m unittest discover -s tests -p test_json_rpc.py -v` (32 expected), then the full suite (140 expected). Tests use mocked transport, no credentials or network.

## Sony TV communication and supervised testing

Python 3.12 and its standard library are sufficient. Copy `config/tv.example.json` into the ignored `config/local/tv.json` and edit the private copy. Keep actual addresses and the PSK out of Git and terminal output. The [supervised test runbook](docs/sony_tv_manual_test.md) shows how to verify the ignore rule and how to run the read-only diagnostic or explicit manual control after owner approval. The TV API uses direct LAN HTTP. Relative volume remains an acknowledged command with physical feedback from the owner. Numeric external soundbar volume is unavailable.

Run `python -m unittest discover -s tests -v` and `python -m src.main` using the project interpreter for the automated suite and virtual demo. Both run independently of the TV and private configuration.


### Supervised Python hardware verification — 2026-12-09

Owner verification passed: 176 automated tests, virtual demo, supervised physical TV/audio control, five-minute standby recovery, manual remote coexistence, cross-room diagnostics and offline physical control. See [the detailed verification record](docs/sony_tv_manual_test.md). Extended terrace reliability testing is deferred. Physical adapter integration, hardware safety/permissions and full standalone deployment acceptance remain pending. No runtime code changed during documentation finalization.


### Phase 1.16B — Capability foundation

Owner approved explicit standard-library ABC capability interfaces and a manual-only physical integration path. Phase 3 remains paused. `src/devices/capabilities.py` defines optional mute, absolute volume, relative volume and brightness contracts; existing BaseDevice supplies power. VirtualTV and VirtualLight explicitly implement their existing capabilities without changing their method bodies or snapshots. `tests/test_capabilities.py` adds five tests for membership, abstract enforcement and preserved behavior. Changes published on a separate feature branch via GitHub; local Python execution pending. Next: verify the component and full regression suite before capability-based dispatch. No hardware or database changes.


### Phase 1.16C — Capability dispatch

Phase 1.16B owner verification at 273fb4c: five component tests (0.002s), all 181 tests (2.267s), exit codes zero, original demo, clean diff and working tree. Phase 1.16C replaces concrete virtual type checks with explicit capability ABCs and adds `volume up <device>` / `volume down <device>` grammar and strict direct-command validation. Relative volume is manual-only; automatic allowlists remain unchanged. Eight new tests use a simulated capability implementation, with no physical adapter registered. Local execution pending (expected 189 tests). Existing aliases and database schema unchanged. Physical outcome semantics and target-specific safety gates are required before registering physical hardware. Next: state and outcome models after owner review.


### Phase 1.16D — State and outcome models

Phase 1.16C owner verification: eight component tests (0.002s), 189 total (2.164s), exit codes zero, manual grammar/capability rejection, original demo and clean diff/tree. Exact local SHA and full manual sequence not supplied. Phase 1.16D adds immutable scalar observations with unknown/observed/stale/unsupported quality, explicit invalidation and process-local monotonic freshness; stale values are separate from current values in JSON snapshots. CommandResult retains existing positional arguments and adds outcome evidence (verified, acknowledged, rejected, unknown), with consistent Boolean flags. Legacy results default to verified/rejected; physical paths must explicitly classify evidence in later phases. Existing virtual snapshots and persistence schema unchanged. Eleven new tests; expected 200 total, local execution pending. No hardware access or new dependencies. Next: Sony adapter after owner review.


### Phase 1.16E — Isolated Sony adapter

Phase 1.16D owner verification: 11 component tests (0.004s), 200 total (2.572s), exit codes zero, exact manual state/outcome examples, original demo and clean diff/tree. Exact local SHA not supplied. SonyTVDevice reuses the controller, exposes cached observations with a provisional ten-second freshness window, explicit read-only refresh, power/mute readback and relative-volume acknowledgement without numerical inference. Communication/protocol mutation failures conservatively yield unknown and latch further mutations; acknowledged but failed/mismatched readback also latches. Unsupported advertised direction is rejected. No latch reset yet; later supervised recovery required. Dispatcher temporarily denies non-VirtualDevice mutations, including direct adapter registration, until hardware policy and outcome routing are implemented. No application registration, physical I/O tests, persistence changes or dependencies. Fourteen new mock tests; expected 214 total, local execution pending. Readback establishes TV-reported state only, not physical soundbar effect. Next: controlled registration and safety integration.


### Phase 1.16F — Read-only physical registration

Phase 1.16E owner verification: 214 tests (2.371s), exit zero, exact simulated adapter demonstration, original demo and clean diff/tree. Separate component output and exact local SHA not supplied. `python -m src.cli --sony-tv` explicitly registers sony-tv using existing ignored configuration; default CLI never loads it. Startup/help/list use no network; explicit manual status uses PhysicalStateReader, with sanitized communication errors. Physical mutations remain denied. Persistent manager rejects nonvirtual registration. Invalid configuration exits 1 with virtual-only fallback instructions. Nine new mock tests, expected 223 total; local verification pending. No hardware required for this checkpoint, no schema or dependency changes. Next: supervised hardware safety and outcome routing.


### Phase 1.16G — Supervised hardware policy

Phase 1.16F owner verification: nine component tests (0.017s), 223 total (2.418s), exit zero, CLI help, exact mock registration demonstration, original demo, ignored private config and clean diff/tree; exact SHA not supplied. HardwarePolicy defaults disabled and allows only manual power, mute and relative volume. CLI requires --sony-tv --allow-mutations and interactive stdin/stdout; power-on, unmute and volume-up require per-operation CONFIRM after a warning about unknown absolute volume. Dispatcher checks capability and uncertainty before confirmation, propagates explicit outcomes, and preserves virtual behavior. No numerical audio ceiling is claimed. Thirteen mock tests added; expected 236 total, local execution pending. Trusted in-process callers can bypass CLI supervision; no sandbox. Uncertainty latch remains process-local, no recovery yet; physical tests deferred. Do not use real mutation mode until H/I review and physical verification session.


### Phase 1.16H — Durable supervised recovery

Phase 1.16G owner verification: 13 component tests (0.013s), 236 total (2.371s), exit zero, expected argparse rejection exit 2, exact mock safety demo, original demo and ignored config/clean diff/tree. Exact SHA not supplied. Supervised CLI uses a separate ignored data/sony-safety.sqlite3 marker, initially blocked, with SQLite FULL synchronous commits before mutations and an OS lock file held across operation/recovery. Unknown or mismatched readback retains marker; acknowledged relative operation clears marker without claiming numerical feedback. `recover sony-tv` requires fresh reported power/mute/output and explicit RECOVER after physical inspection, never replay. Read-only status does not unlock. Missing marker starts blocked, corrupt/unavailable storage denies mutation. Twelve mock tests, expected 248 total, local execution pending. Direct injected builder/adapter without store retains earlier in-memory behavior for tests/trusted callers; CLI mutation mode always supplies store. OS locking only coordinates cooperating instances using same path; standalone Sony console and physical remote bypass it. No protection against deliberate local file tampering, filesystem rollback or all power-loss scenarios. No real hardware use until I/J review. Read-only CLI does not load durable marker. Next: communication failure handling and review.


### Phase 1.16I.2 — Shared physical safety boundary

I.1 owner verification: 254 tests in 2.462s, exit 0, clean diff/tree after correcting integration HTTP header fixtures. I.2 standalone manual console now maps its existing commands through CommandDispatcher and SonyTVDevice, shares the default durable marker with integrated CLI, and adds `recover` (type RECOVER after physical inspection). Power on, unmute and volume up require CONFIRM. Both terminal streams must be interactive. Supported builder and standalone session reject mutation mode without a store; adapter without store is read-only. Status uses SQLite read-only URI and missing marker is blocked without creating files. Existing mutation tests now use isolated initialized temporary stores; seven new process/interface tests expected 261 total, not executed here. Child os._exit tests committed marker survival and lock release, not power loss or a crash during real transmission. Low-level controller remains trusted protocol API, not an authorization boundary; direct adapter calls with a store do not enforce operator confirmation, which belongs to dispatcher. Arbitrary Python, remote control, alternate paths and local tampering remain outside protection. Older manual instructions above are superseded by these recovery/confirmation requirements. No physical mutations until local verification and final review.


## Phase 1.16J–L — Owner hardware acceptance (2026-12-10)

Owner ran seven process safety tests (0.333 s) and all 261 regression tests (4.887 s), both exit 0. Expected argparse rejection appeared in tests. Exact local SHA and final repeated regression output not supplied. Earlier I.2 manual shared-marker demonstration, original virtual demo, ignored private paths and clean diff/tree passed. Final source review covered dispatcher, adapter, recovery store and both consoles. No production code changed in this acceptance update.

Integrated CLI registered virtual TV/light and physical Sony TV; initial observations unknown, absolute external volume unsupported. Read-only mutations denied; blocked marker prevented physical commands. Recovery initially failed, later succeeded with explicit RECOVER; incorrect confirmation casing rejected. All six supported mutations succeeded: relative volume acknowledged, power and mute matched TV readback. Owner confirmed physical effects, remote reconciliation, laptop Wi-Fi interruption and restoration, virtual independence and normal final hardware state. Standby full status refresh failed safely; active refresh recovered. No actual interrupted mutation transmission tested; subprocess/fault injection covers modeled uncertainty, not physical power loss.

Offline baseline 16:06:56, isolation checkpoint 16:08:42, restored checkpoint 16:15:50 local time. Both external HTTPS endpoints succeeded before/after and failed certificate trust validation during isolation (curl 60, cause unknown; not proof alone). Owner confirmed continuous physical WAN disconnection, no alternative connection, all six physical effects and fresh process startup before reconnection. Local ping 4/4, mean 5 ms, TCP 80 and diagnostic successful. Virtual volume 45 and brightness 75 verified; fresh CLI starts with default virtual state by design. Final pre-reconnection external probe not supplied; 7m08s checkpoint interval is not exact outage duration. Raw logs, cookies, credentials and private network identifiers excluded.

Accepted scope: supervised manual local control only. Standby partial-state reconciliation and recovery rejection diagnostics remain improvement items; ten-second recovery freshness is cached age, not proof of unchanged physical state. Absolute soundbar volume and independent soundbar telemetry unavailable. Physical automation remains disabled; persistent manager virtual-only. HTTP plaintext on trusted LAN, no port forwarding; low-level trusted callers and physical remote outside dispatcher boundary. No mandatory cloud or LLM runtime for tested control. Full deployment acceptance remains separate. Owner confirmed physical acceptance and requested Phase 1 completion; repository merge awaits explicit review approval and final local revision checks. Phase 3 draft PR remains frozen until merge.


## Phase 3E.2R — Safety reconciliation

Post-merge main f669c6d owner verified 261 tests in 3.837 s, exit 0 and clean synchronized tree. Owner approved fresh branch from that revision; frozen PR 9 preserved. Ported immutable DeviceLimits and DeviceSafetyPolicy and 20 original tests. Dispatcher retains physical path, confirmation and recovery unchanged; configured limits must target registered virtual devices, capability checks precede numerical checks, power-on checks existing absolute settings. Configured virtual relative-volume requests fail closed; unconfigured relative capability remains compatible. PersistentSession forwards optional policy and remains virtual-only. Four cross-layer mock tests cover physical policy rejection, confirmation, automatic denial and unknown outcome with independent virtual limits. Expected 285 tests, local execution pending. No dependencies, schema changes or live hardware required. Limits are injected programmatically, not persisted or CLI-configured; unmute exposure and continuous enforcement remain outside this checkpoint. Next: component and full regression tests, review and owner approval.

## Phase 3E.3 — Virtual command conflicts

Both scheduler consoles collect at most one manual command before sampling the clock. Each poll handles that command first, then due schedules in definition order, then event rules in FIFO admission order. The first committed write to a device property wins for that poll. An opposing request reports `conflict_suppressed`, and an identical absolute request reports `coalesced`. Schedule occurrences with either outcome are consumed. Manual `exit` ends the poll before any due occurrence is claimed.

Scheduled conditions see earlier committed commands from the same poll. Rule conditions are evaluated when their rule runs, after all due schedule roots. Permission and safety checks still apply to every request, including checks on current volume or brightness when powering on. Use `./.venv/Scripts/python.exe -m unittest discover -s tests -q` from the repository root to verify the virtual and mocked hardware paths. [Polling, storage, and rule admission details](docs/architecture.md#phase-3e3--virtual-command-conflicts)

## Phase 3E.4 — Manual override

In the persistent virtual console or scheduler console, enter `override 120 set light brightness 30` to protect that brightness for two minutes. Use 1 to 3,600 whole seconds, written as ASCII digits without a sign or leading zeros. Absolute power, mute, volume, and brightness writes can activate an override where the device supports the action. Use `cancel override light brightness` to end it early. Other cancellation properties are `powered`, `muted`, and `volume`.

A later ordinary manual write can change the protected property without moving the deadline. An explicit replacement write starts a new duration for that property. Automatic writes that would change the protected value are suppressed. Cancellation and expiration keep the current device value, and suppressed work stays consumed. Restart restores remaining time from the local wall clock, so set the Windows clock correctly before starting a saved scheduler. [Timing, storage, and safety details](docs/architecture.md#phase-3e4--manual-override)

## Phase 3E.5 — Virtual failure recovery

If a persistent session shuts down after a storage error, fix the storage problem and reopen the same local database. Startup reports blocked virtual devices and, in saved scheduler mode, incomplete schedule occurrences. For a blocked virtual device, run `status light` or `status tv` to inspect the restored snapshot, then run `recover virtual light` or `recover virtual tv` when you are ready to release it. Recovery verifies the committed database state and releases the device without replaying the interrupted command. A scheduled occurrence that was already claimed stays consumed.

A confirmed scheduler-only storage fault can pause schedules and rules while leaving manual commands available. A shared storage problem stops persistent mutations. Keep a closed-database backup before repairing or restoring a corrupt database. The supervised physical recovery flow continues to use its own marker and confirmation. [Recovery boundaries and performance](docs/architecture.md#phase-3e5--virtual-failure-recovery)

## Phase 3E.6 — Local audit

Inspect the newest audit records from an existing virtual database with the project interpreter.

```powershell
.\.venv\Scripts\python.exe -m src.audit_cli --db data/jarvis.sqlite3 --limit 20
.\.venv\Scripts\python.exe -m src.audit_cli --db data/jarvis.sqlite3 --device demo-light --origin schedule --outcome override_suppressed
```

Use `--hours` to restrict recent records or copy a `correlation_id` from the output into `--correlation-id` to follow a turn. For custom devices, use the opaque `device_id` shown by an unfiltered query. The inspector opens the file read-only and emits at most 200 JSON lines per call. Ordinary records are retained for up to 30 days and 10,000 rows, with pruning on database open and audit writes. Pending recovery intents and claimed occurrences follow their own recovery rules. Someone with database write access can change the audit records. [Audit design and limitations](docs/architecture.md#phase-3e6--local-audit)
