use anyhow::{bail, Context, Result};
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
};

#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct Metadata {
    pub schema_version: u32,
    pub template_version: String,
    pub created_by: String,
    pub last_upgraded_by: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Repository {
    pub schema_version: u32,
    pub github: Github,
    pub repository: Settings,
    pub updates: Schedule,
    pub retention: Retention,
    pub signing: Signing,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub website: Option<Website>,
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Github {
    pub owner: String,
    pub repository: String,
    pub default_branch: String,
    pub pages_url: String,
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Settings {
    pub database_name: String,
    pub architecture: String,
    #[serde(
        default,
        deserialize_with = "deserialize_architectures",
        skip_serializing_if = "Option::is_none"
    )]
    pub additional_architectures: Option<Vec<String>>,
}
fn deserialize_architectures<'de, D: serde::Deserializer<'de>>(
    deserializer: D,
) -> Result<Option<Vec<String>>, D::Error> {
    Vec::<String>::deserialize(deserializer).map(Some)
}
impl Settings {
    pub fn architectures(&self) -> Vec<&str> {
        std::iter::once(self.architecture.as_str())
            .chain(
                self.additional_architectures
                    .iter()
                    .flatten()
                    .map(String::as_str),
            )
            .collect()
    }
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Schedule {
    pub schedule: String,
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Retention {
    pub versions_per_package: usize,
    pub warning_budget_bytes: u64,
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Signing {
    pub fingerprint: String,
    pub public_key_file: String,
}
#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct Website {
    pub style: String,
}
#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct Package {
    pub schema_version: u32,
    pub name: String,
    pub source: Source,
    pub updates: Policy,
    pub enabled: bool,
    /// Explicit purge request; absence preserves published binaries.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub purge: bool,
    #[serde(
        default,
        deserialize_with = "deserialize_build",
        skip_serializing_if = "Option::is_none"
    )]
    pub build: Option<Build>,
}
fn deserialize_build<'de, D: serde::Deserializer<'de>>(
    deserializer: D,
) -> Result<Option<Build>, D::Error> {
    Build::deserialize(deserializer).map(Some)
}
#[derive(Debug, Serialize, Deserialize, Clone, Default)]
#[serde(try_from = "serde_yaml::Value")]
pub struct Build {
    pub network: Network,
}
impl TryFrom<serde_yaml::Value> for Build {
    type Error = String;
    fn try_from(value: serde_yaml::Value) -> std::result::Result<Self, Self::Error> {
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Fields {
            #[serde(default)]
            network: Network,
        }
        if !value.is_mapping() {
            return Err("build must be a mapping".into());
        }
        let fields: Fields = serde_yaml::from_value(value).map_err(|error| error.to_string())?;
        Ok(Self {
            network: fields.network,
        })
    }
}
#[derive(Debug, Serialize, Clone)]
#[serde(untagged)]
pub enum Network {
    All(bool),
    Stages(NetworkStages),
}
impl<'de> Deserialize<'de> for Network {
    fn deserialize<D: serde::Deserializer<'de>>(
        deserializer: D,
    ) -> std::result::Result<Self, D::Error> {
        match serde_yaml::Value::deserialize(deserializer)? {
            serde_yaml::Value::Bool(enabled) => Ok(Self::All(enabled)),
            value @ serde_yaml::Value::Mapping(_) => serde_yaml::from_value(value)
                .map(Self::Stages)
                .map_err(serde::de::Error::custom),
            _ => Err(serde::de::Error::custom(
                "build.network must be a boolean or stage mapping",
            )),
        }
    }
}
impl Default for Network {
    fn default() -> Self {
        Self::All(true)
    }
}
fn network_enabled() -> bool {
    true
}
#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct NetworkStages {
    #[serde(default = "network_enabled")]
    pub prepare: bool,
    #[serde(default = "network_enabled")]
    pub build: bool,
    #[serde(default = "network_enabled")]
    pub package: bool,
}
#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub repository: String,
    pub imported_revision: String,
    pub pkgbuild_path: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub release_archive: Option<ReleaseArchive>,
}
#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct ReleaseArchive {
    pub tag: String,
    pub asset: String,
    pub sha256: String,
    pub asset_patterns: Vec<String>,
}
#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(deny_unknown_fields)]
pub struct Policy {
    pub source: String,
    pub version_pattern: String,
    pub include_prereleases: bool,
}

