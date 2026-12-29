# Agent instructions

## Project

`caur` manages signed custom Arch Linux binary repositories on GitHub Pages.
Its primary target is a solo maintainer; independent approvals are optional.
The authoritative specification is **`specs/spec.md`** (not a separate
`specs.md` file). Read it before changing behavior.

- `src/`: Rust CLI, configuration validation, package management, GitHub
  operations, signing, and scaffold generation.
- `src/pull_request.rs`: shared clean-default-branch preflight/lock, safe
  fast-forward, isolated request worktrees, intended-file staging, pending-PR
  conflict checks and automatic commit/push/PR summaries. Never force, stash or
  discard user work; retain failed requests separately from accepted main.
- `templates/baselines/validate-2.0.0.yml`: exact historical workflow compatibility
  boundary for `request-ci-2.1.0`; never edit it to broaden migration acceptance.
- `templates/baselines/validate-2.1.0.yml`: exact historical workflow compatibility
  boundary for `guided-setup-styles-2.2.0`; never edit it to broaden migration acceptance.
- Template 2.3.0 migration `catalog-experience-2.3.0` accepts the exact 2.2.0
  automation Git blob `513081774a7b186c32d2d3615aff405634ec3f41` and the
  branch-rendered 2.1.0 validation baseline. It preserves the selected style and
  adds progressively enhanced setup tabs/copy controls and semantic package cards.
- Template 2.4.0 migration `update-artifact-dotfiles-2.4.0` accepts the exact
  branch-rendered historical 2.3.0 update workflow and known 2.3.0 automation
  baselines. It explicitly includes hidden files so generated `.SRCINFO` reaches
  the separate PR-opening job and updates automation to recognize 2.4.0;
  customized managed files fail closed without `--force`.
- Template 2.4.1 migration `restore-package-schema-compatibility-2.4.1`
  accepts only the exact known-broken 2.4.0 automation and branch-rendered
  workflows. It restores schema-3 and release-archive compatibility by replacing
  only automation and metadata; customized automation fails closed without
  `--force`, while workflows and package metadata remain unchanged.
- Template 2.5.0 migration `partial-update-prs-2.5.0` accepts only exact 2.4.1
  automation and branch-rendered update workflow baselines. Package-scoped
  preparation and PR failures are recorded so valid updates still open PRs,
  after which the workflow fails for notification. Global integrity and
  credential failures remain fail closed; customized managed files require
  reviewed `--force` replacement.
- Template 2.7.0 migration `group-package-versions-2.7.0` fingerprints exact
  2.6.0 automation and four styles, groups versions by Arch ordering, and
  provides exact-archive installation only with explicit remote-file signature
  policy guidance. It preserves customized workflows and index templates; changed
  automation or styles require reviewed `--force` replacement.
- Template 2.6.0 migration `workflow-logs-and-readable-prs-2.6.0` accepts only
  exact 2.5.0 automation and branch-rendered validation, update and publication
  workflows plus exact index/style templates. It enables maximum-safe step-by-step
  Actions logs, structured generated PR Markdown, and a native retained-binary
  storage inventory whose exact sizes include restored pre-upgrade artifacts,
  while keeping credentials and machine output suppressed; customized managed
  files require reviewed `--force` replacement.
- `src/package.rs` and `templates/automation.py`: multi-pattern Arch source
  release-archive onboarding, safe container-only expansion, recursive definition
  discovery, and schema-2 archive provenance/update asset policies.
  `caur package check` reuses discovery/validation without managed preflight or
  Git/GitHub writes, supports public sources and local `--directory`, and embeds
  the CLI-only `src/package_check.py` for isolated source checks/optional builds.
  It changes no managed templates. `tests/test_package_check.py` uses fake tools
  and mocked automation; never test it via real imports or GitHub mutations.
  The opt-in Docker suite additionally checks a local fixture's clean build,
  unchanged inputs, and rejected source corruption through the rebuilt CLI.
  Checker fixture timeouts request handled CLI cancellation before falling back
  to a hard kill; the default suite mocks this cleanup path without Docker.
- `src/templates.rs`: template 1.1.0 migration `archive-assets-1.1.0` from the
  explicitly fingerprinted 1.0.0 executable-automation baseline. Documentation
  differences never gate compatibility: preserve maintainer text outside the
  marked archive-maintenance section; malformed optional markers warn and preserve.
