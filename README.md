# caur

`caur` is a command-line tool that builds Arch Linux packages and publishes them
to a signed pacman repository on GitHub Pages. Add packages from GitHub, review
update pull requests, and let GitHub Actions build, sign, and publish.

This is not an AUR publisher. People who use a repository created with `caur`
install packages through `pacman`, `yay`, or `paru`; they do not need the CLI.

- [Website](https://caur.merlos.org/)
- [User documentation](https://caur.merlos.org/docs/)
- [Authoritative specification](specs/spec.md)

## Quick start

On **Arch Linux x86_64**, install caur from
[caur-repo.merlos.org](https://caur-repo.merlos.org)—a repository built with caur
itself. Download and review its setup script:

```sh
curl --fail --silent --show-error --location \
  --output caur-setup.sh \
  https://caur-repo.merlos.org/setup.sh
less caur-setup.sh
```

Obtain the full signing fingerprint through a separate maintainer-controlled
channel before trusting the key. Run the script, compare the full fingerprint
when prompted, and stop on a mismatch:

```sh
bash caur-setup.sh
sudo pacman -Syu caur-repo/caur
```

The script configures signing-key trust and the pacman repository.
[Manual setup](https://caur-repo.merlos.org/#manual-setup) explains the steps.
Then [prepare the runtime prerequisites](https://caur.merlos.org/docs/start/install/#runtime-tools)
and run:

```sh
gh auth login
caur doctor
caur init
cd caur-repo
caur package add github-user/project-repo
```

`caur init` interactively creates the managed GitHub repository and signing
configuration. `caur package add` creates a reviewable pull request; inspect its
package definition and CI results before merging.

Follow [Get started](https://caur.merlos.org/docs/start/get-started/) for the complete
walkthrough, including security checks and confirming publication.
Alternatives: [install from source](https://caur.merlos.org/docs/start/source/#install-from-a-source-checkout)
or [download and build an Arch release source bundle](https://caur.merlos.org/docs/start/source/#build-from-a-release-archive).
GitHub release bundles are source archives, not prebuilt pacman packages.
Need a recipe for your application? See
[Create a caur-compatible package](https://caur.merlos.org/docs/packages/create/)
and the optional [package-writing prompt and skill](https://caur.merlos.org/docs/packages/ai/).
Use `caur package check github-user/project-repo --build` (or
`caur package check --directory packaging --build`) to check a definition without
importing or creating a PR. See the
[compatible-release workflow examples](https://caur.merlos.org/docs/packages/releases/)
for publishing an application's Arch source bundle.

## Develop caur

The rest of this README is for contributors working on **caur itself**. Run the
commands from this source checkout, not from a managed package repository.

### Download the source

Prerequisites:

- Git
- Rust and Cargo, with the Rust 1.80 toolchain
- Python 3 with PyYAML
- GnuPG
- Arch's `vercmp`, or Docker for its disposable fallback

Clone the repository:

```sh
git clone https://github.com/merlos/caur.git
cd caur
```

Read [`specs/spec.md`](specs/spec.md) before changing behavior. It defines the
commands, schemas, security policy, template compatibility, and acceptance
criteria.

### Build and install

Build the release binary with the locked dependency graph:

```sh
cargo +1.80.0 build --release --locked
./target/release/caur --help
```

Install it in Cargo's binary directory:

```sh
cargo +1.80.0 install --path . --locked
caur doctor
```

Rust embeds `templates/` and Python helpers at compile time. Rebuild after
changing either one; an installed binary does not read those files from the
checkout.

For a stable release, bump the version from the repository root with exactly
one increment option:

```sh
scripts/bump.sh -x     # 1.2.3 -> 2.0.0
scripts/bump.sh -xy    # 1.2.3 -> 1.3.0
scripts/bump.sh -xyz   # 1.2.3 -> 1.2.4
```

`Cargo.toml` is the authoritative CLI version. The script synchronizes caur's
entry in `Cargo.lock`; it does not commit, tag, push, or publish a release.

If a Cargo-installed binary shadows the Arch package, see
[version/PATH troubleshooting](https://caur.merlos.org/docs/operations/recover/#the-wrong-caur-version-runs).
`caur upgrade` updates managed-repository templates, not the CLI;
[update the CLI](https://caur.merlos.org/docs/start/install/#update-the-cli)
using your installation method.

### Test

Run the standard contributor checks:

```sh
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo +1.80.0 test --locked
cargo +1.80.0 build --release --locked
python3 -m unittest discover -s tests -v
```

Python tests require PyYAML, signing tests require GnuPG, and some version tests
need `vercmp` or Docker. Changes to package isolation, package builds, or
repository database generation also require the opt-in Docker suite:

```sh
CAUR_TEST_DOCKER=1 python3 -m unittest discover -s tests -p test_docker.py -v
```

The Docker suite downloads Arch dependencies and can take several minutes. Do
not execute imported PKGBUILDs on the host or expose host secrets, the home
directory, or the Docker socket to untrusted builds.

See [Build and test the CLI](website/src/content/docs/docs/development/build.md)
for more context.

### Build and install the Arch package

To test caur's own installable Arch package, use a new output directory:

```sh
python3 packaging/release.py --output dist/local-release
cd dist/local-release
makepkg -si
```

The release generator refuses to overwrite an existing directory. It creates a
vendored source archive, `PKGBUILD`, `.SRCINFO`, an Arch source bundle, and
`SHA256SUMS`. Use `makepkg -s` instead when you want to build without installing.

For public release generation, reproducibility validation, tagging, and the
automated release workflow, follow
[Package and release caur](website/src/content/docs/docs/development/package.md).

## Work on the marketing website and documentation

[`website/`](website/) is an Astro marketing site at `/` and Starlight user
documentation at `/docs/`. It is separate from the package catalog generated in
managed repositories.

Use Node.js 22.23.4 or newer and npm:

```sh
cd website
npm ci
npm run dev
```

Before submitting website or documentation changes, run:

```sh
npm run check
npm run build
npm test
```

Also verify project-path hosting:

```sh
CAUR_WEBSITE_BASE=/caur/ npm run build
CAUR_WEBSITE_BASE=/caur/ npm test
```

Use `npm run preview` to inspect the built site. Content lives in
`website/src/content/docs/docs/`, navigation in `website/astro.config.mjs`, and
the marketing page in `website/src/pages/index.astro`.

The website workflow publishes `merlos/caur`'s `main` branch to
<https://caur.merlos.org/>. Local checks do not deploy or verify live GitHub
Pages settings. Follow [Work on this website](website/src/content/docs/docs/development/website.md)
for content conventions, production configuration, and deployment setup.

## Project layout

| Path | Purpose |
| --- | --- |
| `src/` | Rust CLI, validation, GitHub operations, signing, and scaffold generation |
| `templates/` | Embedded automation, workflows, generated docs, and catalog assets |
| `tests/` | Rust-adjacent Python regressions, signing tests, and Docker integration tests |
| `packaging/` | Reproducible source and Arch package release tooling |
| `website/` | Product marketing site and task-oriented user/developer documentation |
| `specs/spec.md` | Authoritative product and security specification |

## Contribute

Keep implementation, tests, the specification, and affected documentation in
sync. Generated-output changes require an explicit template-version and
migration decision. Never weaken security checks or overwrite unrelated local
work to make a change pass.

When reporting results, distinguish checks that passed, failed, were skipped,
or remain pending. Local tests do not prove live GitHub setup, publication,
rollback, or consumer installation.

## Verification status and limitations

Local tests cover schemas, templates, mocked automation, GnuPG signing, hidden
secret prompts, initialization with fake GitHub operations, request worktrees,
and migration transformations. Catalog layout tests also use Chromium when it is
available. Opt-in Docker tests cover isolated Arch metadata, builds, network-stage
policy, archive handling, repository databases, and signature enforcement for
remote archive installs. The archive-install test uses `archlinux:base` and
a digest-pinned Python 3.13 slim HTTP-server container on an isolated loopback
network.

The following acceptance work remains incomplete or environment-dependent:

- Template 2.9.0 adds native x86_64/aarch64 builds, separate signed databases
  and per-architecture retention. ARM uses a digest-pinned third-party Arch Linux
  ARM image. Native ARM CI/build/installation and real Raspberry Pi or Apple
  Silicon Linux compatibility remain unverified; mocked tests and x86_64 Docker
  checks do not establish them. Existing repositories need the reviewed upgrade
  PR; updating this CLI does not publish ARM binaries or change a live catalog.
- CLI 0.7.1 initializes the ARM container's pacman keyring before and after its
  system upgrade without weakening signatures. Native ARM PR #21 confirmed that
  initialization alone did not repair post-upgrade dependency verification.
  CLI 0.7.2 also stops container-local GnuPG daemons before initialization;
  PR #23 subsequently passed ARM dependency installation and compilation, but
  artifact validation failed because ARM defaults to `.pkg.tar.xz`.
  The clean-build configuration now explicitly selects `.pkg.tar.zst`; its
  synthetic regression passes do not replace a native ARM CI rerun.
  Rejected SHA-1 key certifications in that log remain a separate diagnostic clue,
  not permission to weaken cryptographic policy. Template 2.9.0
  is unchanged: already-upgraded repositories need a reviewed automation backport;
  unmerged upgrade PRs can be closed and regenerated with the rebuilt 0.7.2 CLI.
- Live GitHub repository creation, PAT permissions, protected environments,
  automatic PR creation, migration PRs, and Pages rollback need authorized
  end-to-end verification.
- Public HTTPS consumer installation has not repeated the complete local
  artifact smoke test against the deployed endpoint.
- Live Git and Docker progress output has not been acceptance-tested; isolated
  pseudo-terminal tests cover its formatting, sanitization, and cancellation.
- The x86_64 Docker suite passed isolated metadata/clean-build/database generation,
  archive handling, network-stage policies, UID-1001 cleanup, signed remote archive
  installation, and the local package-check fixture. These checks do not establish
  native ARM64 builds, target-device compatibility, or live GitHub publication.
- Pending requests that touch the same generated files are deliberately blocked;
  there is no automatic request-resume command.
- `refresh` reports its workflow-dispatch URL but does not wait for or report a
  resulting pull request.
- `package check` tests metadata/source integrity and optionally an isolated
  build; it does not guarantee future-release compatibility, signing, live
  publication, or consumer installation. Fake-tool regressions and a targeted
  local Docker fixture passed; public GitHub source checks and the portable
  release workflow still need authorized acceptance testing.
  The release helper example intentionally supports only one source
  archive and one SHA-256 array; complex projects must adapt it.
- Existing initialized repositories need manual protection-setting changes when
  defaults evolve, and arbitrary template edits have no standalone regeneration
  command.
- Unsupported or computed PKGBUILDs remain rejected. Build-network controls are
  container-wide stage policies, not a hostile-recipe sandbox or source allowlist.
- Automated failure-tracking issues and credential-expiry notifications are not
  implemented.

See [Security and current limitations](https://caur.merlos.org/docs/reference/status/)
for the maintained user-facing status.

## License

caur is available under the [MIT License](LICENSE).