pub struct Managed {
    pub root: PathBuf,
    pub metadata: Metadata,
    pub config: Repository,
    pub packages: Vec<Package>,
}

impl Repository {
    pub fn new(owner: &str, name: &str, fingerprint: &str) -> Self {
        Self {
            schema_version: 3,
            github: Github {
                owner: owner.into(),
                repository: name.into(),
                default_branch: "main".into(),
                pages_url: format!("https://{}.github.io/{name}", owner.to_ascii_lowercase()),
            },
            repository: Settings {
                database_name: name.into(),
                architecture: "x86_64".into(),
                additional_architectures: Some(vec!["aarch64".into()]),
            },
            updates: Schedule {
                schedule: "17 4 * * *".into(),
            },
            retention: Retention {
                versions_per_package: 2,
                warning_budget_bytes: 1_073_741_824,
            },
            signing: Signing {
                fingerprint: fingerprint.into(),
                public_key_file: "repository-signing-key.asc".into(),
            },
            website: Some(Website {
                style: "modern".into(),
            }),
        }
    }
    pub fn slug(&self) -> String {
        format!("{}/{}", self.github.owner, self.github.repository)
    }
    pub fn validate(&self) -> Result<()> {
        repository_schema(self.schema_version)?;
        match (self.schema_version, &self.website) {
            (1, None) => {}
            (2 | 3, Some(website))
                if matches!(
                    website.style.as_str(),
                    "modern" | "tui" | "minimalist" | "html"
                ) => {}
            (1, Some(_)) => bail!("repository schema 1 does not support website settings"),
            (2 | 3, None) => bail!("repository schema 2/3 requires website.style"),
            (2 | 3, Some(_)) => bail!("website.style must be modern, tui, minimalist, or html"),
            _ => unreachable!(),
        }
        validate_owner(&self.github.owner)?;
        validate_repo_name(&self.github.repository)?;
        validate_repo_name(&self.repository.database_name)?;
        let architectures = self.repository.architectures();
        if architectures
            .iter()
            .any(|arch| !matches!(*arch, "x86_64" | "aarch64"))
            || architectures.iter().collect::<HashSet<_>>().len() != architectures.len()
        {
            bail!("repository architectures must be unique x86_64 or aarch64 targets");
        }
        if self.schema_version < 3
            && (self.repository.architecture != "x86_64"
                || self.repository.additional_architectures.is_some())
        {
            bail!("ARM64 and additional architectures require repository schema 3");
        }
        if self.retention.versions_per_package < 2 || self.retention.warning_budget_bytes == 0 {
            bail!(
                "retention must preserve at least two versions and have a positive warning budget"
            );
        }
        if !Regex::new(r"^[A-F0-9]{40}$")?.is_match(&self.signing.fingerprint) {
            bail!("signing fingerprint must be the full 40-character uppercase fingerprint");
        }
        if self.signing.public_key_file != "repository-signing-key.asc" {
            bail!("unsupported public key filename");
        }
        validate_pages_url(
            &self.github.pages_url,
            &self.github.owner,
            &self.github.repository,
        )?;
        if self.github.default_branch.is_empty()
            || crate::command(
                "git",
                &["check-ref-format", "--branch", &self.github.default_branch],
            )
            .is_err()
        {
            bail!("invalid default branch");
        }
        let parts: Vec<_> = self.updates.schedule.split_whitespace().collect();
        if parts.len() != 5
            || parts
                .iter()
                .any(|part| !Regex::new(r"^[0-9*/,\-]+$").unwrap().is_match(part))
        {
            bail!("update schedule must be a five-field numeric cron expression");
        }
        Ok(())
    }
}

