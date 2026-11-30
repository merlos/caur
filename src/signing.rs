use crate::{command, confirm, secret_command};
use anyhow::{bail, Context, Result};
use std::{
    fs,
    io::{self, Write},
    os::unix::fs::PermissionsExt,
    path::PathBuf,
    process::{Command, Stdio},
};

pub struct Inputs {
    pub token: String,
    pub passphrase: String,
    fingerprint: Option<String>,
    email: Option<String>,
}
pub struct Prepared {
    pub fingerprint: String,
    pub public_key: String,
    pub private_key: String,
    pub location: String,
}
impl Inputs {
    pub fn read(
        key: Option<String>,
        email: Option<String>,
        expected: Option<String>,
    ) -> Result<Self> {
        let generate = key.is_none();
        let mut email = email;
        if generate && email.is_none() {
            email = Some(prompt("Confirmed maintainer email: ")?);
        }
        if let Some(address) = &email {
            if !regex::Regex::new(
                r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$",
            )?
            .is_match(address)
            {
                bail!("invalid signing identity email");
            }
        }
        if let Some(fingerprint) = &key {
            if !regex::Regex::new(r"^[A-F0-9]{40}$")?.is_match(fingerprint) {
                bail!("provide the full uppercase signing fingerprint");
            }
            if expected
                .as_ref()
                .is_some_and(|expected| expected != fingerprint)
            {
                bail!("--expected-fingerprint must match --signing-key");
            }
            let listing = command(
                "gpg",
                &[
                    "--batch",
                    "--with-colons",
                    "--list-secret-keys",
                    fingerprint,
                ],
            )
            .context("existing secret key not available in your GPG keyring")?;
            validate_key(&listing, fingerprint)?;
        } else if expected.is_some() {
            bail!("a newly generated fingerprint cannot be predicted; --expected-fingerprint applies to existing-key import only");
        }
        if std::env::var_os("CAUR_UPDATE_TOKEN").is_none()
            && std::env::var_os("CAUR_UPDATE_TOKEN_FD").is_none()
        {
            eprintln!("Create a fine-grained PAT at https://github.com/settings/personal-access-tokens/new, selecting only the managed repository with Contents and Pull requests read/write. Do not select all repositories. If GitHub requires the repository to exist first, follow docs/maintainers.md after partial initialization.");
        }
        let token = read_secret("CAUR_UPDATE_TOKEN", "Fine-grained PAT", false, false)?;
        let passphrase = read_secret(
            "CAUR_SIGNING_PASSPHRASE",
            "Signing-key passphrase",
            false,
            generate,
        )?;
        if token.is_empty() || passphrase.is_empty() {
            bail!("empty token or passphrase is not a secure default");
        }
        Ok(Self {
            token,
            passphrase,
            fingerprint: key,
            email,
        })
    }
    pub fn prepare(&self, name: &str) -> Result<Prepared> {
        let mut args: Vec<String> = vec![
            "--batch".into(),
            "--pinentry-mode".into(),
            "loopback".into(),
            "--passphrase-fd".into(),
            "0".into(),
        ];
        let mut location =
            "your existing GnuPG keyring (see gpgconf --list-dirs homedir)".to_owned();
        let fingerprint = if let Some(fingerprint) = &self.fingerprint {
            fingerprint.clone()
        } else {
            let home = std::env::var_os("HOME").context(
                "HOME is required to store the dedicated private key outside the repository",
            )?;
            let key_home = PathBuf::from(home)
                .join(".local/share/caur/keys")
                .join(format!(
                    "{name}-{}",
                    std::time::SystemTime::now()
                        .duration_since(std::time::UNIX_EPOCH)?
                        .as_secs()
                ));
            if key_home.exists() {
                bail!(
                    "private-key directory already exists: {}",
                    key_home.display()
                );
            }
            fs::create_dir_all(&key_home)?;
            fs::set_permissions(&key_home, fs::Permissions::from_mode(0o700))?;
            let home_str = key_home.to_str().context("non-UTF8 GPG home")?.to_owned();
            args.extend(["--homedir".into(), home_str]);
            let identity = format!(
                "{name} package signing <{}>",
                self.email.as_ref().context("missing confirmed email")?
            );
            let mut generate = args.clone();
            generate.extend([
                "--quick-generate-key".into(),
                identity,
                "ed25519".into(),
                "cert".into(),
                "2y".into(),
            ]);
            secret_command("gpg", &generate.iter().map(String::as_str).collect::<Vec<_>>(), self.passphrase.as_bytes(), None)
                .with_context(|| format!("key generation failed; inspect private-key directory {} and retain any revocation certificate", key_home.display()))?;
            let listing = command(
                "gpg",
                &[
                    "--homedir",
                    key_home.to_str().unwrap(),
                    "--with-colons",
                    "--list-secret-keys",
                ],
            )?;
            let fingerprint = primary_fingerprint(&listing)?;
            let mut subkey = args.clone();
            subkey.extend([
                "--quick-add-key".into(),
                fingerprint.clone(),
                "ed25519".into(),
                "sign".into(),
                "2y".into(),
            ]);
            secret_command(
                "gpg",
                &subkey.iter().map(String::as_str).collect::<Vec<_>>(),
                self.passphrase.as_bytes(),
                None,
            )?;
            location = format!(
                "{}; revocation certificate: {}/openpgp-revocs.d/{}.rev",
                key_home.display(),
                key_home.display(),
                fingerprint
            );
            fingerprint
        };
        confirm(&format!("Publish and trust signing fingerprint {fingerprint}.\nPrivate key remains at {location}."), false)?;
        let mut export = args.clone();
        export.extend([
            "--armor".into(),
            "--export-secret-keys".into(),
            fingerprint.clone(),
        ]);
        let private_key = secret_command(
            "gpg",
            &export.iter().map(String::as_str).collect::<Vec<_>>(),
            self.passphrase.as_bytes(),
            None,
        )?;
        if !private_key.contains("BEGIN PGP PRIVATE KEY BLOCK") {
            bail!("GPG did not export a private key");
        }
        let mut public = args;
        public.extend(["--armor".into(), "--export".into(), fingerprint.clone()]);
        let public_key = secret_command(
            "gpg",
            &public.iter().map(String::as_str).collect::<Vec<_>>(),
            self.passphrase.as_bytes(),
            None,
        )?;
        Ok(Prepared {
            fingerprint,
            public_key,
            private_key,
            location,
        })
    }
}
fn primary_fingerprint(listing: &str) -> Result<String> {
    listing
        .lines()
        .find(|line| line.starts_with("fpr:"))
        .and_then(|line| line.split(':').nth(9))
        .map(str::to_owned)
        .context("GPG returned no full fingerprint")
}
fn validate_key(listing: &str, expected: &str) -> Result<()> {
    if primary_fingerprint(listing)? != expected {
        bail!("GPG key fingerprint differs from expected fingerprint");
    }
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)?
        .as_secs();
    let mut signing = false;
    for line in listing
        .lines()
        .filter(|line| line.starts_with("sec:") || line.starts_with("ssb:"))
    {
        let fields: Vec<_> = line.split(':').collect();
        if matches!(fields.get(1), Some(&"r") | Some(&"e")) {
            bail!("signing key is revoked or expired; rotate it before initializing");
        }
        if fields.get(11).is_some_and(|s| s.contains('s')) {
            let expires = fields
                .get(6)
                .and_then(|s| s.parse::<u64>().ok())
                .unwrap_or(0);
            if expires != 0 && expires <= now {
                bail!("signing key has expired");
            }
            if expires != 0 && expires <= now + 90 * 86400 {
                eprintln!("Warning: signing key expires within 90 days; plan rotation.");
            }
            signing = true;
        }
    }
    if !signing {
        bail!("key has no usable signing capability");
    }
    Ok(())
}
fn prompt(label: &str) -> Result<String> {
    if !std::io::IsTerminal::is_terminal(&io::stdin()) {
        bail!("interactive identity input requires a terminal; use documented flags");
    }
    print!("{label}");
    io::stdout().flush()?;
    let mut value = String::new();
    io::stdin().read_line(&mut value)?;
    Ok(value.trim().to_owned())
}
fn read_secret(name: &str, label: &str, yes: bool, confirm: bool) -> Result<String> {
    match std::env::var(name) {
        Ok(value) => return validate_secret(value),
        Err(std::env::VarError::NotUnicode(_)) => bail!("invalid secret input for {name}"),
        Err(std::env::VarError::NotPresent) => {}
    }
    let fd_name = format!("{name}_FD");
    if let Ok(fd) = std::env::var(&fd_name) {
        let fd: u32 = fd
            .parse()
            .context("secret file descriptor must be numeric")?;
        return validate_secret(
            fs::read_to_string(format!("/proc/self/fd/{fd}"))?
                .trim_end_matches('\n')
                .to_owned(),
        );
    }
    if !yes && std::io::IsTerminal::is_terminal(&io::stdin()) {
        return prompt_secret(label, confirm);
    }
    bail!("{label} required: set {name} or {fd_name} to an inherited input descriptor (0 reads standard input); secret command-line values and configuration files are not accepted")
}

