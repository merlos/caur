use crate::{
    command,
    config::{self, Managed, Package, Policy, Source},
    confirm,
};
use anyhow::{bail, Context, Result};
use regex::Regex;
use serde::Deserialize;
use std::{collections::BTreeMap, fs, path::Path};

#[derive(Debug, Deserialize)]
pub struct SrcInfo {
    pub name: String,
    pub version: String,
    pub description: String,
    pub architectures: Vec<String>,
    pub licenses: Vec<String>,
}
impl SrcInfo {
    pub fn parse(input: &str) -> Result<Self> {
        let mut fields: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for line in input
            .lines()
            .map(str::trim)
            .filter(|line| !line.is_empty() && !line.starts_with('#'))
        {
            let (key, value) = line
                .split_once(" = ")
                .context("malformed .SRCINFO; regenerate it in isolation")?;
            fields.entry(key.into()).or_default().push(value.into());
        }
        let one = |key: &str| -> Result<String> {
            let entries = fields
                .get(key)
                .with_context(|| format!(".SRCINFO missing {key}"))?;
            if entries.len() != 1 || entries[0].is_empty() {
                bail!(".SRCINFO requires exactly one {key}");
            }
            Ok(entries[0].clone())
        };
        let name = one("pkgname")?;
        config::validate_package_name(&name)?;
        if one("pkgbase")? != name {
            bail!("split packages or differing pkgbase are unsupported");
        }
        let version = one("pkgver")?;
        validate_version(&version)?;
        if !Regex::new(r"^[0-9]+(?:\.[0-9]+)?$")?.is_match(&one("pkgrel")?) {
            bail!("invalid pkgrel");
        }
        if fields.contains_key("epoch") {
            bail!("epoch is unsupported");
        }
        let architectures = fields.get("arch").context("missing architectures")?.clone();
        if architectures.is_empty()
            || architectures
                .iter()
                .any(|arch| arch != "any" && arch != "x86_64")
        {
            bail!("only any and x86_64 architectures are supported");
        }
        let licenses = fields.get("license").context("missing license")?.clone();
        if licenses.iter().any(String::is_empty) {
            bail!("empty license declaration");
        }
        let sources: Vec<_> = fields
            .iter()
            .filter(|(k, _)| *k == "source" || k.starts_with("source_"))
            .flat_map(|(_, v)| v)
            .collect();
        if sources.is_empty() {
            bail!("package requires declared sources");
        }
        for source in sources {
            if source.contains("git+") || source.contains("svn+") || source.contains("hg+") {
                bail!("VCS sources are unsupported");
            }
        }
        if fields
            .iter()
            .filter(|(key, _)| key.contains("sums"))
            .any(|(_, values)| values.iter().any(|value| value == "SKIP"))
        {
            bail!("SKIP integrity checks are forbidden in production definitions");
        }
        if !fields.keys().any(|key| key.contains("sums")) {
            bail!("source checksums are required");
        }
        let dependency_pattern =
            Regex::new(r"^[a-z0-9][a-z0-9@._+\-]*(?:[<>=]+[^\s]+)?(?:: .+)?$")?;
        for (key, values) in &fields {
            if matches!(
                key.as_str(),
                "depends" | "makedepends" | "checkdepends" | "optdepends"
            ) {
                for value in values {
                    if !dependency_pattern.is_match(value) {
                        bail!("invalid dependency declaration {value:?}");
                    }
                }
            }
        }
        Ok(Self {
            name,
            version,
            description: one("pkgdesc")?,
            architectures,
            licenses,
        })
    }
}
pub fn validate_version(version: &str) -> Result<()> {
    if version.is_empty()
        || version
            .chars()
            .any(|c| c.is_whitespace() || c.is_control() || matches!(c, '/' | '-' | ':'))
    {
        bail!("invalid Arch pkgver {version:?}");
    }
    Ok(())
}
pub fn validate_pkgbuild(text: &str, info: &SrcInfo) -> Result<()> {
    for field in ["pkgver", "pkgrel", "pkgname"] {
        let all = Regex::new(&format!(r"(?m)^\s*{}\s*=", field))?;
        if all.find_iter(text).count() != 1 {
            bail!("PKGBUILD needs one literal {field} assignment");
        }
    }
    let version = literal(text, "pkgver")?;
    if version != info.version {
        bail!("PKGBUILD pkgver differs from .SRCINFO");
    }
    let name = literal(text, "pkgname")?;
    if name != info.name {
        bail!("PKGBUILD pkgname differs from .SRCINFO or is computed");
    }
    if !Regex::new(r"^[0-9]+(?:\.[0-9]+)?$")?.is_match(&literal(text, "pkgrel")?) {
        bail!("pkgrel must be a literal number");
    }
    if Regex::new(r"(?m)^\s*(?:epoch\s*=|(?:function\s+)?pkgver\s*(?:\(\s*\))?\s*\{)")?
        .is_match(text)
    {
        bail!("epoch and dynamic pkgver() are unsupported");
    }
    let sources = Regex::new(r"(?ms)^\s*source(?:_x86_64)?\s*=\s*\((.*?)\)")?;
    let arrays: Vec<_> = sources.captures_iter(text).collect();
    if arrays.is_empty() {
        bail!("standard literal source arrays are required");
    }
    for capture in arrays {
        let body = &capture[1];
        if body.contains("$(") || body.contains('`') {
            bail!("computed source declarations are unsupported");
        }
        if !body.contains("$pkgver") && !body.contains("${pkgver}") {
            bail!("source URLs must derive their version from $pkgver or ${{pkgver}}");
        }
        for token in body
            .split_whitespace()
            .filter(|token| token.contains("://"))
        {
            if !token.contains("$pkgver") && !token.contains("${pkgver}") {
                bail!("each remote source must derive its version from pkgver; update manually");
            }
        }
    }
    Ok(())
}
fn literal(text: &str, field: &str) -> Result<String> {
    let regex = Regex::new(&format!(
        r#"(?m)^\s*{}\s*=\s*(?:'([^'\n]*)'|"([^"\n]*)"|([A-Za-z0-9@._+\-]+))\s*(?:#.*)?$"#,
        field
    ))?;
    let capture = regex
        .captures(text)
        .with_context(|| format!("computed or ambiguous {field}; update manually"))?;
    let value = (1..=3)
        .find_map(|i| capture.get(i))
        .context("missing literal")?
        .as_str();
    if value.contains('$') || value.contains('`') {
        bail!("computed {field} is unsupported");
    }
    Ok(value.to_owned())
}

