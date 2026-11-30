mod config;
mod doctor;
mod github;
mod package;
mod signing;
mod templates;

use anyhow::{bail, Context, Result};
use clap::{CommandFactory, FromArgMatches, Parser, Subcommand};
use std::{
    fs,
    io::{self, Write},
    path::Path,
    process::{Command, Stdio},
};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
pub const TEMPLATE: &str = "1.0.0";
pub const AUTOMATION: &str = include_str!("../templates/automation.py");

#[derive(Parser)]
#[command(
    version,
    about = "Create and maintain signed Arch repositories on GitHub Pages"
)]
struct Cli {
    /// Skip maintenance confirmations; not supported by init.
    #[arg(short, long, global = true)]
    yes: bool,
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Check host runtime prerequisites without installing or changing anything.
    Doctor,
    /// Create a public repository interactively; requires terminal confirmation.
    Init {
        /// GitHub repository and local directory name.
        #[arg(default_value = "caur-repo")]
        repository_name: String,
        /// GitHub owner; defaults to the account authenticated with gh.
        #[arg(long)]
        owner: Option<String>,
        /// Full existing signing-key fingerprint (not a secret).
        #[arg(long, conflicts_with = "generate_key")]
        signing_key: Option<String>,
        /// Generate a dedicated signing key (default unless --signing-key is supplied).
        #[arg(long)]
        generate_key: bool,
        /// Confirmed email; prompted if omitted when generating a key.
        #[arg(long)]
        email: Option<String>,
        /// Optional expected full fingerprint; must match the existing signing key.
        #[arg(long)]
        expected_fingerprint: Option<String>,
    },
    Package {
        #[command(subcommand)]
        command: PackageCommands,
    },
    Refresh {
        package_name: Option<String>,
    },
    Upgrade {
        #[arg(long)]
        to: Option<String>,
    },
    /// Validate local schemas, supported PKGBUILDs, and generated documentation.
    Validate {
        /// Also regenerate metadata and perform clean, isolated builds.
        #[arg(long)]
        build: bool,
    },
}

#[derive(Subcommand)]
enum PackageCommands {
    Add {
        github_repository: String,
        /// Select a relative PKGBUILD path when the source contains multiple candidates.
        #[arg(long)]
        pkgbuild: Option<String>,
    },
    Remove {
        package_name: String,
        #[arg(long)]
        purge: bool,
        /// Required with --purge --yes; must exactly match the package name.
        #[arg(long)]
        confirm_purge: Option<String>,
    },
}

fn main() {
    if let Err(error) = run() {
        eprintln!("caur: {error:#}");
        std::process::exit(1);
    }
}

fn run() -> Result<()> {
    let cli = parse_cli();
    cli.validate()?;
    match cli.command {
        Commands::Doctor => doctor::run(),
        Commands::Init {
            repository_name,
            owner,
            signing_key,
            generate_key: _,
            email,
            expected_fingerprint,
        } => init(
            &repository_name,
            owner,
            signing_key,
            email,
            expected_fingerprint,
        ),
        Commands::Package { command } => {
            let repo = config::Managed::load()?;
            match command {
                PackageCommands::Add {
                    github_repository,
                    pkgbuild,
                } => package::add(&repo, &github_repository, pkgbuild.as_deref(), cli.yes),
                PackageCommands::Remove {
                    package_name,
                    purge,
                    confirm_purge,
                } => package::remove(
                    &repo,
                    &package_name,
                    purge,
                    confirm_purge.as_deref(),
                    cli.yes,
                ),
            }
        }
        Commands::Refresh { package_name } => {
            let repo = config::Managed::load()?;
            if let Some(name) = &package_name {
                let entry = repo
                    .packages
                    .iter()
                    .find(|p| &p.name == name)
                    .context("unknown package; use a name from packages/*/package.yaml")?;
                if !entry.enabled {
                    bail!("package {name} is disabled; enable it before refreshing");
                }
            }
            github::verify(&repo.config)?;
            confirm(
                &format!(
                    "Dispatch check-updates.yml for {}.",
                    package_name.as_deref().unwrap_or("all enabled packages")
                ),
                cli.yes,
            )?;
            let target = repo.config.slug();
            let mut args = vec![
                "workflow",
                "run",
                "check-updates.yml",
                "--repo",
                &target,
                "--ref",
                &repo.config.github.default_branch,
            ];
            let field = format!("package={}", package_name.unwrap_or_default());
            args.extend(["-f", &field]);
            let output = command("gh", &args)?;
            let pattern = regex::Regex::new(&format!(
                r"https://github\.com/{}/actions/runs/[0-9]+",
                regex::escape(&target)
            ))?;
            if let Some(url) = pattern.find(&output) {
                println!("Update workflow: {}", url.as_str());
                return Ok(());
            }
            bail!("dispatch accepted, but gh did not return its run URL. Update GitHub CLI to a version supporting workflow-dispatch run details, or inspect gh run list --repo {target} --workflow check-updates.yml; caur will not guess a concurrent run's URL");
        }
        Commands::Upgrade { to } => {
            let repo = config::Managed::load_for_upgrade()?;
            let target = to.unwrap_or_else(|| TEMPLATE.to_owned());
            let target_version = semver::Version::parse(&target)?;
            let current = semver::Version::parse(&repo.metadata.template_version)?;
            if target_version < current {
                bail!("downgrades have no tested reverse migration");
            }
            if target != TEMPLATE {
                bail!("template {target} is not included in this CLI; install a CLI providing that migration");
            }
            if current == target_version {
                println!("Template {target} is current; no changes or pull request needed.");
                return Ok(());
            }
            bail!("no tested migration from {current} to {target}; use an intermediate CLI or a documented manual migration; no files changed");
        }
        Commands::Validate { build } => {
            let repo = config::Managed::load()?;
            dependencies(&["python3", "docker"])?;
            let args = if build {
                vec!["validate", "--build"]
            } else {
                vec!["validate"]
            };
            automation(&args, &repo.root)?;
            println!("Repository validation passed.");
            Ok(())
        }
    }
}

