# VIGIL

**A local file integrity monitor for small folders.** VIGIL compares files to a trusted SHA-256 baseline and groups related changes into incidents you can inspect in a local dashboard.

![VIGIL demo showing one incident escalating from medium to critical when ten modified files change extension](docs/incident.svg)

## Try it in a minute

Use Python 3.9 or later with SQLite support. The program uses the Python standard library. Run these commands from the extracted project folder in a terminal on macOS or Linux.

```sh
python3 vigil.py init --sample
python3 vigil.py run
```

The first command creates five small lab files in an empty `monitored/` folder and records their hashes once. The second opens the dashboard at `http://127.0.0.1:8766/`. Leave the terminal open. Use **Behavior alerts → Run demo** and select **10 writes then renames**. The five simulations run in memory and leave your incident history unchanged.

Press **Ctrl+C** to stop. Restart with `python3 vigil.py run`. Use `--no-browser` for a headless session or `--port 0` to select a free port and print the local URL.

### See a real integrity check

In the sample project, open `monitored/config.json` in an editor, change the value of `version` from 1 to 2 and save. Wait for the next refresh. The event log distinguishes two observations.

| Event | Score | What happened |
| --- | ---: | --- |
| MODIFIED | 20 · Medium | The content changed since the last scan. |
| ALERT | 70 · Critical | The current digest differs from the trusted digest. |

Undo the change and save the original bytes, including whitespace. A matching file yields **VERIFIED**. A tool that adds a trailing newline changes the digest.

For your own files, start from a fresh project copy. Put a small set of known-good files under `monitored/`, then run `python3 vigil.py init` without the sample option. Initialization refuses to overwrite a baseline. Keep a separate trusted copy of the baseline if local tampering matters.

## Detection rules

Each rule uses the previous 10 seconds of observations. The left edge is excluded. A second write to a path refreshes its timestamp. The rule fires once on crossing its threshold and rearms after its count falls below the threshold.

| Demo input | Behavior result |
| --- | --- |
| Ten writes to one path | No behavior alert |
| Ten distinct modified paths within 10 seconds | MEDIUM |
| Ten paths modified two seconds apart | No behavior alert |
| 25 paths removed within 10 seconds | HIGH |
| Ten modified paths followed by extension changes to those same paths | The existing MEDIUM incident becomes CRITICAL |

The upgrade keeps the incident ID, original opening time and first set of paths. A different set does not inherit that incident ID. **Alert history** shows the 20 most recently updated incidents. The event log and charts display up to 5,000 individual records. Their filters do not narrow behavior counts.

### Review priority

The raw scores are heuristics for a lab. They do not estimate the likelihood of compromise.

| Event | VERIFIED | CREATED | MODIFIED | MOVED | UNTRACKED | DELETED | ALERT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Base | 0 | 10 | 10 | 15 | 25 | 40 | 60 |

For non-verified events, add 10 for `.json`, 15 for `.py`, 20 for `.sh`, 25 for `.env` or 30 for `.pem`. Matching ignores case and uses the destination for moves. A verified match always scores zero. Bands begin at **0 LOW**, **20 MEDIUM**, **40 HIGH** and **70 CRITICAL**.

## How it works

1. [Integrity](src/integrity.py) hashes regular files in 64 KiB chunks. It skips symlinks and special files. An incomplete scan does not replace the last complete snapshot.
2. [Monitor](src/monitor.py) compares consecutive snapshots, then checks changed paths against the original baseline. Startup findings do not count as a fresh burst.
3. [Behavior](src/behavior.py) tracks distinct paths using a monotonic clock and an expiration heap. [Risk](src/risk.py) scores individual events separately.
4. [Storage](src/storage.py) writes event rows and incident updates in a single SQLite transaction. [Dashboard](src/dashboard.py) serves only the local interface and a read-only JSON feed. The page refreshes every three seconds.

## Tests and one-off checks

```sh
python3 -m unittest discover -v
python3 vigil.py check
```

Tests create isolated temporary folders. They cover threshold edges, rename correlation, persistent incident IDs, failed scans, database rollback and the live loopback API. The check command compares the current files against the baseline without appending events. Exit codes are 0 for a match, 1 for differences and 2 for a setup or read error.

## Scope and limitations

- Intended for a small local lab. After each scan, VIGIL waits 0.5 seconds and hashes the files again. It can miss transient edits and writes followed by renames within one scan interval. A file must be observed as modified before a later extension change can qualify.
- A move is inferred from a unique device and inode match. Identifier reuse, hard links and editors that replace files can change the result. Directory scans are not atomic.
- The monitor reports changes. It cannot identify the actor, prevent edits or prove malware was involved. A legitimate batch job can trip these rules.
- The local dashboard has no authentication. Use it only on a trusted machine. File paths, timestamps and priorities stay in `runtime/vigil.db`. Baseline digests live in `runtime/baseline.json`. Local logs grow over time. They and the baseline can be changed by someone with sufficient access.
- Keep `monitored/` and `runtime/` out of public repositories. Both are ignored by Git. The dashboard never serves arbitrary files from either directory.

## Release notes

Version 1.0 keeps the earlier rolling detector, demo and dashboard. This standalone edition uses snapshot polling in place of the original Watchdog integration. It creates its own local state. Start from a clean folder and keep older baselines and databases separate.

[Turkish technical walkthrough](docs/TEKNIK-REHBER.md)
