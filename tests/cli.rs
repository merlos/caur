use std::process::{Command, Stdio};

#[test]
fn doctor_reports_all_missing_tools_without_repository_or_terminal() {
    let root = tempfile::tempdir().unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .arg("doctor")
        .current_dir(root.path())
        .env("PATH", "")
        .stdin(Stdio::null())
        .output()
        .unwrap();
    assert!(!output.status.success());
    let report = String::from_utf8(output.stdout).unwrap();
    for tool in [
        "git",
        "gh",
        "gpg",
        "docker",
        "python3",
        "pacman",
        "makepkg",
        "repo-add",
        "vercmp",
        "arch-nspawn",
        "bsdtar",
        "gcc",
        "make",
        "fakeroot",
    ] {
        assert!(report.contains(&format!("[FAIL] {tool}:")), "{report}");
    }
    assert!(report.contains("[SKIP] Python PyYAML"), "{report}");
    assert!(report.contains("[SKIP] GitHub authentication"), "{report}");
    assert!(report.contains("[SKIP] Docker engine access"), "{report}");
    assert!(report.contains("sudo pacman -S --needed"), "{report}");
    assert_eq!(std::fs::read_dir(root.path()).unwrap().count(), 0);
}

fn doctor_fixture(
    python_ok: bool,
    gh_ok: bool,
    docker_ok: bool,
) -> (tempfile::TempDir, tempfile::TempDir, std::process::Output) {
    use std::os::unix::fs::PermissionsExt;
    let tools = tempfile::tempdir().unwrap();
    let root = tempfile::tempdir().unwrap();
    for name in [
        "git",
        "gh",
        "gpg",
        "docker",
        "python3",
        "pacman",
        "makepkg",
        "repo-add",
        "vercmp",
        "arch-nspawn",
        "bsdtar",
        "gcc",
        "make",
        "fakeroot",
    ] {
        let script = match name {
            "python3" => format!(
                "#!/bin/sh\n[ \"$1\" = -I ] && [ \"$2\" = -c ] && [ \"$3\" = 'import yaml' ] || exit 2\necho must-not-be-printed >&2\nexit {}\n",
                i32::from(!python_ok)
            ),
            "gh" => format!(
                "#!/bin/sh\n[ \"$*\" = 'auth status --hostname github.com' ] || exit 2\necho must-not-be-printed\nexit {}\n",
                i32::from(!gh_ok)
            ),
            "docker" => format!(
                "#!/bin/sh\n[ \"$*\" = 'info --format {{{{.ServerVersion}}}}' ] || exit 2\necho must-not-be-printed >&2\nexit {}\n",
                i32::from(!docker_ok)
            ),
            // These tools are checked for presence only, never executed.
            _ => "#!/bin/sh\nexit 99\n".to_owned(),
        };
        let path = tools.path().join(name);
        std::fs::write(&path, script).unwrap();
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o755)).unwrap();
    }
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .arg("doctor")
        .current_dir(root.path())
        .env("PATH", tools.path())
        .env("CAUR_UPDATE_TOKEN", "must-not-be-printed")
        .env("CAUR_SIGNING_PASSPHRASE", "must-not-be-printed")
        .stdin(Stdio::null())
        .output()
        .unwrap();
    (tools, root, output)
}

#[test]
fn doctor_succeeds_with_available_tools_and_working_probes() {
    let (_tools, root, output) = doctor_fixture(true, true, true);
    let report = String::from_utf8(output.stdout).unwrap();
    assert!(output.status.success(), "{report}");
    assert!(report.contains("[OK] Python PyYAML"), "{report}");
    assert!(report.contains("[OK] GitHub authentication"), "{report}");
    assert!(report.contains("[OK] Docker engine access"), "{report}");
    assert!(
        report.contains("All host prerequisite checks passed"),
        "{report}"
    );
    assert!(!report.contains("must-not-be-printed"));
    assert!(output.stderr.is_empty());
    assert_eq!(std::fs::read_dir(root.path()).unwrap().count(), 0);
}

#[test]
fn doctor_reports_probe_failures_and_suppresses_secret_diagnostics() {
    for (python, gh, docker) in [
        (false, true, true),
        (true, false, true),
        (true, true, false),
        (false, false, false),
    ] {
        let (_tools, root, output) = doctor_fixture(python, gh, docker);
        assert!(!output.status.success());
        let report = String::from_utf8(output.stdout).unwrap();
        for (ok, label) in [
            (python, "Python PyYAML"),
            (gh, "GitHub authentication"),
            (docker, "Docker engine access"),
        ] {
            let status = if ok { "OK" } else { "FAIL" };
            assert!(report.contains(&format!("[{status}] {label}")), "{report}");
        }
        let error = String::from_utf8(output.stderr).unwrap();
        assert!(error.contains("prerequisite check(s) failed"), "{error}");
        assert!(!report.contains("must-not-be-printed"));
        assert!(!error.contains("must-not-be-printed"));
        assert_eq!(std::fs::read_dir(root.path()).unwrap().count(), 0);
    }
}