fn cli_command() -> clap::Command {
    let command = Cli::command();
    let yes = command
        .get_arguments()
        .find(|arg| arg.get_id() == "yes")
        .expect("global yes argument")
        .clone()
        .hide(true);
    command.mut_subcommand("init", |init| init.arg(yes))
}

fn parse_cli() -> Cli {
    let matches = cli_command().get_matches();
    Cli::from_arg_matches(&matches).unwrap_or_else(|error| error.exit())
}

impl Cli {
    fn validate(&self) -> Result<()> {
        if matches!(self.command, Commands::Init { .. }) && self.yes {
            bail!("caur init does not support --yes or -y; run it interactively from a terminal");
        }
        Ok(())
    }
}

fn init(
    name: &str,
    owner: Option<String>,
    key: Option<String>,
    email: Option<String>,
    expected: Option<String>,
) -> Result<()> {
    if !std::io::IsTerminal::is_terminal(&io::stdin()) {
        bail!("caur init requires an interactive terminal; run it from a terminal to review and confirm repository creation");
    }
    config::validate_repo_name(name)?;
    dependencies(&["git", "gh", "gpg", "docker", "python3", "vercmp", "makepkg"])?;
    github::auth()?;
    let owner = match owner {
        Some(owner) => owner,
        None => github::api("user")?["login"]
            .as_str()
            .context("GitHub user has no login")?
            .to_owned(),
    };
    config::validate_owner(&owner)?;
    let target = std::env::current_dir()?.join(name);
    if target
        .symlink_metadata()
        .is_ok_and(|m| m.file_type().is_symlink())
    {
        bail!("target directory must not be a symbolic link");
    }
    if target.exists() && (!target.is_dir() || fs::read_dir(&target)?.next().is_some()) {
        bail!(
            "{} is not an empty directory; choose another repository name",
            target.display()
        );
    }
    github::ensure_absent(&format!("{owner}/{name}"))?;
    let generate = key.is_none();
    let secrets = signing::Inputs::read(key, email, expected)?;
    // Permission checks happen before local files, signing keys, or remote resources are created.
    github::validate_automation_token(&secrets.token, &owner, name)?;
    confirm(&format!("Create {} and public GitHub repository {owner}/{name}; {};\nconfigure protected publication environment, secrets, branch review and Pages; commit and push the initial scaffold.\nUpdate schedule: 17 4 * * *; architecture: x86_64; retention: 2 versions; warning budget: 1 GiB.",
        target.display(), if generate { "generate a passphrase-protected two-year Ed25519 key" } else { "export the confirmed existing signing key" }), false)?;
    let mut remote_created = false;
    let mut key_location = None;
    let result = (|| -> Result<()> {
        let signing = secrets.prepare(name)?;
        key_location = Some(signing.location.clone());
        fs::create_dir_all(&target)?;
        command_at("git", &["init", "-b", "main"], &target)?;
        let repo = config::Repository::new(&owner, name, &signing.fingerprint);
        templates::scaffold(&target, &repo, &signing.public_key)?;
        command_at(
            "gh",
            &[
                "repo",
                "create",
                &repo.slug(),
                "--public",
                "--description",
                "Signed custom Arch Linux package repository",
                "--source",
                ".",
                "--remote",
                "origin",
            ],
            &target,
        )?;
        remote_created = true;
        github::configure(&repo, &signing, &secrets)?;
        command_at("git", &["add", "."], &target)?;
        command_at(
            "git",
            &["commit", "-m", "Initialize caur repository"],
            &target,
        )?;
        command_at("git", &["push", "-u", "origin", "main"], &target)?;
        github::protect_branch(&repo)?;
        println!("Repository: https://github.com/{}\nPages: {}\nFingerprint: {}\nPrivate key: {}\nSecrets: CAUR_SIGNING_KEY, CAUR_SIGNING_PASSPHRASE (publication environment), CAUR_UPDATE_TOKEN (update-automation environment)\nNext: review docs/maintainers.md, confirm environment reviewers, and run caur package add owner/project.",
            repo.slug(), repo.github.pages_url, signing.fingerprint, signing.location);
        Ok(())
    })();
    if let Err(error) = result {
        eprintln!("Initialization incomplete.\nLocal directory: {} ({})\nGitHub repository: https://github.com/{owner}/{name} ({})",
            target.display(), if target.exists() { "exists" } else { "not created" },
            if remote_created { "created" } else { "not created by this command; inspect GitHub if the request timed out" });
        if let Some(location) = key_location {
            eprintln!("Private key retained outside repository: {location}");
        }
        eprintln!("Recovery: inspect the scaffold and docs/maintainers.md; finish secret/Pages/branch setup with gh, then commit and push. No automatic cleanup was attempted. Remove only resources you have verified belong to this attempt.");
        return Err(error);
    }
    Ok(())
}

