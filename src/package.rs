use crate::{
    config::{self, Managed, Package, Policy, ReleaseArchive, Source},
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
        let architecture_pattern = Regex::new(r"^[a-z0-9][a-z0-9_]*$")?;
        if architectures
            .iter()
            .any(|arch| !architecture_pattern.is_match(arch))
        {
            bail!("invalid architecture declaration");
        }
        if !architectures
            .iter()
            .any(|arch| matches!(arch.as_str(), "any" | "x86_64" | "aarch64"))
        {
            bail!("package must support x86_64, aarch64 or declare arch=any");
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
                key.strip_suffix("_x86_64")
                    .or_else(|| key.strip_suffix("_aarch64"))
                    .unwrap_or(key.as_str()),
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
pub fn validate_targets(info: &SrcInfo, repository: &config::Repository) -> Result<()> {
    if !info.architectures.iter().any(|arch| {
        arch == "any"
            || repository
                .repository
                .architectures()
                .contains(&arch.as_str())
    }) {
        bail!(
            "{} supports none of the configured repository architectures",
            info.name
        );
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
    let sources = Regex::new(r"(?ms)^\s*source(?:_x86_64|_aarch64)?\s*=\s*\((.*?)\)")?;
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

pub fn validate_archive(archive: &ReleaseArchive) -> Result<()> {
    if archive.tag.is_empty()
        || archive
            .tag
            .chars()
            .any(|c| c.is_whitespace() || c.is_control())
        || !Regex::new(r"^[A-Za-z0-9@._+\-]+$")?.is_match(&archive.asset)
        || !archive.asset.contains("-arch")
        || !archive.asset.ends_with(".tar.gz")
        || !Regex::new(r"^[a-f0-9]{64}$")?.is_match(&archive.sha256)
    {
        bail!("invalid release archive tag, asset filename, or SHA256");
    }
    validate_asset_patterns(&archive.asset_patterns)?;
    if !archive
        .asset_patterns
        .iter()
        .any(|p| glob_matches(p, &archive.asset))
    {
        bail!("archive asset does not match saved asset_patterns");
    }
    Ok(())
}

pub fn validate_asset_patterns(patterns: &[String]) -> Result<()> {
    let allowed = Regex::new(r"^[A-Za-z0-9@._+*?\-]+$")?;
    let mut seen = std::collections::HashSet::new();
    if patterns.is_empty() || patterns.len() > 32 {
        bail!("provide between 1 and 32 asset patterns");
    }
    for pattern in patterns {
        if pattern.len() > 256
            || !allowed.is_match(pattern)
            || !pattern.contains("-arch")
            || !pattern.ends_with(".tar.gz")
            || !seen.insert(pattern)
        {
            bail!("asset patterns must be unique basename globs containing -arch and ending .tar.gz; use * and ?");
        }
    }
    Ok(())
}

fn glob_matches(pattern: &str, name: &str) -> bool {
    let expression = pattern
        .chars()
        .map(|c| match c {
            '*' => ".*".to_owned(),
            '?' => ".".to_owned(),
            _ => regex::escape(&c.to_string()),
        })
        .collect::<String>();
    Regex::new(&format!("^{expression}$"))
        .unwrap()
        .is_match(name)
}

fn choose(candidates: &[String], yes: bool, corrective: &str) -> Result<usize> {
    if candidates.len() == 1 {
        return Ok(0);
    }
    crate::progress::suspend();
    for (index, candidate) in candidates.iter().enumerate() {
        println!("{}. {candidate}", index + 1);
    }
    use std::io::{self, IsTerminal, Write};
    if candidates.is_empty() || yes || !io::stdin().is_terminal() {
        bail!("expected one supported definition; {corrective}");
    }
    print!("Choose a definition [1-{}]: ", candidates.len());
    io::stdout().flush()?;
    let mut answer = String::new();
    io::stdin().read_line(&mut answer)?;
    let selected = answer
        .trim()
        .parse::<usize>()
        .context("enter a candidate number")?;
    if selected == 0 || selected > candidates.len() {
        bail!("invalid definition selection; no files changed");
    }
    Ok(selected - 1)
}

pub fn add(
    repo: &Managed,
    source: &str,
    selected: Option<&str>,
    patterns: &[String],
    asset: Option<&str>,
    yes: bool,
) -> Result<()> {
    crate::progress::action("Checking required tools...");
    crate::dependencies(&["git", "gh", "python3", "docker"])?;
    let slug = config::source_slug(source)?;
    if repo
        .packages
        .iter()
        .any(|p| p.source.repository.eq_ignore_ascii_case(&slug))
    {
        bail!("source {slug} is already tracked");
    }
    crate::progress::action("Checking GitHub authentication...");
    crate::github::auth()?;
    crate::progress::action(&format!("Checking public upstream repository {slug}..."));
    let info = crate::github::api(&format!("repos/{slug}"))?;
    if info["private"] != false {
        bail!("package-definition repositories must be public");
    }
    if !patterns.is_empty() {
        validate_asset_patterns(patterns)?;
    }
    if !patterns.is_empty() || asset.is_some() {
        return add_archive(repo, &slug, selected, patterns, asset, yes);
    }
    let temp = tempfile::tempdir()?;
    let (checkout, revision, candidates) = checkout_source(&slug, &info, temp.path(), false)?;
    if candidates.is_empty() {
        crate::progress::action(
            "No checkout PKGBUILD found; switching to Arch release archives...",
        );
        return add_archive(repo, &slug, selected, patterns, asset, yes);
    }
    let path = select_definition(&candidates, selected, yes)?;
    // Inspection executes shell metadata in a disposable container, never on the host.
    let definition = checkout.join(&path).parent().unwrap().to_path_buf();
    let staging = temp.path().join("reviewed");
    crate::progress::action(&format!("Staging {path:?} and its supporting files..."));
    copy_definition(&definition, &staging)?;
    crate::progress::action("Inspecting package metadata in an isolated Arch container...");
    let output =
        crate::automation_with_progress(&["inspect", staging.to_str().unwrap()], &repo.root)?;
    let discovered: serde_json::Value =
        serde_json::from_str(&output).context("invalid isolated inspection output")?;
    let srcinfo = discovered["srcinfo"]
        .as_str()
        .context("inspection returned no .SRCINFO")?;
    let metadata = SrcInfo::parse(srcinfo)?;
    validate_targets(&metadata, &repo.config)?;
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
        schema_version: if semver::Version::parse(&repo.metadata.template_version)?
            >= semver::Version::parse("2.0.0")?
        {
            3
        } else {
            1
        },
        name: metadata.name.clone(),
        source: Source {
            repository: slug.clone(),
            imported_revision: revision.clone(),
            pkgbuild_path: path,
            release_archive: None,
        },
        updates: Policy {
            source: "github-releases".into(),
            version_pattern: "^v?(?P<version>.+)$".into(),
            include_prereleases: false,
        },
        enabled: true,
        purge: false,
        build: None,
    };
    entry.validate()?;
    confirm(&format!("Add {} {}: {}\nArchitecture: {}\nLicenses: {}\nSource: {slug}@{revision}\nUpdate policy: stable GitHub Releases, strip one leading v.\nBuild network: enabled by default on template 2.0.0 and newer; configure package schema 3 build.network to restrict stages.\nWarning: PKGBUILD code is untrusted; review the recipe and sources in the PR.\nCreate packages/{}/, regenerate the catalog, commit and push a separate branch, and create a pull request.\nNothing is published until merge and successful publication.",
        metadata.name, metadata.version, metadata.description, metadata.architectures.join(", "), metadata.licenses.join(", "), metadata.name), yes)?;
    templates_preflight(repo)?;
    let request = crate::pull_request::Request::new(repo, "package/add")?;
    request.apply(|root| {
    let repo = Managed::load_at(root, false)?;
    let dest = root.join("packages").join(&entry.name);
    crate::progress::action(&format!(
        "Writing reviewed definition to packages/{}/...",
        metadata.name
    ));
    copy_definition(&staging, &dest)?;
    fs::write(dest.join(".SRCINFO"), srcinfo)?;
    config::write(&dest.join("package.yaml"), &entry)?;
    crate::progress::action("Regenerating documentation and validating the managed repository...");
    crate::templates::regenerate(&repo.root, &repo.config)?;
    Managed::load_at(root, false)?;
    crate::templates::check_generated(root, &repo.config)?;
    request.finish(&format!("Add {}", entry.name), &crate::pull_request::package_paths(&entry.name),
        "Add the reviewed package definition. PR CI verifies checksums, metadata and one clean isolated build of the affected package.")
    })
}

fn checkout_source(
    slug: &str,
    info: &serde_json::Value,
    temp: &Path,
    checking: bool,
) -> Result<(std::path::PathBuf, String, Vec<String>)> {
    let command = if checking {
        crate::check_command_at
    } else {
        crate::package_command_at
    };
    crate::progress::action("Resolving the upstream default branch to an immutable commit...");
    let revision = crate::github::api(&format!(
        "repos/{slug}/commits/{}",
        info["default_branch"]
            .as_str()
            .context("source has no default branch")?
    ))?["sha"]
        .as_str()
        .context("source has no immutable commit")?
        .to_owned();
    if !Regex::new(r"^[a-f0-9]{40}$")?.is_match(&revision) {
        bail!("source returned an invalid immutable commit");
    }
    let checkout = temp.join("source");
    crate::progress::action(&format!("Cloning {slug} into temporary staging..."));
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
        Path::new("."),
    )?;
    crate::progress::action(&format!("Fetching pinned upstream commit {revision}..."));
    command(
        "git",
        &["fetch", "--depth", "1", "origin", &revision],
        &checkout,
    )?;
    crate::progress::action("Checking out the pinned commit with Git hooks disabled...");
    command(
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
    crate::progress::action("Searching the checkout recursively for PKGBUILD files...");
    find_pkgbuilds(&checkout, &checkout, &mut candidates)?;
    candidates.sort();
    Ok((checkout, revision, candidates))
}

fn select_definition(candidates: &[String], selected: Option<&str>, yes: bool) -> Result<String> {
    if let Some(selected) = selected {
        config::safe_relative(selected)?;
        if !candidates.iter().any(|p| p == selected) {
            bail!(
                "selected PKGBUILD not found; candidates: {}",
                candidates.join(", ")
            );
        }
        Ok(selected.to_owned())
    } else {
        Ok(candidates[choose(candidates, yes, "select --pkgbuild PATH")?].clone())
    }
}

#[derive(Deserialize)]
struct ArchiveDefinition {
    directory: String,
    pkgbuild_path: String,
    srcinfo: String,
    name: String,
    archive: ReleaseArchive,
}
#[derive(Deserialize)]
struct ArchiveDiscovery {
    definitions: Vec<ArchiveDefinition>,
    warnings: Vec<String>,
    revision: String,
}

/// No managed checkout, request lock, confirmation, or GitHub write operations.
pub fn check(
    source: Option<&str>,
    local: Option<&Path>,
    selected: Option<&str>,
    patterns: &[String],
    asset: Option<&str>,
    build: bool,
) -> Result<()> {
    crate::progress::action("Checking package compatibility prerequisites...");
    let slug = source.map(config::source_slug).transpose()?;
    if let Some(path) = selected {
        config::safe_relative(path)?;
    }
    if !patterns.is_empty() {
        validate_asset_patterns(patterns)?;
    }
    crate::dependencies(&["python3", "docker"])?;
    let temp = tempfile::tempdir()?;
    let staging = temp.path().join("reviewed");
    let identity;
    let definition_path;
    if let Some(directory) = local {
        config::regular(&directory.join("PKGBUILD"))?;
        crate::progress::action("Copying the local definition into private temporary staging...");
        copy_definition(directory, &staging)?;
        identity = directory.display().to_string();
        definition_path = "PKGBUILD".to_owned();
    } else {
        let slug = slug.context("provide a public source repository or --directory")?;
        crate::dependencies(&["git", "gh"])?;
        crate::progress::action("Checking GitHub authentication for read-only source access...");
        crate::github::auth()?;
        crate::progress::action(&format!("Checking public upstream repository {slug}..."));
        let info = crate::github::api(&format!("repos/{slug}"))?;
        if info["private"] != false
            || info["full_name"].as_str().map(str::to_ascii_lowercase)
                != Some(slug.to_ascii_lowercase())
        {
            bail!("source repository identity or public visibility does not match {slug}");
        }
        let archive = !patterns.is_empty() || asset.is_some();
        let checkout = if archive {
            None
        } else {
            Some(checkout_source(&slug, &info, temp.path(), true)?)
        };
        if let Some((checkout, revision, candidates)) =
            checkout.as_ref().filter(|(_, _, paths)| !paths.is_empty())
        {
            // A check must never guess or prompt when several definitions exist.
            definition_path = select_definition(candidates, selected, true)?;
            copy_definition(checkout.join(&definition_path).parent().unwrap(), &staging)?;
            identity = format!("{slug}@{revision}");
        } else {
            let destination = temp.path().join("archives");
            let encoded = serde_json::to_string(patterns)?;
            let mut args = vec![
                "archive-discover",
                &slug,
                "--destination",
                destination.to_str().context("non-UTF8 staging path")?,
                "--asset-patterns",
                &encoded,
            ];
            if let Some(asset) = asset {
                args.extend(["--asset", asset]);
            }
            crate::progress::action(
                "Discovering supported definitions in stable release archives...",
            );
            let output = crate::automation_with_progress(&args, temp.path())?;
            let mut discovery: ArchiveDiscovery = serde_json::from_str(&output)?;
            for warning in &discovery.warnings {
                crate::progress::warning(&crate::progress::sanitize(&format!(
                    "Unsupported archive definition: {warning}"
                )));
            }
            if let Some(path) = selected {
                discovery.definitions.retain(|d| d.pkgbuild_path == path);
            }
            let labels: Vec<_> = discovery
                .definitions
                .iter()
                .map(|d| format!("{}: {}", d.archive.asset, d.pkgbuild_path))
                .collect();
            let index = choose(&labels, true, "select --asset NAME and --pkgbuild PATH")?;
            let definition = &discovery.definitions[index];
            validate_archive(&definition.archive)?;
            if !Regex::new(r"^[a-f0-9]{40}$")?.is_match(&discovery.revision) {
                bail!("archive returned an invalid immutable commit");
            }
            let directory = archive_directory(&destination, &definition.directory)?;
            config::safe_relative(&definition.pkgbuild_path)?;
            config::regular(&directory.join("PKGBUILD"))?;
            let info = SrcInfo::parse(&definition.srcinfo)?;
            validate_pkgbuild(&fs::read_to_string(directory.join("PKGBUILD"))?, &info)?;
            copy_definition(directory, &staging)?;
            definition_path = definition.pkgbuild_path.clone();
            identity = format!(
                "{slug}@{} ({})",
                discovery.revision, definition.archive.asset
            );
        }
    }
    crate::progress::action(if build {
        "Checking isolated metadata, source checksums, and a clean build..."
    } else {
        "Checking isolated metadata and declared source checksums..."
    });
    let output = crate::automation_helper(
        include_str!("package_check.py"),
        &[
            staging.to_str().context("non-UTF8 definition path")?,
            if build { "build" } else { "sources" },
        ],
        temp.path(),
    )?;
    let result: serde_json::Value = serde_json::from_str(&output)?;
    let info = SrcInfo::parse(
        result["srcinfo"]
            .as_str()
            .context("check returned no isolated .SRCINFO")?,
    )?;
    validate_pkgbuild(&fs::read_to_string(staging.join("PKGBUILD"))?, &info)?;
    if result["sources_verified"] != true || result["built"] != build {
        bail!("isolated check did not verify the requested checks");
    }
    let package = crate::progress::sanitize(&format!("{} {}", info.name, info.version));
    let identity = crate::progress::sanitize(&identity);
    let definition_path = crate::progress::sanitize(&definition_path);
    crate::progress::summary(
        "Package compatibility checks passed.",
        &[
            ("Package", &package),
            ("Source", &identity),
            ("Definition", &definition_path),
            ("Checks", if build { "Metadata, source integrity, clean isolated build" } else { "Metadata and source integrity; build not requested" }),
        ],
        &[
            "Source checkout unchanged. No commit, push, PR, signing, or publication.",
            "Source and build checks cover the native Linux target, not every declared architecture.",
            "Version-dependent source structure checked; future releases and upstream recipe changes are not guaranteed.",
        ],
        if build { &[] } else { &["Run again with --build to verify a clean isolated build."] },
    );
    Ok(())
}

fn archive_directory<'a>(destination: &Path, directory: &'a str) -> Result<&'a Path> {
    let directory = Path::new(directory);
    let relative = directory
        .strip_prefix(destination)
        .context("archive returned an unsafe definition path")?;
    let mut checked = destination.to_path_buf();
    for component in relative.components() {
        if !matches!(component, std::path::Component::Normal(_)) {
            bail!("unsafe archive definition directory");
        }
        checked.push(component);
        if !fs::symlink_metadata(&checked)?.file_type().is_dir() {
            bail!("archive definition path contains a symlink or non-directory");
        }
    }
    Ok(directory)
}

fn add_archive(
    repo: &Managed,
    slug: &str,
    selected: Option<&str>,
    patterns: &[String],
    asset: Option<&str>,
    yes: bool,
) -> Result<()> {
    if !matches!(
        repo.metadata.template_version.as_str(),
        "1.1.0"
            | "2.0.0"
            | "2.1.0"
            | "2.2.0"
            | "2.3.0"
            | "2.4.0"
            | "2.4.1"
            | "2.5.0"
            | "2.6.0"
            | "2.7.0"
            | "2.8.0"
            | "2.9.0"
            | "2.10.0"
    ) {
        bail!("release-archive imports require template 1.1.0 or newer; run caur upgrade and review/merge its PR first");
    }
    let temp = tempfile::tempdir()?;
    let destination = temp.path().join("archives");
    let encoded = serde_json::to_string(patterns)?;
    let mut args = vec![
        "archive-discover",
        slug,
        "--destination",
        destination.to_str().context("non-UTF8 staging path")?,
        "--asset-patterns",
        &encoded,
    ];
    if let Some(asset) = asset {
        args.extend(["--asset", asset]);
    }
    crate::progress::action(&format!(
        "Discovering Arch definitions in stable releases for {slug}..."
    ));
    let output = crate::automation_with_progress(&args, &repo.root)?;
    let mut discovery: ArchiveDiscovery = serde_json::from_str(&output)?;
    crate::progress::suspend();
    for warning in &discovery.warnings {
        crate::progress::warning(&format!(
            "Warning: unsupported archive definition: {warning}"
        ));
    }
    if let Some(path) = selected {
        config::safe_relative(path)?;
        discovery.definitions.retain(|d| d.pkgbuild_path == path);
    }
    let labels: Vec<_> = discovery
        .definitions
        .iter()
        .map(|d| format!("{}: {} ({})", d.archive.asset, d.pkgbuild_path, d.name))
        .collect();
    let index = choose(&labels, yes, "select --asset NAME and --pkgbuild PATH")?;
    let definition = &discovery.definitions[index];
    let directory = archive_directory(&destination, &definition.directory)?;
    let metadata = SrcInfo::parse(&definition.srcinfo)?;
    validate_targets(&metadata, &repo.config)?;
    validate_pkgbuild(&fs::read_to_string(directory.join("PKGBUILD"))?, &metadata)?;
    if repo.packages.iter().any(|p| p.name == metadata.name) {
        bail!("package {} is already tracked", metadata.name);
    }
    let dest = repo.root.join("packages").join(&metadata.name);
    if dest.exists() || dest.symlink_metadata().is_ok() {
        bail!(
            "{} already exists; refusing to overwrite local work",
            dest.display()
        );
    }
    let entry = Package {
        schema_version: if semver::Version::parse(&repo.metadata.template_version)?
            >= semver::Version::parse("2.0.0")?
        {
            3
        } else {
            2
        },
        name: metadata.name.clone(),
        source: Source {
            repository: slug.into(),
            imported_revision: discovery.revision,
            pkgbuild_path: definition.pkgbuild_path.clone(),
            release_archive: Some(definition.archive.clone()),
        },
        updates: Policy {
            source: "github-releases".into(),
            version_pattern: "^v?(?P<version>.+)$".into(),
            include_prereleases: false,
        },
        enabled: true,
        purge: false,
        build: None,
    };
    entry.validate()?;
    let archive = entry.source.release_archive.as_ref().unwrap();
    confirm(&format!("Add {} {} from {slug} release {}.\nAsset: {}\nSHA256: {}\nDefinition: {}\nPatterns:\n  • {}\nArchitecture: {}\nLicenses: {}\nBuild network: enabled by default on template 2.0.0 and newer; configure package schema 3 build.network to restrict stages.\nReview the untrusted recipe and sources in the PR.\ncaur will commit, push a separate branch and create a pull request. Nothing is published yet.",
        metadata.name, metadata.version, archive.tag, archive.asset, archive.sha256,
        entry.source.pkgbuild_path, archive.asset_patterns.join("\n  • "), metadata.architectures.join(", "), metadata.licenses.join(", ")), yes)?;
    templates_preflight(repo)?;
    let request = crate::pull_request::Request::new(repo, "package/add")?;
    request.apply(|root| {
    let repo = Managed::load_at(root, false)?;
    let dest = root.join("packages").join(&entry.name);
    crate::progress::action(&format!(
        "Writing reviewed definition to packages/{}/...",
        metadata.name
    ));
    copy_definition(directory, &dest)?;
    fs::write(dest.join(".SRCINFO"), &definition.srcinfo)?;
    config::write(&dest.join("package.yaml"), &entry)?;
    crate::progress::action("Regenerating documentation and validating the managed repository...");
    crate::templates::regenerate(&repo.root, &repo.config)?;
    Managed::load_at(root, false)?;
    crate::templates::check_generated(root, &repo.config)?;
    request.finish(&format!("Add {}", entry.name), &crate::pull_request::package_paths(&entry.name),
        "Add the archive-derived package definition with immutable onboarding provenance. PR CI verifies checksums, metadata and one clean isolated build of the affected package.")
    })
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
        crate::progress::action(
            "Verifying GitHub identity and inspecting published versions before purge...",
        );
        crate::github::verify(&repo.config)?;
        // Published versions must be inspected rather than inferred from local definitions.
        let published = crate::automation(&["published-versions", name], &repo.root)?;
        versions.extend(serde_json::from_str::<Vec<String>>(&published)?);
        versions.sort();
        versions.dedup();
    }
    confirm(&format!("{} {name}\nVersions: {}\nAfter this PR is merged and published:\n{}\nAlready-installed copies are unaffected.\ncaur will validate the change, commit and push a separate branch, and create a pull request.\nNothing changes in the live repository yet.",
        if purge { "Purge" } else { "Disable" }, versions.join(", "),
        if purge { "  Remove the package from the website and pacman repository.\n  Remove all downloadable versions and their signatures.\n  Old GitHub Actions artifacts are not deleted." }
        else { "  Stop updates and hide the package from the website catalog.\n  Existing published binaries remain available." }), yes)?;
    crate::progress::action(
        "Checking generated documentation before updating local package metadata...",
    );
    templates_preflight(repo)?;
    let request = crate::pull_request::Request::new(repo, "package/remove")?;
    request.apply(|root| {
    let repo = Managed::load_at(root, false)?;
    entry.enabled = false;
    entry.purge |= purge;
    config::write(
        &repo.root.join("packages").join(name).join("package.yaml"),
        &entry,
    )?;
    crate::progress::action("Regenerating the local package catalog and documentation...");
    crate::templates::regenerate(&repo.root, &repo.config)?;
    Managed::load_at(root, false)?;
    crate::templates::check_generated(root, &repo.config)?;
    request.finish(&format!("{} {name}", if purge { "Purge" } else { "Disable" }),
        &crate::pull_request::package_paths(name),
        if purge { "After merge and successful publication, remove all downloadable versions, signatures, pacman database entries and website catalog entries. Already-installed copies and old GitHub Actions artifacts are unaffected." }
        else { "After merge and successful publication, stop updates and hide the package from the website catalog. Existing published binaries remain available." })
    })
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
    fn metadata(arches: &[&str]) -> String {
        format!(
            "pkgbase = example\npkgname = example\npkgver = 1.2\npkgrel = 1\npkgdesc = Example\nlicense = MIT\nsource = https://example.org/1.2.tar.gz\nsha256sums = {}\n{}",
            "a".repeat(64),
            arches.iter().map(|arch| format!("arch = {arch}\n")).collect::<String>()
        )
    }
    #[test]
    fn accepts_multi_arch_definitions_without_rewriting_architectures() {
        for arches in [
            vec!["x86_64"],
            vec!["aarch64"],
            vec!["any"],
            vec!["x86_64", "aarch64"],
            vec!["aarch64", "armv7h", "x86_64"],
        ] {
            let parsed = SrcInfo::parse(&metadata(&arches)).unwrap();
            assert_eq!(parsed.architectures, arches);
        }
        for arches in [
            vec![],
            vec!["i686", "armv7h"],
            vec!["x86_64", "bad arch"],
            vec!["x86_64", "../aarch64"],
            vec!["x86_64", ""],
        ] {
            assert!(SrcInfo::parse(&metadata(&arches)).is_err(), "{arches:?}");
        }
    }
    #[test]
    fn validates_x86_64_specific_dependencies() {
        let text = metadata(&["x86_64", "aarch64"]);
        assert!(SrcInfo::parse(&format!("{text}depends_x86_64 = openssl>=3\n")).is_ok());
        assert!(SrcInfo::parse(&format!("{text}depends_x86_64 = bad dependency\n")).is_err());
        assert!(SrcInfo::parse(&format!("{text}depends_aarch64 = bad dependency\n")).is_err());
    }
    #[test]
    fn validates_arm_sources_and_configured_targets() {
        let info = SrcInfo::parse(&metadata(&["aarch64"])).unwrap();
        let text = "pkgname=example\npkgver=1.2\npkgrel=1\nsource_aarch64=(\"https://example.org/$pkgver.tar.gz\")\n";
        validate_pkgbuild(text, &info).unwrap();
        let mut repository = config::Repository::new("owner", "repo", &"A".repeat(40));
        validate_targets(&info, &repository).unwrap();
        repository.repository.additional_architectures = None;
        assert!(validate_targets(&info, &repository).is_err());
    }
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
    fn archive_patterns_are_portable_and_constrained() {
        for valid in [
            "*-arch*.tar.gz",
            "agenthub-*-arch.src.tar.gz",
            "tool-?-arch-source.tar.gz",
        ] {
            validate_asset_patterns(&[valid.into()]).unwrap();
        }
        for bad in [
            "*.tar.gz",
            "../*-arch.tar.gz",
            "*-arch*.tar.gz.sha256",
            "[ab]-arch.tar.gz",
            "https://example/-arch.tar.gz",
            "a -arch.tar.gz",
        ] {
            assert!(validate_asset_patterns(&[bad.into()]).is_err(), "{bad}");
        }
        assert!(
            validate_asset_patterns(&["*-arch.tar.gz".into(), "*-arch.tar.gz".into()]).is_err()
        );
        assert!(glob_matches(
            "agenthub-*-arch.src.tar.gz",
            "agenthub-0.2.0-1-arch.src.tar.gz"
        ));
        assert!(!glob_matches(
            "*-arch*.tar.gz",
            "agenthub-arch.tar.gz.sha256"
        ));
    }
    #[test]
    fn archive_provenance_must_match_policy() {
        let mut archive = ReleaseArchive {
            tag: "v0.2.0".into(),
            asset: "agenthub-0.2.0-1-arch.src.tar.gz".into(),
            sha256: "a".repeat(64),
            asset_patterns: vec!["agenthub-*-arch.src.tar.gz".into()],
        };
        validate_archive(&archive).unwrap();
        archive.asset_patterns = vec!["other-*-arch.src.tar.gz".into()];
        assert!(validate_archive(&archive).is_err());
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