#[test]
fn init_rejects_yes_in_every_position_before_external_operations() {
    for args in [
        vec!["init", "test-repo", "--yes"],
        vec!["init", "test-repo", "-y"],
        vec!["--yes", "init", "test-repo"],
        vec!["-y", "init", "test-repo"],
        vec!["init", "--yes", "test-repo"],
        vec!["init", "--yes"],
        vec!["-y", "init"],
        vec!["init", "--resume", "--yes"],
        vec!["--yes", "init", "--resume"],
    ] {
        let output = Command::new(env!("CARGO_BIN_EXE_caur"))
            .args(&args)
            .env("PATH", "")
            .stdin(Stdio::null())
            .output()
            .unwrap();
        assert!(!output.status.success(), "{args:?}");
        let error = String::from_utf8(output.stderr).unwrap();
        assert!(error.contains("does not support --yes or -y"), "{error}");
        assert!(output.stdout.is_empty());
    }
}

#[test]
fn init_requires_a_terminal_even_with_supplied_credentials() {
    let target = tempfile::tempdir().unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .args([
            "init",
            "test-repo",
            "--generate-key",
            "--email",
            "confirmed@example.com",
        ])
        .current_dir(target.path())
        .env("PATH", "")
        .env("CAUR_UPDATE_TOKEN", "must-not-be-printed")
        .env("CAUR_SIGNING_PASSPHRASE", "must-not-be-printed")
        .stdin(Stdio::piped())
        .output()
        .unwrap();
    assert!(!output.status.success());
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(
        error.contains("init requires an interactive terminal"),
        "{error}"
    );
    assert!(!error.contains("must-not-be-printed"));
    assert!(output.stdout.is_empty());
    assert_eq!(std::fs::read_dir(target.path()).unwrap().count(), 0);
}

#[test]
fn init_help_does_not_offer_yes() {
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .args(["init", "--help"])
        .output()
        .unwrap();
    assert!(output.status.success());
    let help = String::from_utf8(output.stdout).unwrap();
    assert!(!help.contains("--yes"), "{help}");
    assert!(help.contains("interactively"), "{help}");
    assert!(help.contains("[REPOSITORY_NAME]"), "{help}");
    assert!(help.contains("caur-repo"), "{help}");
    assert!(help.contains("default unless --signing-key"), "{help}");
    assert!(help.contains("--resume"), "{help}");
}

#[test]
fn package_add_help_explains_github_source_placeholder() {
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .args(["package", "add", "--help"])
        .env("PATH", "")
        .output()
        .unwrap();
    assert!(output.status.success());
    let help = String::from_utf8(output.stdout).unwrap();
    assert!(help.contains("<github-user/project-repo>"), "{help}");
    assert!(help.contains("or a full GitHub URL"), "{help}");
    assert!(!help.contains("GITHUB_REPOSITORY"), "{help}");
}

#[test]
fn init_with_defaults_requires_a_terminal_before_operations() {
    let target = tempfile::tempdir().unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .arg("init")
        .current_dir(target.path())
        .env("PATH", "")
        .stdin(Stdio::null())
        .output()
        .unwrap();
    assert!(!output.status.success());
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(
        error.contains("init requires an interactive terminal"),
        "{error}"
    );
    assert_eq!(std::fs::read_dir(target.path()).unwrap().count(), 0);
}

#[test]
fn maintenance_still_accepts_global_yes_in_every_position() {
    for args in [
        vec!["--yes", "refresh"],
        vec!["refresh", "-y"],
        vec!["package", "--yes", "add", "owner/project"],
        vec!["package", "remove", "example", "--yes"],
        vec!["upgrade", "--yes"],
    ] {
        let root = tempfile::tempdir().unwrap();
        let output = Command::new(env!("CARGO_BIN_EXE_caur"))
            .args(&args)
            .current_dir(root.path())
            .env("PATH", "")
            .output()
            .unwrap();
        let error = String::from_utf8(output.stderr).unwrap();
        assert!(error.starts_with("caur:"), "{args:?}: {error}");
        assert!(!error.contains("does not support --yes"), "{error}");
    }
}

#[test]
fn package_add_reports_activity_before_repository_validation() {
    let root = tempfile::tempdir().unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_caur"))
        .args(["package", "add", "merlos/agenthub"])
        .current_dir(root.path())
        .env("PATH", "")
        .output()
        .unwrap();
    assert!(!output.status.success());
    assert!(String::from_utf8(output.stdout)
        .unwrap()
        .starts_with("Loading managed repository and checking package definitions...\n"));
}