- Template 2.8.0 migration `catalog-attribution-2.8.0` accepts exact 2.7.0
  automation `f5baeb10431eeb2dc21ceb8ab4e5a262a57f6402`, updates its version
  support, owner-based catalog header/profile link and catalog footer, preserving
  unrelated index edits and styles. The header change ships in template 2.8.0
  with CLI 0.6.0 and its existing migration; preview and publication both escape
  `github.owner`.
  Unsupported headers/footers or customized automation fail closed without reviewed
  `--force`; an unsupported header/footer requires disclosed whole-index replacement.
  Older supported migrations include this step.
- `src/doctor.rs`: read-only `caur doctor` host prerequisite checks; suppress
  subprocess diagnostics and never install tools or mutate host/GitHub state.
- `src/initialization.rs`: ten-stage interactive setup, supported PAT prefill
  links, and private non-secret sibling checkpoints for `init --resume`.
- `src/progress.rs` and `src/interrupt.rs`: terminal-aware colors and Linux
  SIGINT/SIGTERM cancellation and the shared five-line subprocess live panel;
  signal handlers only set an atomic flag. Shared completion summaries provide
  labeled details, caution notes and numbered next steps for all commands;
  keep terminal colors out of redirected streams and honor `NO_COLOR`/`TERM=dumb`.
- `templates/`: generated repository workflows, documentation, website
  templates, and Python automation.
- `templates/index.html.tmpl`, `templates/setup.sh.tmpl`, and
  `templates/styles/`: shared generated catalog markup, logged consumer setup,
  and modern/TUI/minimalist/pure-HTML CSS treatments. Whenever generated webpage
  HTML or CSS changes, review and test all four styles against the same markup;
  do not validate only the selected/default style.
  Catalog browser checks cover default and wider fallback heading fonts at 360px;
  measure natural overflow before any temporary no-wrap desktop probe.
- `tests/`: Rust CLI regression tests, Python automation, signing, and opt-in
  Docker integration tests.
- `packaging/`: vendored release/archive and Arch package generation.
- `scripts/bump.sh`: stable CLI major/minor/patch bump helper; `Cargo.toml` is
  authoritative and the helper synchronizes only caur's `Cargo.lock` entry. It
  does not commit, tag, push, or publish; review template history separately.
- `packaging/validate_release.py`: secret-free Arch container generation,
  byte-reproducibility checks, caur archive/recipe validation, and offline package
  build used by tagged releases. Install Rust, Git and PyYAML in the fixture
  container: Rust unit tests need Git and the embedded Python automation's YAML
  import even when makepkg uses `--nodeps`.
- `.github/workflows/test.yml`: this project's CI.
- `.github/workflows/release.yml`: lightweight or annotated `vX.Y.Z` releases in `merlos/caur`;
  requires Cargo version equality and main ancestry, separates read-only build
  from write-only publication responsibility, publishes both vendored sources
  and stable-root `-arch.src.tar.gz` bundles without overwriting release assets.
- `tests/test_release.py`: isolated generator and release-workflow contracts.
- `.github/workflows/website.yml`: builds and publishes the product website from
  `merlos/caur`'s `main` branch to GitHub Pages at `https://caur.merlos.org/`.
  `tests/test_website_workflow.py` guards its scope, permissions, and action pins.
- `website/`: independent Astro marketing site and Starlight task-oriented user
  documentation. `/` is marketing; `/docs/` is maintainer documentation, with
  contributor/release tasks under `development/`. This is not the managed
  repository's generated package catalog. Keep homepage copy direct, show actual
  CLI commands and review-before-publication steps, and link to the provided live
  example at `https://caur-repo.merlos.org`. `website/scripts/check-links.mjs`
  checks homepage messaging/examples as well as built-site links for both bases.
  `docs/start/get-started/` is the short first-run walkthrough; `start/install`
  documents signed repository installation and prerequisites, and `start/source`
  documents user-facing Cargo and release source-bundle alternatives. Preserve
  review-first script setup, independent fingerprint verification, full Arch
  upgrades, and the distinction between source bundles and binary packages.
  Installation and first-run guides lead with `curl -fsSL ... | bash`, preceded
  by an immediate-execution warning and direct script-review link; retain the
  safer download/review/run alternative and explain curl flags in `start/install`.
  `packages/create` and `packages/ai` document recipe authoring and AI assistance;
  `website/public/skills/caur-package/SKILL.md` is a downloadable portable skill.
  Keep guide, prompt, and skill consistent with Rust/Python PKGBUILD validation.
  These are documentation-only aids: never execute sample recipes on the host,
  install the skill automatically, invent checksums, or imply a CLI generator.
  `packages/check` documents the standalone checker; `packages/releases` links
  portable `website/public/examples/arch-release.yml` and `arch-release.py`.
  The skill/prompt include release automation as a default deliverable. Keep the
  examples' narrow scope, pinned identities, build/publication separation,
  non-overwriting release policy, and local-source versus future-URL distinction.
  `tests/test_arch_release_example.py` checks assembly with local Git and static
  workflow/publisher contracts without running recipes, publishing, or deploying.
