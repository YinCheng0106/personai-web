# Local build admission v3

v3 adds explicit cross-invocation admission without changing v1/v2. v2 still
requires one run ID, the full source pair and its exact original command.
The new CLI never builds, installs, starts, promotes or deploys anything.

The v3 candidate uses `scripts/demo_release_admission.schema.v3.json`. It lists
both independent source commits, the evidence tooling commit, approved public
configuration and its canonical SHA-256 fingerprint, and each build's original
receipt filename/digest, source manifest filename/digest, command ID and artifact
filename/digest. Web also binds BUILD_ID and the complete output digest manifest;
API binds its package version. Supporting evidence pins loader observations,
frozen-install records, dependency inventories, toolchain and build logs.

The separate approval document follows the schema's `x-approval` contract. It
pins the **raw candidate file digest**, source commits, tooling commit, exact
public configuration and approved command IDs. Review it independently; do not
regenerate it merely because a verification failed. Any changed candidate needs
new explicit review. Receipt digests identify their independent invocations;
there is no invented shared run ID and historical receipts remain unchanged.

Allowed argv is defined in `COMMANDS`, including exact executables. In particular,
`web-webpack` requires `/opt/homebrew/bin/node node_modules/next/dist/bin/next
build --webpack` **and** inclusion of `web-webpack` in the separate approval.
No extra flags, shell strings or executable basename normalization are accepted.
The original Web install command is also checked verbatim against `INSTALL`.
These paths deliberately describe this local builder; another builder needs a
reviewed contract/tooling change, not silent normalization.

```text
python3 -B scripts/demo_release_admission.py \
  --candidate /absolute/private/release-candidate.v3.json \
  --approval /absolute/private/release-approval.v3.json \
  --web-evidence-root /absolute/private/web-build-evidence \
  --api-evidence-root /absolute/private/api-build-evidence \
  --web-repo /Users/yincheng/development/personai-web \
  --api-repo /Users/yincheng/development/personai-api
```

Each source manifest is compared to the complete tree/blobs of its own pinned
Git revision, rather than the current documentation HEAD. The actual loaded
admission code/schema and dependencies must match the separately pinned tooling
revision. Web archives undergo path, completeness, digest, BUILD_ID and every
output-file digest checks. API wheels undergo metadata, full RECORD coverage,
hash/size and every packaged Python source comparison. Actual Next loader
observations must match the pinned build configuration with no dotenv/private
inputs. Missing, changed, substituted, stale source identities and partial
candidates fail closed. Freshness means the explicitly approved revisions and
bytes; this is not a wall-clock expiry policy or proof an artifact was built
recently. A historical wheel at the approved source can intentionally be reused.

Only the known original `web-2b1h` and `api-2b1r` observer formats are adapted;
these are adapter names, not rewritten receipt schema claims. All sidecars are
read from explicitly supplied directories. No artifact extraction or runtime
credential discovery occurs. Errors contain fixed codes and return nonzero;
input paths, command values, environment values and exception text are not echoed.

**Trust boundary:** the approval, receipts, digests, logs and local Git objects
are unsigned local observations. Hashes detect disagreement relative to an
independently retained approval; they do not authenticate its author, establish
causal source-to-output provenance, prevent coordinated rewriting of all local
inputs, or constitute cryptographic builder attestation. Retain the reviewed
approval digest separately if protection against local replacement is required.

A successful result is **build admission only**. Runtime and end-to-end fields
are constrained to `NOT VERIFIED`. This tool does not establish API dependency
compatibility, database/schema readiness, sessions/JWT/JWKS, camera/MediaPipe,
two-person PK, deployment readiness, or authorization for Phase 2C.