impl Managed {
    pub fn load() -> Result<Self> {
        Self::load_inner(false)
    }
    pub fn load_for_upgrade() -> Result<Self> {
        Self::load_inner(true)
    }
    fn load_inner(upgrade: bool) -> Result<Self> {
        Self::load_at(&std::env::current_dir()?, upgrade)
    }
    pub fn load_at(directory: &Path, upgrade: bool) -> Result<Self> {
        crate::dependencies(&["git"])?;
        let root = directory.canonicalize()?;
        let git_root = PathBuf::from(
            crate::command_at("git", &["rev-parse", "--show-toplevel"], &root)
                .context("run this command at the root of a managed Git repository")?
                .trim(),
        )
        .canonicalize()?;
        if root != git_root {
            bail!(
                "run this command from repository root {}",
                git_root.display()
            );
        }
        let metadata: Metadata = read(&root.join(".caur.yaml"))?;
        schema(metadata.schema_version)?;
        let version = semver::Version::parse(&metadata.template_version)?;
        semver::Version::parse(&metadata.created_by)?;
        semver::Version::parse(&metadata.last_upgraded_by)?;
        if version != semver::Version::parse(crate::TEMPLATE)?
            && version != semver::Version::parse("2.4.1")?
            && version != semver::Version::parse("2.5.0")?
            && version != semver::Version::parse("2.6.0")?
            && version != semver::Version::parse("2.8.0")?
            && version != semver::Version::parse("2.9.0")?
            && version != semver::Version::parse("1.0.0")?
            && version != semver::Version::parse("1.1.0")?
            && version != semver::Version::parse("2.0.0")?
            && !upgrade
        {
            bail!("template {version} is unsupported by this command; run caur upgrade or use an intermediate CLI for older template majors");
        }
        let config: Repository = read(&root.join("repository.yaml"))?;
        config.validate()?;
        if config.schema_version == 3 && version < semver::Version::new(2, 9, 0) {
            bail!("repository schema 3 requires template 2.9.0; run caur upgrade");
        }
        let mut packages = Vec::new();
        let mut names = HashSet::new();
        let mut sources = HashSet::new();
        let package_root = root.join("packages");
        if package_root.exists() {
            if fs::symlink_metadata(&package_root)?
                .file_type()
                .is_symlink()
            {
                bail!("packages/ must not be a symbolic link");
            }
            for entry in fs::read_dir(package_root)? {
                let entry = entry?;
                if entry.file_name() == ".gitkeep" {
                    regular(&entry.path())?;
                    continue;
                }
                if entry.file_type()?.is_symlink() {
                    bail!("package paths cannot be symbolic links");
                }
                if !entry.file_type()?.is_dir() {
                    bail!("unexpected file in packages/: {}", entry.path().display());
                }
                let package: Package = read(&entry.path().join("package.yaml"))?;
                package.validate()?;
                if package.schema_version == 3 && version < semver::Version::parse("2.0.0")? {
                    bail!("package schema 3 requires template 2.0.0; run caur upgrade");
                }
                if package.source.release_archive.is_some() && metadata.template_version == "1.0.0"
                {
                    bail!("release-archive packages require template 1.1.0; run caur upgrade");
                }
                if entry.file_name().to_str() != Some(&package.name) {
                    bail!("package directory and metadata name mismatch");
                }
                if !names.insert(package.name.clone()) {
                    bail!("duplicate package name {}", package.name);
                }
                if !sources.insert(package.source.repository.to_ascii_lowercase()) {
                    bail!("duplicate source repository {}", package.source.repository);
                }
                for file in ["PKGBUILD", ".SRCINFO"] {
                    regular(&entry.path().join(file))?;
                }
                let info = crate::package::SrcInfo::parse(&fs::read_to_string(
                    entry.path().join(".SRCINFO"),
                )?)?;
                if info.name != package.name {
                    bail!(".SRCINFO and package name mismatch: {}", package.name);
                }
                crate::package::validate_targets(&info, &config)?;
                crate::package::validate_pkgbuild(
                    &fs::read_to_string(entry.path().join("PKGBUILD"))?,
                    &info,
                )?;
                packages.push(package);
            }
        }
        packages.sort_by(|a, b| a.name.cmp(&b.name));
        Ok(Self {
            root,
            metadata,
            config,
            packages,
        })
    }
}