- `website/src/content/docs/docs/development/template-history.md`: contributor
  history of managed repository template versions, migrations and same-version
  compatibility fixes. Update it whenever generated output changes, a template
  version or migration is added, or existing repositories need a manual backport;
  do not describe CLI-only changes as template changes or invent migrations.
- `README.md`: contributor entry point for developing caur itself. Keep the
  product overview and user quick start (`caur init`, then `caur package add`)
  brief and link to the public website documentation for all other maintainer
  usage. Focus the remainder on downloading, building, installing, testing,
  packaging, and developing the marketing website. Keep prerequisites, commands,
  project paths, and required implementation/acceptance gaps current when those
  workflows change; do not duplicate the full user manual in the README.
- `dist/` and `target/`: generated outputs, not authoritative source files.

## Keep instructions and specifications current

**Update `AGENTS.md` whenever project structure, development workflows, test
commands, or agent-facing constraints change.**

**Update `specs/spec.md` whenever an approved change alters requirements,
commands, schemas, security policy, template compatibility, or acceptance
criteria.** Keep implementation, tests, and affected documentation consistent
in the same change.

Do not weaken the specification merely to match an incomplete implementation.
Record implementation gaps and unverified behavior in `README.md`; ask for
clarification when a requested change conflicts with the specification.
Do not create duplicate `agents.md` or `specs.md` files.

## Development constraints

- Current template is **2.10.0**. Template **2.9.0** adds native `x86_64`/`aarch64` builds and repository
  schema 3 (`architecture` plus optional `additional_architectures`). Preserve
  legacy schema 1/2 x86_64 behavior and package schemas. `arch=any` has exactly one
  producer, the first configured target, and belongs in each target database.
  Select only generic and target-specific dependencies/sources; validate syntax
  for both supported target suffixes. No host PKGBUILD execution or QEMU/binfmt
  installation. Verify native host architecture and container makepkg `CARCH`.
- Template 2.9.0 uses flat downloads: existing x86_64 database/URLs stay unchanged;
  ARM uses `<database>-aarch64` with the same root Server. Missing-build detection,
  idempotence and retention distinguish name/version/architecture. Manifest schema
  2 records architectures and accepts schema-1 x86_64 predecessors. All target
  databases/aliases/signatures deploy atomically after credential-free native
  consumer checks. Stable required `validate` aggregates every native CI job.
  Update preparation has one native producer per package and a secret-free
  validated collector; required PR CI checks all supported configured targets.
- Template 2.9.0's catalog footer displays `.caur.yaml`'s `last_upgraded_by`
  caur CLI version and `template_version`; definition previews and published
  catalogs must render the same validated metadata. Existing 2.9.0 repositories
  need a reviewed manual index-template and automation backport.
- The catalog setup commands use `curl -fsSL` and `-o` for the saved review
  script, preserving the long flags' behavior. Template 2.10.0 migration
  `short-catalog-curl-2.10.0` accepts exact known 2.9.0 automation blobs listed
  in specs/spec.md and exactly one old/new command snippet of each kind.
  Preserve unrelated index edits, workflows, styles, setup templates and policies.
  Customized automation or unsupported commands fail closed without reviewed
  `--force`; unsupported commands require disclosed whole-index replacement.
  Older migrations append this step without broadening historical gates.
  Keep review warnings, script links, and manual setup available in all four styles.
- Migration `arm64-builds-2.9.0` gates exact 2.8.0 automation
  `aa8cc4dc239253d01fcf77ad57e1bf82ae659e6b`, the immutable
  `templates/baselines/{validate,check-updates,publish}-2.8.0.yml`, known setup
  content, architecture notice and known catalog footer. Never broaden these
  historical baselines.
  Preserve unrelated index/styles/config comments and handwritten docs.
  Customized targeted files require reviewed force; unsupported architecture
  markup or an unsupported footer requires disclosed whole-index replacement.
  Older gates remain and
  2.6.0/2.7.0 workflows now require the same exact native-migration baselines.
