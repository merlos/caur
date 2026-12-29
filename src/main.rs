mod config;
mod doctor;
mod github;
mod initialization;
mod interrupt;
mod package;
mod progress;
mod pull_request;
mod signing;
mod templates;

use anyhow::{bail, Context, Result};
use clap::{CommandFactory, FromArgMatches, Parser, Subcommand};
use std::{
    fs,
    io::{self, BufRead, Read, Write},
    path::Path,
    process::{Command, Stdio},
};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
pub const TEMPLATE: &str = "2.10.0";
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
    /// Show sanitized non-credential subprocess details.
    #[arg(long, global = true, conflicts_with = "safe")]
    verbose: bool,
    /// Show only safe progress messages (the default); not a dry run.
    #[arg(long, global = true)]
    safe: bool,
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
        /// Resume a checkpointed initialization from the same parent directory.
        #[arg(long)]
        resume: bool,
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
        /// Include a verified HTTPS Pages URL change in the migration PR.
        #[arg(long, value_name = "URL")]
        pages_url: Option<String>,
        /// Replace modified managed automation/workflow files after an explicit warning.
        #[arg(long)]
        force: bool,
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
    /// Check a source repository or local definition without importing or publishing.
    Check {
        /// Public GitHub source as owner/repository or a full GitHub URL.
        #[arg(
            value_name = "github-user/project-repo",
            required_unless_present = "directory",
            conflicts_with = "directory"
        )]
        github_repository: Option<String>,
        /// Check a local definition directory in temporary staging.
        #[arg(long, conflicts_with_all = ["github_repository", "pkgbuild", "asset_pattern", "asset"])]
        directory: Option<std::path::PathBuf>,
        /// Select a relative PKGBUILD when a public source has several definitions.
        #[arg(long)]
        pkgbuild: Option<String>,
        /// Release asset basename glob; repeat to replace discovery defaults.
        #[arg(long, value_name = "GLOB")]
        asset_pattern: Vec<String>,
        /// Select an exact release archive asset.
        #[arg(long, value_name = "NAME")]
        asset: Option<String>,
        /// Also perform a clean isolated build.
        #[arg(long)]
        build: bool,
    },
    /// Import a package definition from a public GitHub repository.
    Add {
        /// Package source as github-user/project-repo or a full GitHub URL.
        #[arg(value_name = "github-user/project-repo")]
        github_repository: String,
        /// Select a relative PKGBUILD path when the source contains multiple candidates.
        #[arg(long)]
        pkgbuild: Option<String>,
        /// Release asset basename glob; repeat to replace smart defaults.
        #[arg(long, value_name = "GLOB")]
        asset_pattern: Vec<String>,
        /// Select an exact release asset when several archives contain definitions.
        #[arg(long, value_name = "NAME")]
        asset: Option<String>,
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
        progress::failure(&format!("caur: {error:#}"));
        std::process::exit(1);
    }
}

