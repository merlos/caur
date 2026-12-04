use anyhow::{bail, Result};
use std::{
    ffi::OsStr,
    os::unix::fs::PermissionsExt,
    process::{Command, Stdio},
};

// Runtime prerequisites, not the Rust/Node toolchains used to develop caur.
const TOOLS: &[(&str, &str)] = &[
    ("git", "git"),
    ("gh", "github-cli"),
    ("gpg", "gnupg"),
    ("docker", "docker"),
    ("python3", "python"),
    ("pacman", "pacman"),
    ("makepkg", "pacman"),
    ("repo-add", "pacman"),
    ("vercmp", "pacman"),
    ("arch-nspawn", "devtools"),
    ("bsdtar", "libarchive"),
    ("gcc", "base-devel"),
    ("make", "base-devel"),
    ("fakeroot", "base-devel"),
];

fn executable_on_path(name: &str, paths: Option<&OsStr>) -> bool {
    paths
        .map(|paths| {
            std::env::split_paths(paths).any(|directory| {
                directory.join(name).metadata().is_ok_and(|metadata| {
                    metadata.is_file() && metadata.permissions().mode() & 0o111 != 0
                })
            })
        })
        .unwrap_or(false)
}

fn probe(program: &str, args: &[&str]) -> bool {
    // Never relay tool diagnostics: gh may be using credentials from the environment.
    Command::new(program)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok_and(|status| status.success())
}

pub fn run() -> Result<()> {
    let paths = std::env::var_os("PATH");
    let mut failures = 0;
    crate::progress::action("Checking caur host prerequisites (no changes will be made):");
    for &(tool, package) in TOOLS {
        report(
            tool,
            executable_on_path(tool, paths.as_deref()),
            &format!("install {package} with sudo pacman -S --needed {package}, and ensure {tool} is executable on PATH"),
            &mut failures,
        );
    }

    for (program, args, label, remedy) in [
        (
            "python3",
            vec!["-I", "-c", "import yaml"],
            "Python PyYAML",
            "install python-yaml with sudo pacman -S --needed python-yaml",
        ),
        (
            "gh",
            vec!["auth", "status", "--hostname", "github.com"],
            "GitHub authentication",
            "run gh auth login --hostname github.com and verify gh auth status",
        ),
        (
            "docker",
            vec!["info", "--format", "{{.ServerVersion}}"],
            "Docker engine access",
            "ensure the Docker engine is running and your account can access it; verify docker info (do not run caur as root)",
        ),
    ] {
        if executable_on_path(program, paths.as_deref()) {
            if crate::progress::verbose() {
                crate::progress::action(&format!(
                    "Checking {label} (subprocess diagnostics suppressed)..."
                ));
            }
            report(label, probe(program, &args), remedy, &mut failures);
        } else {
            crate::progress::check(&format!("[SKIP] {label}: {program} is unavailable"), None);
        }
    }
    if failures != 0 {
        crate::progress::check(
            &format!("{failures} host prerequisite check(s) failed. No changes made."),
            Some(false),
        );
        crate::progress::check(
            "These checks do not validate PAT scope, signing keys, or live publication.",
            None,
        );
        bail!("{failures} prerequisite check(s) failed; follow the instructions above and rerun caur doctor");
    }
    crate::progress::summary(
        "All host prerequisite checks passed.",
        &[],
        &["No changes made. These checks do not validate PAT scope, signing keys, or live publication."],
        &[],
    );
    Ok(())
}

fn report(label: &str, success: bool, remedy: &str, failures: &mut usize) {
    if success {
        crate::progress::check(&format!("[OK] {label}"), Some(true));
    } else {
        *failures += 1;
        crate::progress::check(&format!("[FAIL] {label}: {remedy}"), Some(false));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn path_checks_require_an_executable_regular_file() {
        let directory = tempfile::tempdir().unwrap();
        let file = directory.path().join("tool");
        let paths = std::env::join_paths([directory.path()]).unwrap();
        assert!(!executable_on_path("tool", Some(&paths)));
        fs::write(&file, "fixture").unwrap();
        fs::set_permissions(&file, fs::Permissions::from_mode(0o644)).unwrap();
        assert!(!executable_on_path("tool", Some(&paths)));
        fs::set_permissions(&file, fs::Permissions::from_mode(0o755)).unwrap();
        assert!(executable_on_path("tool", Some(&paths)));
        fs::create_dir(directory.path().join("not-a-tool")).unwrap();
        assert!(!executable_on_path("not-a-tool", Some(&paths)));
        assert!(!executable_on_path("tool", None));
    }

    #[test]
    fn path_search_continues_past_nonexecutable_files() {
        let first = tempfile::tempdir().unwrap();
        let second = tempfile::tempdir().unwrap();
        for (directory, mode) in [(first.path(), 0o644), (second.path(), 0o755)] {
            let file = directory.join("tool");
            fs::write(&file, "fixture").unwrap();
            fs::set_permissions(&file, fs::Permissions::from_mode(mode)).unwrap();
        }
        let paths = std::env::join_paths([first.path(), second.path()]).unwrap();
        assert!(executable_on_path("tool", Some(&paths)));
    }
}