impl Package {
    pub fn validate(&self) -> Result<()> {
        if !matches!(self.schema_version, 1..=3) {
            bail!("unsupported package schema version {}", self.schema_version);
        }
        if self.schema_version != 3
            && (self.schema_version == 2) != self.source.release_archive.is_some()
        {
            bail!("package schema 2 requires release_archive; checkout imports use schema 1");
        }
        if self.build.is_some() && self.schema_version != 3 {
            bail!("build settings require package schema 3 and template 2.0.0");
        }
        if let Some(archive) = &self.source.release_archive {
            crate::package::validate_archive(archive)?;
        }
        validate_package_name(&self.name)?;
        if source_slug(&self.source.repository)? != self.source.repository {
            bail!("source repository must use owner/repository form");
        }
        if !Regex::new(r"^[a-f0-9]{40}$")?.is_match(&self.source.imported_revision) {
            bail!("imported_revision must be an immutable full commit SHA");
        }
        safe_relative(&self.source.pkgbuild_path)?;
        if Path::new(&self.source.pkgbuild_path)
            .file_name()
            .and_then(|p| p.to_str())
            != Some("PKGBUILD")
        {
            bail!("source path must end in PKGBUILD");
        }
        if self.updates.source != "github-releases" || self.updates.include_prereleases {
            bail!("only stable GitHub Releases are supported");
        }
        let pattern = &self.updates.version_pattern;
        let regex = Regex::new(pattern).context("invalid release version pattern")?;
        if !pattern.starts_with('^')
            || !pattern.ends_with('$')
            || regex.captures_len() != 2
            || !regex.capture_names().flatten().eq(["version"])
        {
            bail!("version_pattern must be anchored with exactly one named version capture and no other captures");
        }
        if self.purge && self.enabled {
            bail!("a purged package cannot be enabled");
        }
        Ok(())
    }
}

pub fn schema(version: u32) -> Result<()> {
    if version != 1 {
        bail!("unsupported schema version {version}; install a compatible CLI");
    }
    Ok(())
}

fn repository_schema(version: u32) -> Result<()> {
    if !matches!(version, 1..=3) {
        bail!("unsupported repository schema version {version}; install a compatible CLI");
    }
    Ok(())
}

/// Canonical host/path identity. HTTP is accepted only for informational API data,
/// never for configured publication/download endpoints.
pub fn pages_location(value: &str, api: bool) -> Result<String> {
    let location = value
        .strip_prefix("https://")
        .or_else(|| {
            if api {
                value.strip_prefix("http://")
            } else {
                None
            }
        })
        .context("Pages URL must use HTTPS")?;
    let location = if api {
        location.trim_end_matches('/')
    } else {
        location
    };
    let regex = Regex::new(
        r"^([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+)((?:/[A-Za-z0-9._~\-]+)*)$",
    )?;
    let captures = regex.captures(location)
        .context("Pages URL requires a DNS hostname and optional safe path, without credentials, ports, query, fragment, encoded paths or trailing slash")?;
    let host = captures[1].to_ascii_lowercase();
    let path = &captures[2];
    if value.len() > 2048
        || host.len() > 253
        || !host
            .rsplit('.')
            .next()
            .unwrap()
            .chars()
            .any(|c| c.is_ascii_alphabetic())
        || path.split('/').any(|part| part == "." || part == "..")
    {
        bail!("invalid Pages hostname or path");
    }
    Ok(format!("{host}{path}"))
}