pub fn confirm(plan: &str, yes: bool) -> Result<()> {
    println!("{plan}");
    if yes {
        return Ok(());
    }
    if !std::io::IsTerminal::is_terminal(&io::stdin()) {
        bail!("confirmation requires a terminal; provide all required inputs and --yes");
    }
    print!("Continue? [y/N] ");
    io::stdout().flush()?;
    let mut answer = String::new();
    io::stdin().read_line(&mut answer)?;
    if !matches!(answer.trim().to_ascii_lowercase().as_str(), "y" | "yes") {
        bail!("cancelled; no further changes applied");
    }
    Ok(())
}

pub fn dependencies(names: &[&str]) -> Result<()> {
    for name in names {
        let found = std::env::var_os("PATH")
            .map(|paths| std::env::split_paths(&paths).any(|path| path.join(name).is_file()))
            .unwrap_or(false);
        if !found {
            bail!("missing executable {name}; install the documented runtime dependencies before retrying");
        }
    }
    Ok(())
}

pub fn command(program: &str, args: &[&str]) -> Result<String> {
    command_at(program, args, Path::new("."))
}

pub fn command_at(program: &str, args: &[&str], root: &Path) -> Result<String> {
    let output = Command::new(program)
        .args(args)
        .current_dir(root)
        .output()
        .with_context(|| format!("could not run {program}; install it and retry"))?;
    if !output.status.success() {
        bail!(
            "{program} operation failed in {}: {}",
            root.display(),
            String::from_utf8_lossy(&output.stderr).trim()
        );
    }
    Ok(String::from_utf8(output.stdout)?)
}

pub fn secret_command(
    program: &str,
    args: &[&str],
    input: &[u8],
    env: Option<(&str, &str)>,
) -> Result<String> {
    let mut cmd = Command::new(program);
    cmd.args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    if let Some((name, value)) = env {
        cmd.env(name, value);
    }
    let mut child = cmd
        .spawn()
        .with_context(|| format!("could not run {program}"))?;
    child
        .stdin
        .take()
        .context("missing secret input pipe")?
        .write_all(input)?;
    let output = child.wait_with_output()?;
    // Intentionally discard diagnostics that might echo a credential.
    if !output.status.success() {
        bail!("{program} credential operation failed; verify credentials and permissions (secret diagnostics suppressed)");
    }
    Ok(String::from_utf8(output.stdout)?)
}

pub fn automation(args: &[&str], root: &Path) -> Result<String> {
    let temp = tempfile::NamedTempFile::new()?;
    fs::write(temp.path(), AUTOMATION)?;
    let path = temp.path().to_str().context("non-UTF8 temporary path")?;
    let mut full = vec![path];
    full.extend(args);
    command_at("python3", &full, root)
}

#[cfg(test)]
mod cli_tests {
    use super::*;

    #[test]
    fn init_defaults_and_explicit_signing_modes() {
        let fingerprint = "A".repeat(40);
        for (args, name, existing_key) in [
            (vec!["caur", "init"], "caur-repo", false),
            (vec!["caur", "init", "custom-repo"], "custom-repo", false),
            (vec!["caur", "init", "--generate-key"], "caur-repo", false),
            (
                vec!["caur", "init", "--signing-key", &fingerprint],
                "caur-repo",
                true,
            ),
        ] {
            let matches = cli_command().try_get_matches_from(args).unwrap();
            let cli = Cli::from_arg_matches(&matches).unwrap();
            let Commands::Init {
                repository_name,
                signing_key,
                ..
            } = cli.command
            else {
                panic!("expected init");
            };
            assert_eq!(repository_name, name);
            assert_eq!(signing_key.is_some(), existing_key);
        }
        assert!(cli_command()
            .try_get_matches_from([
                "caur",
                "init",
                "--generate-key",
                "--signing-key",
                &fingerprint,
            ])
            .is_err());
    }
}
