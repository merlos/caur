use crate::{command, confirm, secret_command};
use anyhow::{bail, Context, Result};
use std::{
    fs,
    io::{self, Write},
    path::Path,
    process::{Command, Stdio},
};

pub struct Inputs {
    pub token: String,
    pub passphrase: String,
    pub identity: Identity,
}
pub struct Identity {
    pub fingerprint: Option<String>,
    pub email: Option<String>,
}
pub struct Prepared {
    pub fingerprint: String,
    pub public_key: String,
    pub private_key: String,
    pub location: String,
}
impl Identity {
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
            crate::progress::action("Inspecting the existing GPG signing key...");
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
        Ok(Self {
            fingerprint: key,
            email,
        })
    }
}

impl Inputs {
    pub fn read(identity: Identity) -> Result<Self> {
        let token = read_secret("CAUR_UPDATE_TOKEN", "Fine-grained PAT", false, false)?;
        let passphrase = read_secret(
            "CAUR_SIGNING_PASSPHRASE",
            "Signing-key passphrase",
            false,
            identity.fingerprint.is_none(),
        )?;
        if token.is_empty() || passphrase.is_empty() {
            bail!("empty token or passphrase is not a secure default");
        }
        Ok(Self {
            token,
            passphrase,
            identity,
        })
    }
    pub fn prepare(&self, name: &str, key_home: Option<&Path>) -> Result<Prepared> {
        let mut args: Vec<String> = vec![
            "--batch".into(),
            "--pinentry-mode".into(),
            "loopback".into(),
            "--passphrase-fd".into(),
            "0".into(),
        ];
        let mut location =
            "your existing GnuPG keyring (see gpgconf --list-dirs homedir)".to_owned();
        if let Some(home) = key_home {
            args.extend([
                "--homedir".into(),
                home.to_str().context("non-UTF8 GPG home")?.into(),
            ]);
        }
        let fingerprint = if let Some(fingerprint) = &self.identity.fingerprint {
            let mut list = args.clone();
            list.extend([
                "--with-colons".into(),
                "--list-secret-keys".into(),
                fingerprint.clone(),
            ]);
            crate::progress::action("Validating the retained GPG signing key...");
            validate_key(
                &command("gpg", &list.iter().map(String::as_str).collect::<Vec<_>>())?,
                fingerprint,
            )?;
            fingerprint.clone()
        } else {
            let key_home = key_home.context("missing checkpointed dedicated-key directory")?;
            crate::progress::action("Inspecting the dedicated GPG key directory...");
            let listing = command(
                "gpg",
                &[
                    "--homedir",
                    key_home.to_str().context("non-UTF8 GPG home")?,
                    "--with-colons",
                    "--list-secret-keys",
                ],
            )?;
            let identity = format!(
                "{name} package signing <{}>",
                self.identity
                    .email
                    .as_ref()
                    .context("missing confirmed email")?
            );
            if !listing.lines().any(|line| line.starts_with("sec:")) {
                // A nonempty partial keyring must be inspected, never silently
                // replaced by another key after an interrupted generation.
                if key_home.join("private-keys-v1.d").is_dir()
                    && fs::read_dir(key_home.join("private-keys-v1.d"))?
                        .next()
                        .is_some()
                {
                    bail!(
                        "partial private key found; inspect {} before resuming",
                        key_home.display()
                    );
                }
                let mut generate = args.clone();
                generate.extend([
                    "--quick-generate-key".into(),
                    identity.clone(),
                    "ed25519".into(),
                    "cert".into(),
                    "2y".into(),
                ]);
                crate::progress::action(
                    "Generating the two-year GPG certification key and revocation certificate...",
                );
                secret_command("gpg", &generate.iter().map(String::as_str).collect::<Vec<_>>(), self.passphrase.as_bytes(), None)
                    .with_context(|| format!("key generation failed; inspect private-key directory {} and retain any revocation certificate", key_home.display()))?;
            } else if listing
                .lines()
                .filter(|line| line.starts_with("sec:"))
                .count()
                != 1
                || !listing.lines().any(|line| {
                    line.starts_with("uid:") && line.split(':').nth(9) == Some(&identity)
                })
            {
                bail!("retained keyring does not contain exactly the confirmed repository identity; inspect {}", key_home.display());
            }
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
            validate_primary(&listing)?;
            if !listing.lines().any(|line| {
                line.starts_with("ssb:")
                    && line
                        .split(':')
                        .nth(11)
                        .is_some_and(|caps| caps.contains('s'))
            }) {
                let mut subkey = args.clone();
                subkey.extend([
                    "--quick-add-key".into(),
                    fingerprint.clone(),
                    "ed25519".into(),
                    "sign".into(),
                    "2y".into(),
                ]);
                crate::progress::action("Generating the two-year GPG signing subkey...");
                secret_command(
                    "gpg",
                    &subkey.iter().map(String::as_str).collect::<Vec<_>>(),
                    self.passphrase.as_bytes(),
                    None,
                )?;
            } else {
                crate::progress::action("Reusing the retained GPG signing subkey...");
            }
            let listing = command(
                "gpg",
                &[
                    "--homedir",
                    key_home.to_str().unwrap(),
                    "--with-colons",
                    "--list-secret-keys",
                    &fingerprint,
                ],
            )?;
            validate_key(&listing, &fingerprint)?;
            crate::config::regular(
                &key_home
                    .join("openpgp-revocs.d")
                    .join(format!("{fingerprint}.rev")),
            )?;
            location = format!(
                "{}; revocation certificate: {}/openpgp-revocs.d/{}.rev",
                key_home.display(),
                key_home.display(),
                fingerprint
            );
            fingerprint
        };
        if let Some(home) = key_home {
            location = format!(
                "{}; revocation certificate: {}/openpgp-revocs.d/{fingerprint}.rev",
                home.display(),
                home.display()
            );
        }
        confirm(&format!("Publish and trust signing fingerprint {fingerprint}.\nPrivate key remains at {location}."), false)?;
        let mut export = args.clone();
        export.extend([
            "--armor".into(),
            "--export-secret-keys".into(),
            fingerprint.clone(),
        ]);
        crate::progress::action(
            "Exporting the GPG private key securely for the protected publication environment...",
        );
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
        crate::progress::action("Exporting the GPG public signing key...");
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
fn validate_primary(listing: &str) -> Result<()> {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)?
        .as_secs();
    for line in listing.lines().filter(|line| line.starts_with("sec:")) {
        let fields: Vec<_> = line.split(':').collect();
        if fields.get(3) != Some(&"22")
            || !fields
                .get(11)
                .is_some_and(|capabilities| capabilities.contains('c'))
        {
            bail!("retained certification key does not match the dedicated Ed25519 key policy");
        }
        let expiry = fields
            .get(6)
            .and_then(|value| value.parse::<u64>().ok())
            .unwrap_or(0);
        if matches!(fields.get(1), Some(&"r") | Some(&"e")) || (expiry != 0 && expiry <= now) {
            bail!("retained certification key is expired or revoked; inspect it before resuming");
        }
    }
    Ok(())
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
                crate::progress::warning(
                    "Warning: signing key expires within 90 days; plan rotation.",
                );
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
    crate::progress::prompt(label);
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
        let error = Identity::read(Some("A".repeat(40)), None, Some("B".repeat(40)))
            .err()
            .expect("mismatching expected fingerprint must fail");
        assert!(error
            .to_string()
            .contains("--expected-fingerprint must match"));
    }

    #[test]
    fn default_key_generation_rejects_expected_fingerprint_before_secret_input() {
        let error = Identity::read(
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