pub fn validate_pages_url(value: &str, owner: &str, repository: &str) -> Result<()> {
    let location = pages_location(value, false)?;
    let host = location.split('/').next().unwrap();
    let expected = format!("{}.github.io/{repository}", owner.to_ascii_lowercase());
    if (host == "github.io" || host.ends_with(".github.io")) && location != expected {
        bail!("standard GitHub Pages URL must match https://{expected}; use the verified custom domain otherwise");
    }
    Ok(())
}
pub fn validate_repo_name(name: &str) -> Result<()> {
    if !Regex::new(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")?.is_match(name) || name.ends_with(".git") {
        bail!("invalid repository/database name {name:?}");
    }
    Ok(())
}
pub fn validate_owner(owner: &str) -> Result<()> {
    if !Regex::new(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")?.is_match(owner) {
        bail!("invalid GitHub owner");
    }
    Ok(())
}
pub fn validate_package_name(name: &str) -> Result<()> {
    if !Regex::new(r"^[a-z0-9][a-z0-9@._+\-]*$")?.is_match(name) {
        bail!("invalid Arch package name {name:?}");
    }
    Ok(())
}
pub fn source_slug(input: &str) -> Result<String> {
    let source = input
        .strip_prefix("https://github.com/")
        .unwrap_or(input)
        .trim_end_matches('/')
        .trim_end_matches(".git");
    let parts: Vec<_> = source.split('/').collect();
    if parts.len() != 2 {
        bail!("expected https://github.com/owner/repository or owner/repository");
    }
    validate_owner(parts[0])?;
    validate_repo_name(parts[1])?;
    Ok(source.to_owned())
}
pub fn safe_relative(path: &str) -> Result<()> {
    if path.is_empty()
        || path.chars().any(|c| c.is_control() || c == '\\')
        || path
            .split('/')
            .any(|p| p.is_empty() || p == "." || p == "..")
        || Path::new(path)
            .components()
            .any(|c| !matches!(c, std::path::Component::Normal(_)))
    {
        bail!("unsafe relative path {path:?}");
    }
    Ok(())
}
pub fn regular(path: &Path) -> Result<()> {
    if !fs::symlink_metadata(path)
        .with_context(|| format!("missing {}", path.display()))?
        .file_type()
        .is_file()
    {
        bail!(
            "{} must be a regular file, not a symbolic link",
            path.display()
        );
    }
    Ok(())
}
pub fn read<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T> {
    regular(path)?;
    serde_yaml::from_str(&fs::read_to_string(path)?)
        .with_context(|| format!("invalid schema in {}", path.display()))
}
pub fn write<T: Serialize>(path: &Path, value: &T) -> Result<()> {
    fs::write(path, serde_yaml::to_string(value)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn build_network_defaults_and_strict_stage_settings() {
        for input in ["{}", "network: true", "network: {}"] {
            let build: Build = serde_yaml::from_str(input).unwrap();
            match build.network {
                Network::All(enabled) => assert!(enabled),
                Network::Stages(stages) => {
                    assert!(stages.prepare && stages.build && stages.package);
                }
            }
        }
        let build: Build = serde_yaml::from_str("network:\n  build: false\n").unwrap();
        let Network::Stages(stages) = build.network else {
            panic!("expected stage policy");
        };
        assert!(stages.prepare && !stages.build && stages.package);
        for bad in [
            "[]",
            "null",
            "false",
            "network: null",
            "network: 'true'",
            "network: 1",
            "network: []",
            "network:\n  check: false",
            "network:\n  prepare: 'false'",
            "network:\n  build: null",
            "network:\n  build: true\n  build: false",
            "unknown: true",
        ] {
            assert!(serde_yaml::from_str::<Build>(bad).is_err(), "{bad}");
        }
    }
    #[test]
    fn pages_urls_support_custom_https_domains_and_paths() {
        for url in [
            "https://owner.github.io/repo",
            "https://packages.example.org",
            "https://www.merlos.org/caur-repo",
            "https://packages.example.org/releases/arch",
            "https://PACKAGES.example.org/repo",
        ] {
            validate_pages_url(url, "owner", "repo").unwrap();
        }
        for url in [
            "http://packages.example.org/repo",
            "https://packages.example.org/",
            "https://user:pass@packages.example.org/repo",
            "https://packages.example.org:443/repo",
            "https://packages.example.org/repo?x=1",
            "https://packages.example.org/repo#x",
            "https://packages.example.org/a/../repo",
            "https://packages.example.org/a/./repo",
            "https://packages.example.org/a//repo",
            "https://packages.example.org/%2e%2e/repo",
            "https://localhost/repo",
            "https://127.0.0.1/repo",
            "https://other.github.io/repo",
            "https://owner.github.io/other",
            "https://owner.github.io",
            "https://packages.example.org\\repo",
        ] {
            assert!(validate_pages_url(url, "owner", "repo").is_err(), "{url}");
        }
    }
    #[test]
    fn source_urls_are_strict() {
        assert_eq!(
            source_slug("https://github.com/user/project.git").unwrap(),
            "user/project"
        );
        for bad in [
            "https://evil.com/a/b",
            "a/b/tree/main",
            "../b",
            "a/-b",
            "a/b?x=1",
        ] {
            assert!(source_slug(bad).is_err(), "{bad}");
        }
    }
    #[test]
    fn schema_rejects_unknown_fields() {
        assert!(serde_yaml::from_str::<Metadata>("schema_version: 1\ntemplate_version: 1.0.0\ncreated_by: 1.0.0\nlast_upgraded_by: 1.0.0\nsecret: nope").is_err());
    }
    #[test]
    fn repository_schema_two_requires_a_known_website_style() {
        let mut repository = Repository::new("owner", "repo", &"A".repeat(40));
        for style in ["modern", "tui", "minimalist", "html"] {
            repository.website.as_mut().unwrap().style = style.into();
            repository.validate().unwrap();
        }
        repository.website.as_mut().unwrap().style = "unknown".into();
        assert!(repository.validate().is_err());
        repository.website = None;
        assert!(repository.validate().is_err());
        repository.schema_version = 1;
        repository.repository.additional_architectures = None;
        repository.validate().unwrap();
    }
    #[test]
    fn paths_cannot_escape() {
        for bad in [
            "/PKGBUILD",
            "../PKGBUILD",
            "foo/../PKGBUILD",
            "",
            "./PKGBUILD",
            "foo//PKGBUILD",
            "foo\\PKGBUILD",
            "foo\nPKGBUILD",
        ] {
            assert!(safe_relative(bad).is_err());
        }
        assert!(safe_relative("packaging/PKGBUILD").is_ok());
    }
    #[test]
    fn repository_architectures_are_explicit_unique_and_versioned() {
        let mut repository = Repository::new("owner", "repo", &"A".repeat(40));
        assert_eq!(repository.schema_version, 3);
        assert_eq!(repository.repository.architectures(), ["x86_64", "aarch64"]);
        repository.validate().unwrap();
        repository.repository.additional_architectures = Some(vec!["x86_64".into()]);
        assert!(repository.validate().is_err());
        repository.repository.additional_architectures = Some(vec!["arm64".into()]);
        assert!(repository.validate().is_err());
        repository.repository.additional_architectures = None;
        repository.repository.architecture = "aarch64".into();
        repository.validate().unwrap();
        repository.schema_version = 2;
        assert!(repository.validate().is_err());
        repository.repository.architecture = "x86_64".into();
        repository.validate().unwrap();
        repository.repository.additional_architectures = Some(vec![]);
        assert!(repository.validate().is_err());
        assert!(serde_yaml::from_str::<Settings>(
            "database_name: repo\narchitecture: x86_64\nadditional_architectures: null\n"
        )
        .is_err());
    }
    #[test]
    fn archive_package_schema_is_distinct_and_checkout_schema_unchanged() {
        let input = format!("schema_version: 1\nname: tool\nsource:\n  repository: owner/tool\n  imported_revision: {}\n  pkgbuild_path: PKGBUILD\nupdates:\n  source: github-releases\n  version_pattern: '^v?(?P<version>.+)$'\n  include_prereleases: false\nenabled: true\n", "a".repeat(40));
        let mut package: Package = serde_yaml::from_str(&input).unwrap();
        assert!(serde_yaml::from_str::<Package>(&format!("{input}build: null\n")).is_err());
        package.validate().unwrap();
        assert!(!serde_yaml::to_string(&package)
            .unwrap()
            .contains("release_archive"));
        package.schema_version = 2;
        assert!(package.validate().is_err());
        package.source.release_archive = Some(ReleaseArchive {
            tag: "v1".into(),
            asset: "tool-1-arch.src.tar.gz".into(),
            sha256: "b".repeat(64),
            asset_patterns: vec!["tool-*-arch.src.tar.gz".into()],
        });
        package.validate().unwrap();
        package.schema_version = 1;
        assert!(package.validate().is_err());
        package.schema_version = 3;
        package.build = Some(Build::default());
        package.validate().unwrap();
        package.source.release_archive = None;
        package.validate().unwrap();
        package.schema_version = 1;
        assert!(package.validate().is_err());
    }
}