- ARM uses the digest-pinned project-maintained `ghcr.io/merlos/archlinuxarm`
  `base-devel` image from a verified upstream rootfs, not the official x86_64 image.
  The image-reference correction retains template 2.9.0 and historical migration
  gates; existing repositories need a reviewed stored-automation backport.
  Keep package signature enforcement and builder
  isolation intact. `tests/test_arm64.py` uses files/mocks only; never confuse
  its checks or x86_64 Docker results with native ARM or target-hardware acceptance.
  Raspberry Pi / Apple Silicon support means compatible pacman-based Linux,
  not macOS, device kernels, or guarantees about recipe CPU tuning.
- CLI 0.7.1 initializes/populates the disposable ARM pacman keyring before and
  after the full system upgrade, with GPG diagnostics suppressed even in verbose
  mode and fail-closed cleanup. Keep signature/cryptographic policy unchanged.
  This retains template 2.9.0 and migration gates; existing 2.9.0 repositories
  need a reviewed automation backport. Mocked tests are not native ARM acceptance.
  CLI 0.7.2 ARM keyring initialization first stops container-local GnuPG daemons with
  an explicit `/etc/pacman.d/gnupg` homedir, including after the system upgrade.
  Keep stop/init/populate ordered and fail closed, diagnostics hidden, and policy
  unchanged. PR #21 confirmed 0.7.1 initialization alone did not repair dependency
  verification; daemon restart remains a candidate pending native ARM acceptance.
  This retains template 2.9.0 and requires a reviewed stored-automation backport.

- Preserve Rust MSRV **1.80** and the locked dependency graph. Validate dependency
  changes with that toolchain.
- Rust embeds files from `templates/` at compile time; rebuild the CLI after
  modifying templates or Python automation.
- Clean-build `NETWORK_CONFIG` explicitly sets `PKGEXT='.pkg.tar.zst'` after
  sourcing distribution makepkg settings, including ARM's `.xz` default.
  Preserve the existing artifact format and historical migration gates; this
  same-template fix requires a reviewed stored-automation backport for existing
  repositories. `tests/test_build_network.py` checks only synthetic configuration,
  not host recipes or native ARM acceptance.
- Upgrade confirmation must be a scannable summary with template versions,
  current/proposed Pages URLs, separate local and Git/GitHub effects, and explicit
  no-merge/no-deployment/no-DNS-setting-change statements. Describe unchanged
  URLs accurately; let the shared confirmation helper add the prompt once.
- Keep Rust and Python schema/PKGBUILD validation consistent; test both.
  Accept multi-architecture definitions containing `x86_64`, and `arch=any`;
  preserve their full architecture lists. Build/publish only x86_64-compatible
  artifacts and install generic plus `_x86_64` build dependencies, not other
  architectures' dependencies. This correction retains template 1.1.0 and schemas;
  existing managed automation needs a reviewed manual backport.
- All commands accept global conflicting `--safe`/`--verbose` output flags.
  Safe is the default, not a dry run; preserve confirmations/security checks.
  Share the panel and handled-cancellation support across commands. Stream only
  non-credential Git stdout/stderr, GitHub stderr and opted-in Docker logs;
  keep machine-readable Git, GitHub/API and automation stdout captured and all GPG/credential output
  hidden. Doctor verbose adds safe probe announcements only; suppress all its
  subprocess output. Bound failure stderr capture to 64 KiB, discard oversized
  diagnostic lines and sanitize failure text. All CLI automation calls explicitly
  set `CAUR_PROGRESS=1` and `CAUR_VERBOSE` from the flag, not inherited settings.
  Command-neutral Python retry guidance is presentation-only: template 1.1.0 and
  standalone quiet/JSON contracts remain unchanged; no migration/rewrite.
  Displayed non-credential subprocesses emit a controlled elapsed-time wait
  status after ten seconds without displayed output, repeated while silent.
  This is not measured download progress. Keep arguments/machine output hidden;
  the CLI-only change preserves template 2.0.0 and needs no migration.