pub fn add(repo: &Managed, source: &str, selected: Option<&str>, yes: bool) -> Result<()> {
    crate::dependencies(&["git", "gh", "python3", "docker"])?;
    let slug = config::source_slug(source)?;
    if repo
        .packages
        .iter()
        .any(|p| p.source.repository.eq_ignore_ascii_case(&slug))
    {
        bail!("source {slug} is already tracked");
    }
    crate::github::auth()?;
    let info = crate::github::api(&format!("repos/{slug}"))?;
    if info["private"] != false {
        bail!("package-definition repositories must be public");
    }
    let revision = crate::github::api(&format!(
        "repos/{slug}/commits/{}",
        info["default_branch"]
            .as_str()
            .context("source has no default branch")?
    ))?["sha"]
        .as_str()
        .context("source has no immutable commit")?
        .to_owned();
    let temp = tempfile::tempdir()?;
    let checkout = temp.path().join("source");
    command(
        "git",
        &[
            "clone",
            "--no-checkout",
            "--depth",
            "1",
            &format!("https://github.com/{slug}.git"),
            checkout.to_str().unwrap(),
        ],
    )?;
    crate::command_at(
        "git",
        &["fetch", "--depth", "1", "origin", &revision],
        &checkout,
    )?;
    crate::command_at(
        "git",
        &[
            "-c",
            "core.hooksPath=/dev/null",
            "checkout",
            "--detach",
            &revision,
        ],
        &checkout,
    )?;
    let mut candidates = Vec::new();
    find_pkgbuilds(&checkout, &checkout, &mut candidates)?;
    candidates.sort();
    let path = if let Some(selected) = selected {
        config::safe_relative(selected)?;
        if !candidates.iter().any(|p| p == selected) {
            bail!(
                "selected PKGBUILD not found; candidates: {}",
                candidates.join(", ")
            );
        }
        selected.to_owned()
    } else if candidates.len() == 1 {
        candidates[0].clone()
    } else {
        bail!("expected exactly one PKGBUILD; found {}. Review candidates and pass --pkgbuild PATH: {}", candidates.len(), candidates.join(", "));
    };
    // Inspection executes shell metadata in a disposable container, never on the host.
    let definition = checkout.join(&path).parent().unwrap().to_path_buf();
    let staging = temp.path().join("reviewed");
    copy_definition(&definition, &staging)?;
    let output = crate::automation(&["inspect", staging.to_str().unwrap()], &repo.root)?;
    let discovered: serde_json::Value =
        serde_json::from_str(&output).context("invalid isolated inspection output")?;
    let srcinfo = discovered["srcinfo"]
        .as_str()
        .context("inspection returned no .SRCINFO")?;
    let metadata = SrcInfo::parse(srcinfo)?;
    validate_pkgbuild(&fs::read_to_string(staging.join("PKGBUILD"))?, &metadata)?;
    if repo.packages.iter().any(|p| p.name == metadata.name) {
        bail!("package {} is already tracked", metadata.name);
    }
    let dest = repo.root.join("packages").join(&metadata.name);
    if dest.exists() {
        bail!(
            "{} already exists; refusing to overwrite local work",
            dest.display()
        );
    }
    let entry = Package {
        schema_version: 1,
        name: metadata.name.clone(),
        source: Source {
            repository: slug.clone(),
            imported_revision: revision.clone(),
            pkgbuild_path: path,
        },
        updates: Policy {
            source: "github-releases".into(),
            version_pattern: "^v?(?P<version>.+)$".into(),
            include_prereleases: false,
        },
        enabled: true,
        purge: false,
    };
    entry.validate()?;
    confirm(&format!("Add {} {}: {}\nArchitecture: {:?}; licenses: {:?}\nSource: {slug}@{revision}\nUpdate policy: stable GitHub Releases, strip one leading v.\nWarning: PKGBUILD code is untrusted; review the complete definition before committing.\nCreate packages/{}/ and regenerate the catalog; no commit, push, or publication.",
        metadata.name, metadata.version, metadata.description, metadata.architectures, metadata.licenses, metadata.name), yes)?;
    templates_preflight(repo)?;
    copy_definition(&staging, &dest)?;
    fs::write(dest.join(".SRCINFO"), srcinfo)?;
    config::write(&dest.join("package.yaml"), &entry)?;
    crate::templates::regenerate(&repo.root, &repo.config)?;
    Managed::load().context(
        "package was written, but validation failed; review local changes before committing",
    )?;
    println!(
        "Added {}. Review git diff, commit, and open a pull request. Nothing published.",
        entry.name
    );
    Ok(())
}
pub fn remove(
    repo: &Managed,
    name: &str,
    purge: bool,
    expected: Option<&str>,
    yes: bool,
) -> Result<()> {
    let mut entry = repo
        .packages
        .iter()
        .find(|p| p.name == name)
        .context("unknown package name")?
        .clone();
    if purge && yes && expected != Some(name) {
        bail!(
            "--purge --yes requires --confirm-purge {name}; historical artifacts are not deleted"
        );
    }
    let version = SrcInfo::parse(&fs::read_to_string(
        repo.root.join("packages").join(name).join(".SRCINFO"),
    )?)?
    .version;
    let mut versions = vec![version];
    if purge {
        crate::github::verify(&repo.config)?;
        // Published versions must be inspected rather than inferred from local definitions.
        let published = crate::automation(&["published-versions", name], &repo.root)?;
        versions.extend(serde_json::from_str::<Vec<String>>(&published)?);
        versions.sort();
        versions.dedup();
    }
    confirm(&format!("{} {name}. Affected maintained/published versions: {}.\n{}\nUpdate local metadata and catalog only; review and merge to publish.",
        if purge { "Purge" } else { "Disable" }, versions.join(", "),
        if purge { "Remove all versions from the next active database and site; historical CI artifact retention is unchanged." }
        else { "Stop updates and hide from the active catalog. Existing published binaries remain available." }), yes)?;
    if purge && !yes {
        print!("Type {name} to confirm purge: ");
        use std::io::Write;
        std::io::stdout().flush()?;
        let mut answer = String::new();
        std::io::stdin().read_line(&mut answer)?;
        if answer.trim() != name {
            bail!("purge not confirmed; no changes applied");
        }
    }
    templates_preflight(repo)?;
    entry.enabled = false;
    entry.purge |= purge;
    config::write(
        &repo.root.join("packages").join(name).join("package.yaml"),
        &entry,
    )?;
    crate::templates::regenerate(&repo.root, &repo.config)?;
    println!(
        "{} {name}; review and commit the local changes.",
        if purge {
            "Requested purge of"
        } else {
            "Disabled"
        }
    );
    Ok(())
}
fn templates_preflight(repo: &Managed) -> Result<()> {
    crate::templates::check_generated(&repo.root, &repo.config)?;
    Ok(())
}
fn find_pkgbuilds(root: &Path, path: &Path, candidates: &mut Vec<String>) -> Result<()> {
    for entry in fs::read_dir(path)? {
        let entry = entry?;
        if entry.file_name() == ".git" {
            continue;
        }
        if entry.file_type()?.is_dir() {
            find_pkgbuilds(root, &entry.path(), candidates)?;
        } else if entry.file_name() == "PKGBUILD" {
            config::regular(&entry.path())?;
            candidates.push(
                entry
                    .path()
                    .strip_prefix(root)?
                    .to_string_lossy()
                    .into_owned(),
            );
        }
    }
    Ok(())
}
fn copy_definition(source: &Path, dest: &Path) -> Result<()> {
    fs::create_dir(dest)?;
    for entry in fs::read_dir(source)? {
        let entry = entry?;
        if matches!(
            entry.file_name().to_str(),
            Some(".git" | ".SRCINFO" | "package.yaml")
        ) {
            continue;
        }
        let kind = entry.file_type()?;
        if kind.is_symlink() {
            bail!(
                "definition contains symbolic link {}; replace it with a regular file",
                entry.path().display()
            );
        }
        if kind.is_dir() {
            copy_definition(&entry.path(), &dest.join(entry.file_name()))?;
        } else if kind.is_file() {
            fs::copy(entry.path(), dest.join(entry.file_name()))?;
        } else {
            bail!("definition contains non-regular file");
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn info() -> SrcInfo {
        SrcInfo {
            name: "example".into(),
            version: "1.2".into(),
            description: "Example".into(),
            architectures: vec!["x86_64".into()],
            licenses: vec!["MIT".into()],
        }
    }
    #[test]
    fn strict_update_subset() {
        let valid = "pkgname=example\npkgver=1.2\npkgrel=1\nsource=(\"https://example.org/$pkgver/source.tar.gz\")\n";
        assert!(validate_pkgbuild(valid, &info()).is_ok());
        for text in [
            valid.replace("pkgver=1.2", "pkgver=$(date)"),
            format!("{valid}pkgver() {{ echo 1; }}"),
            format!("{valid}epoch=1"),
            valid.replace("pkgname=example", "pkgname=(example other)"),
            valid.replace("$pkgver", "1.2"),
            format!("{valid}pkgver=1.2"),
        ] {
            assert!(validate_pkgbuild(&text, &info()).is_err(), "{text}");
        }
    }
    #[test]
    fn arch_version_is_not_semver() {
        for value in ["1.2_rc1", "2026.11", "1.0+patch"] {
            assert!(validate_version(value).is_ok());
        }
        for value in ["", "v 1", "1-2", "1:2", "a/b"] {
            assert!(validate_version(value).is_err());
        }
    }
}
