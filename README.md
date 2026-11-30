# caur

A Rust CLI for maintaining signed custom Arch Linux binary repositories on
GitHub Pages. The design is in [`specs/spec.md`](specs/spec.md).

## Which repository are we talking about?

- **caur itself** is the CLI in this source checkout. Building or packaging
  caur produces the tool you install on your maintainer machine.
- **Your managed repository** is the GitHub project created by `caur init`.
  It contains your package definitions, workflows, and signing configuration.
- **Your published repository** is the signed binary repository and package
  catalog served through GitHub Pages. Consumers use pacman, yay, or paru;
  they do not need caur.

This is not AUR publication. caur creates standard pacman-compatible binary
repositories.

## Install caur

Use a trusted signed caur package if one is provided by your maintainer, or
[build the CLI from source](#developing-caur-itself). Do not assume it is
available in the official Arch repositories or the AUR.

On your Arch maintainer machine, install the runtime tools:

```sh
sudo pacman -S --needed git github-cli gnupg docker python python-yaml \
  pacman base-devel devtools pacman-contrib libarchive
```

A running Docker engine must be available to your account. Imported PKGBUILDs
are inspected and built in isolated Arch environments, never sourced on your
host.

## Usage: manage your package repository

Generate a dedicated signing key and use the account authenticated with `gh`.
Initialization prompts for your email, a fine-grained update PAT, and a signing
passphrase (entered twice for a new key). Secret input is hidden.

```sh
gh auth login
caur init my-repo --generate-key

cd my-repo
caur package add owner/project
caur validate --build
```

The source `owner/project` must be a public GitHub repository containing a
supported PKGBUILD. After importing, review the diff and build logs, commit
the reviewed files on a branch, and open a pull request. Publication happens
after review and merge—not immediately when you run `package add`.

Initialization creates resources and commits/pushes the scaffold after
confirmation. Other maintenance commands do not commit or push for you.

Initialization always requires a terminal and explicit confirmation; it rejects
`--yes` / `-y`, including before `init`. You may supply your confirmed maintainer
email with `--email confirmed@example.com` instead of entering it at the prompt.

### Credentials

Authenticate with `gh auth login` before initialization. Create an update PAT at
https://github.com/settings/personal-access-tokens/new, scoped only to the managed
repository with Contents and Pull requests read/write. `caur init` securely asks
for the PAT and passphrase and asks you to confirm the PAT scope.

To supply credentials without secret prompts during interactive setup, use:

| Input | Purpose |
|---|---|
| `CAUR_SIGNING_PASSPHRASE` | Nonempty passphrase to protect the generated signing key, or unlock an existing key |
| `CAUR_UPDATE_TOKEN` | Fine-grained PAT, scoped only to the managed repository, with Contents and Pull requests read/write |
| `CAUR_SIGNING_PASSPHRASE_FD`, `CAUR_UPDATE_TOKEN_FD` | Alternatives to the corresponding environment variables: numeric inherited descriptors; 0 reads stdin |
| `CAUR_TOKEN_SCOPE_CONFIRMED=owner/repository` | Optional human attestation after reviewing PAT scope; not a secret |

Environment values take precedence over descriptors. Secret values must be
nonempty single-line strings without NUL characters. Initialization still
requires terminal stdin; piping credentials into `caur init` is unsupported.

Create the PAT at https://github.com/settings/personal-access-tokens/new.
GitHub may require the repository to exist before you can select it for the PAT;
if initialization reports incomplete setup, follow the recovery instructions in
[`templates/maintainers.md`](templates/maintainers.md). Do not broaden the token
to all repositories.

### Optional owner and existing signing key

The owner defaults to the user authenticated with `gh`. Use `--owner my-org`
only to select an organization or another owner. If supplied,
`CAUR_TOKEN_SCOPE_CONFIRMED=my-org/my-repo` must match.

Alternatively, use an existing private signing key in your local GnuPG keyring
instead of generating one, with the same secret inputs:

```sh
caur init my-repo \
  --signing-key FULL_FINGERPRINT --expected-fingerprint FULL_FINGERPRINT
```

`--yes` is available for maintenance, not initialization. It suppresses
confirmations, not validation. An optional `--expected-fingerprint` must match
`--signing-key`; it never bypasses confirmation.
The unpredictable new fingerprint is printed, not accepted as a predetermined
input. The generated certification primary key and signing subkey expire in
two years. Private keys and revocation certificates remain outside managed Git
repositories.

During initialization, `caur` exports the private signing key and configures
these protected GitHub environment secrets; you do not need to supply
`CAUR_SIGNING_KEY` before running the CLI:

| GitHub environment | Required secrets |
|---|---|
| `publication` | `CAUR_SIGNING_KEY` (armored private key), `CAUR_SIGNING_PASSPHRASE` |
| `update-automation` | `CAUR_UPDATE_TOKEN` |

Never pass secrets as CLI arguments or store them in repository files. Scope
attestation is necessary because GitHub has no complete PAT introspection API;
actual repository access is also probed. A new repository may need to exist
before GitHub allows selecting it in a PAT: initialization reports incomplete
setup with recovery instructions rather than requesting broader scope. No
browser automation or GitHub password is used.

## Common maintainer tasks

Run these from the root of **your managed repository**, not this source checkout:

| Task | Command | Guide |
|---|---|---|
| Add a package definition | `caur package add owner/project` | [Add packages](website/src/content/docs/docs/packages/add.md) |
| Validate definitions and build packages | `caur validate --build` | [Validate and publish](website/src/content/docs/docs/packages/publish.md) |
| Check for newer releases | `caur refresh [example]` | [Update packages](website/src/content/docs/docs/packages/update.md) |
| Stop updates but keep published binaries | `caur package remove example` | [Disable or purge](website/src/content/docs/docs/packages/remove.md) |
| Exclude all versions from the next publication | `caur package remove example --purge` | [Disable or purge](website/src/content/docs/docs/packages/remove.md) |
| Check template compatibility | `caur upgrade` | [Upgrade templates](website/src/content/docs/docs/operations/upgrade.md) |

For unattended purge, also pass `--yes --confirm-purge example`.

See the [task-oriented documentation](website/src/content/docs/docs/index.md)
for [GitHub security setup](website/src/content/docs/docs/start/secure.md),
[consumer installation](website/src/content/docs/docs/operations/consumers.md),
[credential rotation](website/src/content/docs/docs/operations/credentials.md),
and [failure recovery](website/src/content/docs/docs/operations/recover.md).
Each generated repository also has its own `docs/maintainers.md`.

## How your generated automation works

`caur init` writes GitHub Actions workflows into **your managed repository**.
These build and publish your packages; they are separate from the tests used
to develop caur itself.

1. **Validate changes.** Pull requests check definitions and metadata in isolated
   Arch environments. Source/dependency retrieval has network access; the
   packaging phase runs offline. PR builds receive no signing or update secrets.
2. **Prepare updates for review.** Scheduled runs or `caur refresh` check stable
   GitHub Releases. Arch's `vercmp` determines whether a version is newer.
   For supported literal-version definitions, automation updates the version,
   refreshes checksums, regenerates metadata, and performs a clean build.
   A separate trusted job uses the scoped PAT to open a PR without executing
   those definitions.
3. **Publish reviewed packages.** A protected default-branch change triggers
   isolated builds, then protected signing of packages and repository databases.
   Prior published files are verified before reuse. By default, the two newest
   versions of each package are retained. A complete catalog and repository
   artifact is consumer-tested before deployment to Pages.
4. **Verify deployment.** The workflow checks deployed HTTPS bytes and
   signatures. If that fails, it attempts to restore a verified predecessor
   and still reports failure. Rollback depends on Pages availability; the first
   deployment has no predecessor.

Third-party Actions are pinned to immutable commits. Verify branch protection
and environment reviewers before publishing; generated configuration is not a
substitute for checking the actual GitHub settings.

`upgrade` concerns generated repository **templates**, not installing a newer
caur executable. Template 1.0.0 is currently the initial version: upgrading it
is a no-op, and unshipped migration paths fail without changing files.

## Verification status and limitations

Local Rust/Python tests cover schemas, parsers, templates, mocked automation,
real GnuPG signing, and hidden terminal prompts. Opt-in Docker tests cover
isolated Arch metadata, clean builds, and repository database creation.
These checks do **not** establish that live GitHub creation, PAT permissions,
protected environments, Pages rollback, and public consumer installation work
end to end. Those acceptance checks still need a dedicated GitHub test account
and disposable consumer machine. No historical template migration is claimed.

The initial implementation conservatively rejects unsupported release patterns
and computed PKGBUILDs. Release versions must also have monotonic publication
timestamps; conflicting data is a failure, not “no update.” Container isolation
requires a trusted Docker daemon and disposable runners. Build source retrieval
has network access; packaging runs offline. This does not yet enforce a source-
URL allowlist during retrieval. The consumer smoke test uses loopback HTTP for
the assembled artifact and separately verifies deployed HTTPS bytes/signatures;
it does not yet repeat the full installation against the public HTTPS endpoint.
Update errors remain in searchable workflow logs; automatic deduplicated failure
tracking issues and credential-expiry notifications are not implemented.
There is also no standalone configuration/documentation regeneration command;
arbitrary template edits need coordinated regeneration and review. See
[security and current limitations](website/src/content/docs/docs/reference/status.md).

## Developing caur itself

The following commands are for this **caur source checkout**, not for normal
maintenance of your package repository. Rust 1.80 or newer is required.

```sh
cargo +1.80.0 build --release --locked
./target/release/caur --help
```

The executable is `target/release/caur`; use its absolute path or put it on
your `PATH`. Rebuild after changing embedded templates or Python helpers.

Developer checks:

```sh
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo +1.80.0 test --locked
cargo +1.80.0 build --release --locked
python3 -m unittest discover -s tests -v
```

See the [developer guide](website/src/content/docs/docs/development/build.md)
for prerequisites and opt-in Docker integration tests.

### Build an Arch package for caur itself

This produces an installable package containing the **caur CLI**. It does
not add an application to your managed repository; use `caur package add`
for that task.

From this checkout on Arch, choose a **new output directory**:

```sh
python3 packaging/release.py --output dist/local-release
cd dist/local-release
makepkg -s
```

The script refuses to overwrite an existing output directory. If that path
exists, choose another. It generates:

- `caur-1.0.0.tar.gz`: the CLI source, embedded templates, and locked Rust
  dependencies, allowing offline Cargo compilation.
- `PKGBUILD`: Arch build/install instructions containing the archive's actual
  SHA-256 checksum.
- `.SRCINFO`: package metadata derived from the generated PKGBUILD.

`makepkg -s` builds the package and installs missing build dependencies if needed,
but does **not** install caur. Use `makepkg -si` if you intentionally want to
build and install it. Archive generation and installing Arch dependencies can
need network access even though Cargo compilation uses vendored dependencies.

### Prepare a public caur release

Supply your real GitHub source repository and another fresh output path:

```sh
python3 packaging/release.py \
  --github-repository YOUR_ACCOUNT/caur \
  --output dist/public-release
```

The generated PKGBUILD now downloads the archive from that repository's matching
GitHub Release instead of using a local file. The version comes from `Cargo.toml`.
The script generates files only—it does not upload, commit, push, or publish.

After review, upload the **exact generated archive** to the matching `v1.0.0`
release and commit `PKGBUILD` and `.SRCINFO` to that public source repository.
The archive bytes must match the checksum recorded in the PKGBUILD.

Then, from a **managed repository**, `caur package add YOUR_ACCOUNT/caur` can
import caur like any other supported package. There is no special self-hosting
mechanism. Without an explicit GitHub identity, the generator creates a local
package definition; it never guesses an upstream repository.

See [Package and release caur](website/src/content/docs/docs/development/package.md)
for the full procedure.

## Marketing website and user documentation

[`website/`](website/README.md) contains the Astro marketing page and Starlight
task guides. This is the website **for caur**, not the generated package catalog
for your managed repository.

With Node.js 22.23.4+ and npm:

```sh
cd website
npm ci
npm run dev
```

Open the local address Astro prints: `/` is the marketing page and `/docs/`
contains the maintainer guides. Run `npm run check`, `npm run build`, and
`npm test` to validate the static site and internal links.

[`.github/workflows/website.yml`](.github/workflows/website.yml) automatically
builds, validates, and publishes website changes on `merlos/caur`'s `main`
branch to **https://merlos.org/caur/**. It can also be run manually from the
Actions tab on `main`. Pull requests run test CI without deployment.

Before the first publication, select **GitHub Actions** under the repository's
**Settings → Pages → Build and deployment → Source**, and restrict the
`github-pages` environment to `main`. The `merlos.org` custom domain belongs
to the account-level Pages site; do not set a project-level CNAME or replace
that site's content. See [website setup](website/README.md).
Local validation does not verify live Pages configuration or publication;
those checks remain pending until an authorized workflow run.