- Package addition must announce activity before repository validation and each
  slow upstream/clone/archive/container operation. Stream controlled, flushed
  Python progress on stderr via `CAUR_PROGRESS=1`; keep JSON stdout captured and
  stream only safe statuses by default. Global `--verbose` additionally
  streams sanitized non-credential Git/Docker output; never stream credential
  operations or command arguments. The CLI sets `CAUR_VERBOSE` explicitly and
  routes subprocess content through the bounded live panel, keeping JSON stdout
  captured. High-level Rust action announcements stay outside the panel as
  ordinary persistent output; clear the subprocess panel before a new action.
  Redirected output, CI and `TERM=dumb` use ordinary lines. Clear the panel before
  prompts/summaries and retain failure diagnostics. Progress is opt-in for
  standalone automation and does not alter its machine-readable output contract.
  `tests/test_package_progress.py` uses fake tools/pseudo-terminals to verify
  redraws, fallback, verbosity, credential suppression and interruption cleanup.
  `tests/test_output.py` covers command summaries and terminal/plain formatting
  with isolated fake tools; never run real maintenance mutations to test output.
- Checkout imports keep package schema 1; archive imports require schema 2 and
  template 1.1.0. Existing template 1.0.0 checkout maintenance remains supported.
  Asset globs use only `*` and `?`, contain `-arch`, and end `.tar.gz`; explicit
  repeated globs replace concrete inferred defaults. Never resolve ambiguous
  assets or definitions by pattern priority or automatically replace build code.
  Archive provenance is onboarding-only; updates verify required assets/layout.
  Never silently fix package architectures, source URLs or application recipes.
- Preserve handwritten documentation outside generated markers. Never overwrite
  unrelated local changes.
- Each YAML document has its own integer schema version. Discover packages from
  `packages/*/package.yaml`; do not introduce a global package registry.
- Generated-output changes require an explicit template-version and migration
  decision under the specification. Do not invent historical migrations.
- `caur upgrade --force` bypasses only supported automation/workflow content
  fingerprints. It must warn that customized managed files will be replaced in
  the review PR; never bypass safe paths, clean/default-branch checks,
  confirmation, validation, non-force push, or PR review.
- Template **2.5.0** preserves 2.0.0 networking defaults for all build stages.
  Package schema 3 adds optional `build.network` as a boolean or strict
  prepare/build/package mapping; omitted stages default true, check follows build.
  Schemas 1/2 remain accepted unchanged without explicit build settings.
  New imports on template 2.0.0 use schema 3, with optional archive provenance;
  legacy template imports retain their schema 1/2 rules.
  `templates/automation.py` uses a single makepkg invocation with root-owned
  configuration/supervisor helpers and host-controlled Docker network checkpoints.
  Preserve shell state, fakeroot, checks and offline metadata/archive inspection.
  Policies are container-wide, not a hostile-recipe/per-process sandbox.
  `src/templates.rs` migration `build-network-2.0.0` accepts only the fingerprinted
  1.1.0 baselines specified in specs/spec.md; the 1.0.0 path includes the archive
  migration first. Upgrade confirmation must disclose the new network default.
  `tests/test_build_network.py` covers strict policy parsing and protocol/progress;
  `tests/test_docker.py` covers route changes, shell state, checks and artifacts.
- `request-ci-2.1.0` fingerprints the known 2.0.0 automation and branch-rendered
  historical validate workflow; older supported paths retain their prior gates.
  New PR CI builds only affected enabled packages; disable/purge has no builds.
  Git diff against an immutable base determines scope, not PR labels.
  CLI add/remove/upgrade create PRs by default after a single confirmation.
  Interactive purge does not ask for name typing; scripted exact-name guard stays.
  Preserve configuration/publication distinction and the accepted default checkout.
- `guided-setup-styles-2.2.0` introduces repository schema 2 with required
  `website.style`, a fingerprint-confirmed logged consumer setup script, and four
  CSS-only treatments over shared semantic HTML. The exact 2.1.0 automation
  baseline is `cd4952880754b29f492ebb6d3e19d9308f4c0b74`; reject modified
  executable/workflow variants. Migration defaults to `modern`, preserves package
  metadata/handwritten README content, and changes no DNS, Pages setting,
  build-network default or package schema.
