# caur

`caur` is a Rust CLI for creating and maintaining signed custom Arch Linux
binary repositories on GitHub Pages. It imports reviewed package definitions,
automates builds and updates with GitHub Actions, signs repository artifacts,
and publishes a pacman-compatible catalog.

This is not an AUR publisher. People who use a repository created with `caur`
install packages through `pacman`, `yay`, or `paru`; they do not need the CLI.

- [Website](https://merlos.org/caur/)
- [User documentation](https://merlos.org/caur/docs/)
- [Authoritative specification](specs/spec.md)

## Quick start

On an Arch Linux maintainer machine, install `caur` and its runtime
prerequisites, authenticate the GitHub CLI with `gh auth login`, and run:

```sh
caur init
cd caur-repo
caur package add github-user/project-repo
```

`caur init` interactively creates the managed GitHub repository and signing
configuration. `caur package add` creates a reviewable pull request; inspect its
package definition and CI results before merging.

For installation, prerequisites, security setup, package maintenance,
publication, consumer configuration, and recovery, use the
[caur documentation](https://merlos.org/caur/docs/).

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

#### Cargo binary shadows the Arch package

If pacman reports that `caur` is current (f.i. 0.4.1) but `caur --version` reports an older
release (f.i. 0.3.0), a Cargo-installed binary in `~/.cargo/bin` may precede `/usr/bin` in
your `PATH`. Check which binaries your shell finds:

```sh
type -a caur
caur --version
/usr/bin/caur --version
```

`caur upgrade` updates a managed repository's templates, not the CLI itself.
An older CLI can therefore report that its embedded template is current even
when the newer Arch package supports a newer template.

To use the Arch package, remove the Cargo-installed copy and refresh your

```sh
cargo uninstall caur
hash -r
caur --version
```

Alternatively, keep both installations and run `/usr/bin/caur upgrade`
explicitly from the managed repository.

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
<https://merlos.org/caur/>. Local checks do not deploy or verify live GitHub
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
`ruby:2.7` containers on an isolated loopback network.

The following acceptance work remains incomplete or environment-dependent:

- Live GitHub repository creation, PAT permissions, protected environments,
  automatic PR creation, migration PRs, and Pages rollback need authorized
  end-to-end verification.
- Public HTTPS consumer installation has not repeated the complete local
  artifact smoke test against the deployed endpoint.
- Live Git and Docker progress output has not been acceptance-tested; isolated
  pseudo-terminal tests cover its formatting, sanitization, and cancellation.
- The latest full Docker-suite rerun timed out after archive/network checks, so
  prior passing integration results are not a complete validation of the current
  tree.
- Pending requests that touch the same generated files are deliberately blocked;
  there is no automatic request-resume command.
- `refresh` reports its workflow-dispatch URL but does not wait for or report a
  resulting pull request.
- Existing initialized repositories need manual protection-setting changes when
  defaults evolve, and arbitrary template edits have no standalone regeneration
  command.
- Unsupported or computed PKGBUILDs remain rejected. Build-network controls are
  container-wide stage policies, not a hostile-recipe sandbox or source allowlist.
- Automated failure-tracking issues and credential-expiry notifications are not
  implemented.

See [Security and current limitations](https://merlos.org/caur/docs/reference/status/)
for the maintained user-facing status.

## License

caur is available under the [MIT License](LICENSE).