fn validate_secret(value: String) -> Result<String> {
    if value.is_empty() || value.contains(['\0', '\r', '\n']) {
        bail!("secret input must be nonempty and contain no NUL or newline characters");
    }
    Ok(value)
}

fn prompt_secret(label: &str, confirm: bool) -> Result<String> {
    let output = Command::new("python3")
        .args([
            "-I",
            "-c",
            include_str!("secret_prompt.py"),
            label,
            if confirm { "confirm" } else { "once" },
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .output()
        .context("could not start secure terminal prompt")?;
    if !output.status.success() {
        bail!("secure secret input failed; retry from a terminal or supply an environment variable or inherited descriptor");
    }
    validate_secret(String::from_utf8(output.stdout).context("invalid secret encoding")?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn expected_fingerprint_mismatch_fails_before_gpg_or_secret_input() {
        let error = Inputs::read(Some("A".repeat(40)), None, Some("B".repeat(40)))
            .err()
            .expect("mismatching expected fingerprint must fail");
        assert!(error
            .to_string()
            .contains("--expected-fingerprint must match"));
    }

    #[test]
    fn default_key_generation_rejects_expected_fingerprint_before_secret_input() {
        let error = Inputs::read(
            None,
            Some("confirmed@example.com".into()),
            Some("A".repeat(40)),
        )
        .err()
        .expect("default key generation cannot accept a predicted fingerprint");
        assert!(error.to_string().contains("newly generated fingerprint"));
    }

    #[test]
    fn secrets_reject_empty_and_control_characters() {
        for value in ["", "secret\nother", "secret\r", "secret\0"] {
            let error = validate_secret(value.to_owned()).unwrap_err().to_string();
            assert!(!error.contains("secret\nother"));
        }
        assert_eq!(
            validate_secret(" spaces stay ".into()).unwrap(),
            " spaces stay "
        );
    }

    #[test]
    fn unattended_missing_secret_does_not_prompt() {
        assert!(read_secret("CAUR_TEST_MISSING_SECRET", "Test secret", true, false).is_err());
    }

    #[test]
    fn environment_secret_takes_precedence_over_descriptor() {
        let name = "CAUR_TEST_ENV_PRECEDENCE";
        std::env::set_var(name, "environment-value");
        std::env::set_var(format!("{name}_FD"), "invalid-descriptor");
        let result = read_secret(name, "Test secret", true, true);
        std::env::remove_var(name);
        std::env::remove_var(format!("{name}_FD"));
        assert_eq!(result.unwrap(), "environment-value");
    }

    #[test]
    fn inherited_descriptor_remains_supported() {
        use std::os::fd::AsRawFd;
        let name = "CAUR_TEST_DESCRIPTOR_INPUT";
        let mut file = tempfile::tempfile().unwrap();
        file.write_all(b"descriptor-value\n").unwrap();
        std::env::set_var(format!("{name}_FD"), file.as_raw_fd().to_string());
        let result = read_secret(name, "Test secret", true, true);
        std::env::remove_var(format!("{name}_FD"));
        assert_eq!(result.unwrap(), "descriptor-value");
    }
}