fn run() -> Result<()> {
    let cli = parse_cli();
    cli.validate()?;
    // Initialization owns its signal guard and installs it after its terminal check.
    let _signals = if matches!(cli.command, Commands::Init { .. }) {
        None
    } else {
        Some(interrupt::Guard::install()?)
    };
    let _panel = progress::PanelGuard::start(cli.verbose);
    match cli.command {
        Commands::Doctor => doctor::run(),
        Commands::Init {
            repository_name,
            owner,
            signing_key,
            generate_key: _,
            email,
            expected_fingerprint,
            resume,
        } => initialization::run(
            &repository_name,
            owner,
            signing_key,
            email,
            expected_fingerprint,
            resume,
        ),
        Commands::Package { command } => {
            if let PackageCommands::Check {
                github_repository,
                directory,
                pkgbuild,
                asset_pattern,
                asset,
                build,
            } = &command
            {
                return package::check(
                    github_repository.as_deref(),
                    directory.as_deref(),
                    pkgbuild.as_deref(),
                    asset_pattern,
                    asset.as_deref(),
                    *build,
                );
            }
            progress::action("Loading managed repository and checking package definitions...");
            let repo = config::Managed::load()?;
            let _maintenance = pull_request::Maintenance::start(&repo, None)?;
            let repo = config::Managed::load()?;
            match command {
                PackageCommands::Check { .. } => unreachable!("handled before managed preflight"),
                PackageCommands::Add {
                    github_repository,
                    pkgbuild,
                    asset_pattern,
                    asset,
                } => package::add(
                    &repo,
                    &github_repository,
                    pkgbuild.as_deref(),
                    &asset_pattern,
                    asset.as_deref(),
                    cli.yes,
                ),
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
            progress::action("Loading managed repository and checking package definitions...");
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
            progress::action("Verifying GitHub authentication and managed repository identity...");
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
            progress::action("Dispatching the package-update workflow...");
            let output = command("gh", &args)?;
            let pattern = regex::Regex::new(&format!(
                r"https://github\.com/{}/actions/runs/[0-9]+",
                regex::escape(&target)
            ))?;
            if let Some(url) = pattern.find(&output) {
                progress::summary(
                    "Update workflow dispatched.",
                    &[("Update workflow", url.as_str())],
                    &["Dispatch is not a completed update or publication."],
                    &["Review the workflow results and any package-update pull requests."],
                );
                return Ok(());
            }
            bail!("dispatch accepted, but gh did not return its run URL. Update GitHub CLI to a version supporting workflow-dispatch run details, or inspect gh run list --repo {target} --workflow check-updates.yml; caur will not guess a concurrent run's URL");
        }
        Commands::Upgrade {
            to,
            pages_url,
            force,
        } => {
            progress::action("Loading managed repository and checking template compatibility...");
            let repo = config::Managed::load_for_upgrade()?;
            let _maintenance = pull_request::Maintenance::start(&repo, pages_url.as_deref())?;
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
                if pages_url.is_some() {
                    return templates::pages_request(&repo, pages_url.as_deref().unwrap(), cli.yes);
                }
                progress::summary(
                    &format!("Template {target} is current; no changes or pull request needed."),
                    &[],
                    &["No files changed. No commit, push, or publication."],
                    &[],
                );
                return Ok(());
            }
            templates::upgrade(&repo, pages_url.as_deref(), force, cli.yes)
        }
        Commands::Validate { build } => {
            progress::action("Loading managed repository and checking package definitions...");
            let repo = config::Managed::load()?;
            dependencies(&["python3", "docker"])?;
            let args = if build {
                vec!["validate", "--build"]
            } else {
                vec!["validate"]
            };
            progress::action(if build {
                "Validating repository metadata and performing clean, isolated builds..."
            } else {
                "Validating repository documentation and isolated package metadata..."
            });
            automation(&args, &repo.root)?;
            let next = format!(
                "For clean, isolated builds, run {}.",
                progress::highlight("caur validate --build")
            );
            let steps = [next.as_str()];
            progress::summary(
                "Repository validation passed.",
                &[(
                    "Checks",
                    if build {
                        "Local schemas, definitions, documentation, metadata and isolated builds"
                    } else {
                        "Local schemas, definitions, documentation and isolated metadata"
                    },
                )],
                &["Signing and live publication have not been verified. Nothing published."],
                if build { &[] } else { &steps },
            );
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

pub fn confirm(plan: &str, yes: bool) -> Result<()> {
    interrupt::check()?;
    progress::suspend();
    println!("{plan}");
    if yes {
        return Ok(());
    }
    if !std::io::IsTerminal::is_terminal(&io::stdin()) {
        bail!("confirmation requires a terminal; provide all required inputs and --yes");
    }
    progress::prompt("Continue? [y/N] ");
    io::stdout().flush()?;
    let mut answer = String::new();
    io::stdin().read_line(&mut answer)?;
    interrupt::check()?;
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
    // Only these non-credential callers may opt into diagnostic streaming.
    // GitHub stdout is API/machine data and must stay captured; GPG never streams.
    if matches!(program, "git" | "gh") {
        let mut cmd = Command::new(program);
        cmd.args(args).current_dir(root);
        return displayed_command(
            cmd,
            program == "git"
                && args.iter().any(|arg| {
                    matches!(
                        *arg,
                        "clone" | "fetch" | "checkout" | "switch" | "commit" | "push"
                    )
                })
                && progress::verbose(),
            progress::verbose(),
            &format!("{program} operation in {}", root.display()),
            true,
        );
    }
    interrupt::check()?;
    let output = Command::new(program)
        .args(args)
        .current_dir(root)
        .output()
        .with_context(|| format!("could not run {program}; install it and retry"))?;
    interrupt::check()?;
    if !output.status.success() {
        if program == "gpg" {
            bail!("gpg operation failed in {}; verify the signing key and keyring permissions (GPG diagnostics suppressed)", root.display());
        }
        bail!(
            "{program} operation failed in {}: {}",
            root.display(),
            progress::sanitize(String::from_utf8_lossy(&output.stderr).trim())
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
    interrupt::check()?;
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
    interrupt::check()?;
    // Intentionally discard diagnostics that might echo a credential.
    if !output.status.success() {
        bail!("{program} credential operation failed; verify credentials and permissions (secret diagnostics suppressed)");
    }
    Ok(String::from_utf8(output.stdout)?)
}

pub fn automation(args: &[&str], root: &Path) -> Result<String> {
    automation_mode(args, root)
}

pub fn automation_with_progress(args: &[&str], root: &Path) -> Result<String> {
    automation_mode(args, root)
}

/// Only use for non-credential operations. stdout remains available to callers;
/// automation JSON must never be routed into the display.
pub fn package_command_at(program: &str, args: &[&str], root: &Path) -> Result<String> {
    let mut cmd = Command::new(program);
    cmd.args(args).current_dir(root);
    displayed_command(
        cmd,
        progress::verbose(),
        progress::verbose(),
        "package subprocess",
        false,
    )
}

pub fn check_command_at(program: &str, args: &[&str], root: &Path) -> Result<String> {
    let mut cmd = Command::new(program);
    cmd.args(args).current_dir(root);
    displayed_command(
        cmd,
        progress::verbose(),
        progress::verbose(),
        "package check subprocess",
        false,
    )
}

fn displayed_command(
    mut cmd: Command,
    show_stdout: bool,
    show_stderr: bool,
    operation: &str,
    failure_details: bool,
) -> Result<String> {
    use std::{
        sync::mpsc,
        thread,
        time::{Duration, Instant},
    };
    interrupt::check()?;
    let mut child = cmd
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .with_context(|| format!("could not start {operation}"))?;
    let stdout = child.stdout.take().context("missing stdout pipe")?;
    let stderr = child.stderr.take().context("missing stderr pipe")?;
    let (sender, receiver) = mpsc::sync_channel(256);
    let stdout_sender = sender.clone();
    let output = thread::spawn(move || -> io::Result<Vec<u8>> {
        if show_stdout {
            display_lines(stdout, stdout_sender, true, true, usize::MAX)
        } else {
            let mut bytes = Vec::new();
            io::BufReader::new(stdout).read_to_end(&mut bytes)?;
            Ok(bytes)
        }
    });
    let diagnostics =
        thread::spawn(move || display_lines(stderr, sender, true, show_stderr, 65536));
    let started = Instant::now();
    let mut last_update = started;
    let status = loop {
        if interrupt::cancelled() {
            let _ = interrupt::stop(&mut child);
            progress::retain();
            if operation == "package subprocess" {
                anyhow::bail!(
                    "package addition cancelled; review any local changes before retrying"
                );
            }
            anyhow::bail!("{operation} cancelled; review any local changes before retrying");
        }
        match receiver.recv_timeout(Duration::from_millis(50)) {
            Ok(line) => {
                progress::status(&line);
                last_update = Instant::now();
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {}
            Err(mpsc::RecvTimeoutError::Disconnected) => break child.wait()?,
        }
        if last_update.elapsed() >= Duration::from_secs(10) {
            // This is a liveness indication, not evidence of download/build progress.
            // Never include command arguments or captured machine-readable output.
            progress::waiting(&format!(
                "  Still waiting for {operation} ({}s elapsed; no new output).",
                started.elapsed().as_secs()
            ));
            last_update = Instant::now();
        }
    };
    let bytes = output
        .join()
        .map_err(|_| anyhow::anyhow!("{operation} stdout reader failed"))??;
    let diagnostics = diagnostics
        .join()
        .map_err(|_| anyhow::anyhow!("{operation} diagnostic reader failed"))??;
    interrupt::check()?;
    if !status.success() {
        progress::retain();
        if failure_details {
            let details = progress::sanitize(String::from_utf8_lossy(&diagnostics).trim());
            bail!("{operation} failed: {details}");
        }
        bail!("{operation} failed; see diagnostics above");
    }
    Ok(String::from_utf8(bytes)?)
}

fn display_lines(
    pipe: impl Read,
    sender: std::sync::mpsc::SyncSender<String>,
    capture: bool,
    display: bool,
    capture_limit: usize,
) -> io::Result<Vec<u8>> {
    let mut reader = io::BufReader::new(pipe);
    let mut captured = Vec::new();
    let mut oversized = false;
    loop {
        let mut chunk = Vec::new();
        let size = reader.by_ref().take(8193).read_until(b'\n', &mut chunk)?;
        if size == 0 {
            break;
        }
        // Diagnostic capture is bounded and drops oversized lines in their entirety.
        if capture && (capture_limit == usize::MAX || (!oversized && size <= 8192)) {
            if captured.len().saturating_add(chunk.len()) > capture_limit {
                captured.clear();
            }
            captured.extend_from_slice(&chunk);
        }
        if !oversized && size <= 8192 {
            let text = String::from_utf8_lossy(&chunk);
            if display {
                let _ = sender.send(text.trim_end_matches(['\r', '\n']).to_owned());
            }
        }
        oversized = !chunk.ends_with(b"\n") && (oversized || size > 8192);
    }
    Ok(captured)
}

fn automation_mode(args: &[&str], root: &Path) -> Result<String> {
    let temp = tempfile::NamedTempFile::new()?;
    fs::write(temp.path(), AUTOMATION)?;
    let path = temp.path().to_str().context("non-UTF8 temporary path")?;
    let mut full = vec![path];
    full.extend(args);
    interrupt::check()?;
    let mut cmd = Command::new("python3");
    cmd.args(&full)
        .current_dir(root)
        .env("CAUR_PROGRESS", "1")
        // Override inherited values: verbosity is enabled only by the CLI flag.
        .env("CAUR_VERBOSE", if progress::verbose() { "1" } else { "0" });
    displayed_command(cmd, false, true, "automation subprocess", true)
}

/// CLI-only helpers reuse the embedded automation without changing managed templates.
pub fn automation_helper(helper: &str, args: &[&str], root: &Path) -> Result<String> {
    let automation = tempfile::NamedTempFile::new()?;
    let script = tempfile::NamedTempFile::new()?;
    fs::write(automation.path(), AUTOMATION)?;
    fs::write(script.path(), helper)?;
    let mut cmd = Command::new("python3");
    cmd.arg("-B")
        .arg(script.path())
        .arg(automation.path())
        .args(args)
        .current_dir(root)
        .env("CAUR_PROGRESS", "1")
        .env("CAUR_VERBOSE", if progress::verbose() { "1" } else { "0" });
    displayed_command(cmd, false, true, "package check subprocess", true)
}

#[cfg(test)]
mod cli_tests {
    use super::*;
    #[test]
    fn output_modes_are_global_and_default_safe() {
        for command in [
            vec!["doctor"],
            vec!["init"],
            vec!["package", "add", "owner/repo"],
            vec!["package", "check", "owner/repo"],
            vec!["package", "remove", "fixture"],
            vec!["refresh"],
            vec!["upgrade"],
            vec!["validate"],
        ] {
            let mut args = vec!["caur"];
            args.extend(command);
            assert!(!Cli::try_parse_from(&args).unwrap().verbose);
            for flag in ["--safe", "--verbose"] {
                let mut after = args.clone();
                after.push(flag);
                let cli = Cli::try_parse_from(after).unwrap();
                assert_eq!(cli.verbose, flag == "--verbose");
                let mut before = vec!["caur", flag];
                before.extend_from_slice(&args[1..]);
                assert_eq!(Cli::try_parse_from(before).unwrap().verbose, cli.verbose);
            }
            args.extend(["--safe", "--verbose"]);
            assert!(Cli::try_parse_from(args).is_err());
        }
    }
    #[test]
    fn package_check_requires_one_source_and_valid_local_options() {
        for args in [
            vec!["caur", "package", "check"],
            vec!["caur", "package", "check", "owner/repo", "--directory", "."],
            vec![
                "caur",
                "package",
                "check",
                "--directory",
                ".",
                "--pkgbuild",
                "PKGBUILD",
            ],
            vec![
                "caur",
                "package",
                "check",
                "--directory",
                ".",
                "--asset",
                "x-arch.tar.gz",
            ],
        ] {
            assert!(Cli::try_parse_from(args).is_err());
        }
        assert!(
            Cli::try_parse_from(["caur", "package", "check", "--directory", ".", "--build"])
                .is_ok()
        );
    }

    #[test]
    fn pipe_drain_preserves_stdout_and_suppresses_oversized_display_lines() {
        let input = format!("first\n{}\nlast\n", "x".repeat(20000));
        let (sender, receiver) = std::sync::mpsc::sync_channel(256);
        let captured = display_lines(input.as_bytes(), sender, true, true, usize::MAX).unwrap();
        assert_eq!(captured, input.as_bytes());
        assert_eq!(receiver.into_iter().collect::<Vec<_>>(), ["first", "last"]);
        let (sender, receiver) = std::sync::mpsc::sync_channel(256);
        assert!(display_lines(input.as_bytes(), sender, false, false, 65536)
            .unwrap()
            .is_empty());
        assert!(receiver.into_iter().next().is_none());
        let (sender, _) = std::sync::mpsc::sync_channel(256);
        let diagnostics = display_lines(input.as_bytes(), sender, true, false, 65536).unwrap();
        assert_eq!(diagnostics, b"first\nlast\n");
        let input = format!("{}last\n", "diagnostic\n".repeat(10000));
        let (sender, _) = std::sync::mpsc::sync_channel(256);
        let diagnostics = display_lines(input.as_bytes(), sender, true, false, 65536).unwrap();
        assert!(diagnostics.len() <= 65536);
        assert!(diagnostics.ends_with(b"last\n"));
    }

    #[test]
    fn output_modes_do_not_bypass_initialization_confirmation() {
        for flag in ["--safe", "--verbose"] {
            for args in [
                vec!["caur", flag, "--yes", "init"],
                vec!["caur", "init", flag, "--yes"],
            ] {
                let matches = cli_command().try_get_matches_from(args).unwrap();
                assert!(Cli::from_arg_matches(&matches).unwrap().validate().is_err());
            }
        }
    }

    #[test]
    fn upgrade_accepts_explicit_pages_url_for_reviewed_migration() {
        let cli = Cli::try_parse_from([
            "caur",
            "upgrade",
            "--pages-url",
            "https://www.merlos.org/caur-repo",
        ])
        .unwrap();
        let Commands::Upgrade { pages_url, .. } = cli.command else {
            panic!("expected upgrade");
        };
        assert_eq!(
            pages_url.as_deref(),
            Some("https://www.merlos.org/caur-repo")
        );
    }

    #[test]
    fn upgrade_accepts_force_content_override() {
        let cli = Cli::try_parse_from(["caur", "upgrade", "--force"]).unwrap();
        let Commands::Upgrade { force, .. } = cli.command else {
            panic!("expected upgrade");
        };
        assert!(force);
    }

    #[test]
    fn package_add_accepts_repeated_patterns_and_archive_path() {
        let cli = Cli::try_parse_from([
            "caur",
            "package",
            "add",
            "merlos/agenthub",
            "--asset-pattern",
            "agenthub-*-arch.src.tar.gz",
            "--asset-pattern",
            "agenthub-*-arch-source.tar.gz",
            "--asset",
            "agenthub-0.2.0-1-arch.src.tar.gz",
            "--pkgbuild",
            "random/src/PKGBUILD",
            "--yes",
        ])
        .unwrap();
        let Commands::Package {
            command:
                PackageCommands::Add {
                    asset_pattern,
                    pkgbuild,
                    asset,
                    ..
                },
        } = cli.command
        else {
            panic!("expected package add");
        };
        assert_eq!(asset_pattern.len(), 2);
        assert_eq!(pkgbuild.as_deref(), Some("random/src/PKGBUILD"));
        assert_eq!(asset.as_deref(), Some("agenthub-0.2.0-1-arch.src.tar.gz"));
    }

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