- Template 2.3.0 predecessor restoration forces CDN revalidation for the manifest
  and each file and tries a bounded set of byte-preserving `Accept-Encoding` cache variants to
  prevent GitHub Pages CDN races from mixing
  consecutive atomic deployments. Extensionless pacman database aliases are
  paired with canonical `.tar.gz` URLs only when both manifest digests match.
  Exact checksum/signature verification remains fail-closed. This
  compatibility-preserving automation fix has no migration;
  existing managed repositories need a reviewed manual `.caur/automation.py`
  backport.
- `tests/test_maintenance.py`: real local Git/bare remotes and fake GitHub/container
  tools exercise requests and fingerprinted migrations without network access.
  Historical migration fixtures read the explicitly named Git blobs; keep them
  available in test checkouts. `tests/test_pr_validation.py` verifies CI scope,
  no-build removals and shared purge selection with isolated mocks.

## Security

- Never execute imported PKGBUILDs or build functions on the host. Use disposable
  Arch containers without host home directories, Docker sockets, or secrets.
- Keep untrusted builds separate from signing, update credentials, and deployment.
  Store secrets only in appropriately protected GitHub environments.
- Container builders must use the non-root host UID/GID, including runner UID
  1001. Reuse an existing numeric GID when present. Never recursively chown the
  mounted workspace or broaden permissions to fix cleanup: sticky /tmp ownership
  must remain with the host user. Test both UID 1000 and 1001 behavior.
- Do not pass Docker `--init` to rolling Arch build containers: its injected
  `/usr/bin/docker-init` can conflict with files acquired during `pacman -Syu`.
  Keep force-removal cleanup and cover the container command without live Docker.
- Never print secrets or accept secret CLI arguments or ordinary config files.
- Interactive secret input uses the embedded `src/secret_prompt.py` terminal
  helper (Python standard library only). Keep echo disabled, restore terminal
  settings on handled interruptions, and never introduce an echoed fallback.
  `caur init` is interactive-only: reject `--yes`/`-y` in every position and
  require a terminal before external operations or mutations. Preserve maintenance
  `--yes` support and environment/descriptor secret-input precedence.
  Initialization defaults to repository name `caur-repo` and dedicated key
  generation unless `--signing-key` is supplied; preserve explicit names and
  `--generate-key` compatibility and their signing-option conflict checks.
  After plan confirmation, create the empty remote before PAT entry; do not
  generate signing keys or upload secrets until PAT validation succeeds.
  Keep Actions disabled until branch protection succeeds. Resume must verify
  immutable resource identity and preserve local edits and retained keys.
  Never persist credentials in checkpoints or automatically delete resources.
  Publication environment initialization sends only protected-branch policy;
  do not set `prevent_self_review` without required reviewers (GitHub HTTP 422).
  Defaults require strict `validate`, administrator enforcement, and no
  force pushes/deletion, but no mandatory PR approvals or publication reviewers.
  Optional self-approval gates leave self-review prevention disabled. Regression
  tests must model GitHub's reviewer validation and verify the approval policy
  before enabling Actions. The approval-policy document correction has no
  compatibility exception for earlier in-progress scaffolds; differing files must block resume.
  `tests/test_secret_prompt.py` exercises this helper with isolated pseudo-terminals.
  `tests/test_init.py` exercises initialization with fake GitHub/remote pushes and
  isolated GPG homes; build the CLI first or set `CAUR_TEST_BINARY` to the rebuilt
  binary. It requires Git and GnuPG and never accesses live GitHub.
- Validate immutable revisions, repository identity, fingerprints, artifact
  filenames, and regular-file status; reject unsafe symlinks and paths.
- Pages URL mismatch diagnostics must show both API `html_url` and configured
  `github.pages_url`, with explicit missing/invalid API values. Keep verification
  fail-closed. Standard or custom DNS Pages endpoints must use HTTPS; CLI
  verification compares host/path, normalizing API trailing slashes and treating
  API-only HTTP as informational. Never downgrade actual fetches to HTTP.
  Keep Rust/Python URL validation consistent; reject credentials, ports,
  query/fragment, encoded/traversal paths, IP literals and non-DNS hostnames.
  `upgrade --pages-url` proposes a verified URL/config/docs change on the same
  1.0.0→1.1.0 migration branch, never changes DNS/GitHub settings, and preserves
  unrelated configuration/comments. Do not broaden update-PAT scope for Pages
  API reads; CI retains trusted-config and signed HTTPS verification.
- Archive expansion must run inside disposable containers, using bounded,
  validated regular-file extraction, not host-side `extractall`. Reject links,
  special files, traversal and duplicate normalized paths. Do not recursively
  unpack nested application sources during onboarding discovery.
