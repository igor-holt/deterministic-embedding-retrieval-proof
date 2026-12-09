# Offline Podman packaging

The container recipe packages the standard-library `elf_protocol` CLI and the
two fixed receiver CLIs. The protocol core has no networking or command
execution. The runner's `plan` command validates and describes a manifest; it
does not execute its directives. The separate `receiver` routes verify either
explicit artifact bytes or a typed Notion snapshot through the unchanged local
journal. See [the receiver deployment contract](PODMAN_RECEIVER.md).

## Preconditions

- Use local **rootless Podman on Linux**, with subordinate UID/GID mappings and
  working cgroup resource controls. The runner requires Podman's reported
  `host.security.rootless: true` and `host.serviceIsRemote: false` before execution.
- Stage a trusted Python 3.11+ base image and any built ELF image through the
  deployment's **approved hardened egress proxy** before invoking the adapter.
  Both build and run use `--pull=never`; this runner does not fetch images, set
  up proxies, log in to registries, or configure network bridges.
- Select the base using a fully qualified `registry/path@sha256:` reference
  with 64 lowercase hex digits. Select the ELF runtime by that form or an
  explicit `sha256:` local image ID. Mutable tags and abbreviated IDs fail.
- Keep the manifest in a trusted, stable local directory. It must be an ordinary
  file; symlinks, directories, devices, and pipes fail. Spaces are supported.
  Commas, colons, quotes, backslashes, and control characters are rejected by this
  runner's mount profile. Concurrent host modification is outside the adapter's
  trust boundary; the core validates the complete bounded snapshot it reads.

The native `info` probe authorizes only the literal JSON booleans
`host.security.rootless: true` and `host.serviceIsRemote: false`. Numeric,
string or null flag values are never coerced. Unrelated valid numeric tokens
are syntax-checked but have no arithmetic meaning in this probe; their
magnitudes are ignored without becoming default capability flags. This makes
admission independent of Python's global decimal-digit conversion limit.
Malformed JSON and nonstandard NaN/Infinity constants reject through the
runner's structured error path. Subprocess failures remain separate failures;
this local parser policy does not establish that Podman actually ran.

The base must already provide `python3` in `/usr/local/bin`, `/usr/bin`, or `/bin`;
the `Containerfile` performs no package
installation or `RUN` operation. Its image argument has no default. The recipe
copies `elf_protocol/`, `scripts/elf_receiver.py` and
`scripts/elf_notion_receiver.py` under `/opt/elf`, with UID/GID `65532:65532`.
Both scripts are required to reproduce the existing installed-source identities;
copying the package alone cannot identify or invoke those receivers. Other
scripts, captures, tests and evidence are excluded from these copies. The default
entry point remains the core CLI.

## Build and inspect

Set `ELF_BASE_IMAGE` to the exact approved, locally staged base reference. Then
inspect the argument list before building:

```sh
python3 scripts/podman.py build --base-image "$ELF_BASE_IMAGE" --dry-run
python3 scripts/podman.py build --base-image "$ELF_BASE_IMAGE"
```

The build uses the repository root resolved from the runner's own location,
independent of the caller's current working directory. Record the resulting
full image ID from Podman and set `ELF_RUNTIME_IMAGE` to `sha256:` plus that ID,
or to an approved immutable registry digest already staged locally.

```sh
python3 scripts/podman.py plan --image "$ELF_RUNTIME_IMAGE" \
  --manifest ./examples/conformance.jsonl --dry-run
python3 scripts/podman.py plan --image "$ELF_RUNTIME_IMAGE" \
  --manifest ./examples/conformance.jsonl
```

Replace the example path with the actual manifest path. Dry-run only prints
JSON containing the argument list and `rootless_checked: false`; it does not
probe Podman or claim that the image exists. Actual execution fails clearly if
Podman is unavailable or rootless mode cannot be established.

## Execution boundary

The helper launches an argument list with `subprocess.run`, without a shell.
The runtime uses an isolated network namespace with no network, disables proxy
environment forwarding, drops all capabilities, enables no-new-privileges, and
sets CPU, memory, and process limits. The planner retains **1 CPU, 256 MiB,
and 64 PIDs**. Receiver operations retain 1 CPU and 64 PIDs but require an
explicit `--memory-mib` choice from 256 through 2048; no receiver capacity is
certified by that range. Automatic restart, image healthchecks and the container
log driver are disabled. The
filesystem is read-only, including default temporary filesystems. Image-declared
volumes and automatic default mounts are disabled, and default container
environment variables are cleared. Only the
named manifest is bind mounted for `plan`, read-only, at
`/input/manifest.jsonl`. Receiver routes mount each explicit input file
read-only; state operations additionally require two narrow writable parents.
No host credentials, agent sockets, source tree, or general output directory is
mounted. Operator-captured stdout/stderr remains subject to its source privacy.

The caller's UID/GID is mapped to container UID/GID `65532:65532`; the helper
does not change host file ownership or permissions. On SELinux systems the
staging file must already have an appropriate label. The helper neither
relabels files nor disables SELinux. Unsupported host controls remain an error;
the helper does not remove hardening flags to make a run succeed.

Use the core's host CLI for the other core commands (`validate`, `canonicalize`,
`verify`). The image entry point also supports those commands. The host adapter
allows only `build`, `plan`, and the fixed receiver operations documented in
[PODMAN_RECEIVER.md](PODMAN_RECEIVER.md); it accepts no arbitrary command,
adapter, entry point, extra mount, environment injection or network mode.

## Evidence and remaining gates

Native argument/admission, failure-state preservation and staged-file-layout
checks are recorded in `evidence/podman-receiver-verification.json`. They include
the complete Python suites on both recorded runtimes and preserve the previous
evidence unchanged. **No Podman engine was invoked for this extension. Container
build, execution and resource enforcement remain unverified.** No image digest, container execution receipt,
proxy deployment, Drive integration, or `/nexus_bridge` / `/autokogi` integration
is claimed. A pinned image identifies content; it does not by itself prove
trusted provenance or a reproducible image build. The production acceptance
gate is an actual rootless run on an approved host, including resource controls,
file accessibility, and equality with the host CLI's canonical plan output.

Primary option references:

- [Podman run](https://docs.podman.io/en/latest/markdown/podman-run.1.html)
- [Podman build](https://docs.podman.io/en/latest/markdown/podman-build.1.html)
- [Podman info](https://docs.podman.io/en/latest/markdown/podman-info.1.html)
