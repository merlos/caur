use std::process::{Command, Stdio};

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