- Preserve required package/database signature verification. Never recommend
  disabling checks.
- Pin third-party GitHub Actions to immutable commit identifiers.
- Do not create GitHub resources, push commits, deploy Pages, install packages,
  or change host configuration merely to test an implementation without explicit
  authorization. Use isolated fixtures for local tests.
- Do not spawn subagents unless explicitly requested.

## Validation

Run the relevant checks before reporting completion:

```sh
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo +1.80.0 test --locked
cargo +1.80.0 build --release --locked
python3 -m unittest discover -s tests -v
```

Python tests require PyYAML; signing tests require GnuPG. Arch version comparison
uses host `vercmp` or disposable Docker containers.
`tests/test_archives.py` covers pattern unions, archive layouts and rejection
fixtures, discovery and update policy without live GitHub/Docker. Use an installed
Python with PyYAML (for example `/usr/bin/python3`) rather than installing host
dependencies merely to run checks.
`tests/test_docker.py::ArchIntegration.test_runner_uid_1001_can_cleanup_sticky_temp_directory`
is a fast, network-disabled identity/cleanup regression with no package downloads.
`test_remote_archive_install_requires_a_trusted_signature` uses an isolated
loopback-only Arch and Python HTTP-server container (images `archlinux:base` and
the digest-pinned Python 3.13 slim image) to check successful signed
installation and rejection of missing, invalid and untrusted signatures without
touching the host keyring.
The compatibility-preserving `host-builder-identity-hotfix` is a reviewed manual
backport for existing 1.1.0 automation; it does not change template/schema versions.
Updating the local CLI alone does not update a managed repository's stored
`.caur/automation.py` used by Actions.

For marketing-site or user-documentation changes, use Node.js **22.23.4+** and
npm in `website/`:

```sh
npm ci
npm run check
npm run build
npm test
```

Also build/test with `CAUR_WEBSITE_BASE=/caur/` to verify project-path hosting.
Use `npm run dev` for development and `npm run preview` for built-site preview.
Keep `website/package-lock.json` current; do not change the Rust dependency lock
for website work. Internal links must honor the configured base path. Supply
`CAUR_WEBSITE_URL` only for an actual authorized hosting identity; do not invent
an upstream domain or deploy merely to validate. Test CI builds both base paths
without deployment. The separate website publication workflow uses
`CAUR_WEBSITE_URL=https://caur.merlos.org` and `CAUR_WEBSITE_BASE=/`, deploys only
from `merlos/caur`'s `main`, and skips superseded commits. Keep deployment token
permissions out of build and pull-request jobs. Configure the custom domain
`caur.merlos.org` through Pages settings, not a CNAME file for Actions deployments;
leave the account-level `merlos.org` site unchanged. Website guides should distinguish
maintaining packages from developing/packaging caur itself, preserve security policy, and disclose current
implementation/acceptance gaps.

For changes to isolation, package builds, or repository database generation:

```sh
CAUR_TEST_DOCKER=1 python3 -m unittest discover -s tests -p test_docker.py -v
```

The Docker test downloads Arch dependencies and can take several minutes.
It has passed for isolated metadata generation, clean package builds, and
database creation; that does not prove live GitHub/Pages acceptance criteria.

Generate release artifacts with `python3 packaging/release.py --output PATH`,
using a new output directory. Supply `--github-repository owner/project` only
when the real public upstream identity has been explicitly provided.
Python release tooling requires Python 3.11+ (`tomllib`). `--tag vX.Y.Z`
validates equality with the stable Cargo package version. Release output includes
both archives and `SHA256SUMS`; keep the Arch bundle definition at `PKGBUILD`
across versions. No generated template/schema changes or migration are involved.
Validate a release with `python3 packaging/validate_release.py
--github-repository merlos/caur --tag vX.Y.Z --output NEW_PATH`; this requires
Docker/PyYAML, downloads Arch/Rust dependencies, and never publishes or installs
packages on the host. Run `python3 -m unittest discover -s tests -p test_release.py -v`
for isolated tests without Docker/network or executing a PKGBUILD on the host.

Report which checks passed, failed, were skipped, or remain pending. Distinguish
local validation from live GitHub setup, publication, rollback, and consumer
installation tests. Do not claim the full specification is complete while known
gaps or acceptance checks remain.
