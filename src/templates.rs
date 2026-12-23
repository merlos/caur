use crate::{
    config::{self, Metadata, Repository},
    TEMPLATE, VERSION,
};
use anyhow::{bail, Result};
use std::{fs, path::Path};

pub const START: &str = "<!-- caur:generated:start -->";
pub const END: &str = "<!-- caur:generated:end -->";
const MAINTENANCE_START: &str = "<!-- caur:archive-maintenance:start -->";
const MAINTENANCE_END: &str = "<!-- caur:archive-maintenance:end -->";

const ARCHIVE_MIGRATION: [(&str, &str); 1] = [(
    ".caur/automation.py",
    "3fa0d898a9082c0cc575a303d0626a2356646f16",
)];
const NETWORK_BASELINES: &[&str] = &[
    "dd96591e324ca8b47aded998d68e535d8f009331",
    "e58e7f277fc802fdf3f049c008cffab9c6679e86",
];
const TEMPLATE_2_1_AUTOMATION: &str = "cd4952880754b29f492ebb6d3e19d9308f4c0b74";
const TEMPLATE_2_2_AUTOMATION: &str = "513081774a7b186c32d2d3615aff405634ec3f41";
const TEMPLATE_2_3_AUTOMATION: &[&str] = &[
    "dc3173bea92155d9d000ef12907513980b8976f4",
    "3437bd501e0a27f0b036d2ac60316c81b7568e8f",
    "513081774a7b186c32d2d3615aff405634ec3f41",
    "b86f386573696be2d8a84a775f12fed87df27ff3",
];
const TEMPLATE_2_4_AUTOMATION: &str = "9128df90d490d22692e3280e732defde49ae6d43";
const TEMPLATE_2_4_1_AUTOMATION: &str = "f22807992fd0cd313d81d48fe34f55ca0221658c";
const TEMPLATE_2_5_AUTOMATION: &str = "3887471ba5248588214cb9dfdb7fbea1c6ad7f31";
const TEMPLATE_2_6_AUTOMATION: &str = "75446fe71936373fe65890a6f840f085b74c60d1";
const TEMPLATE_2_6_STYLES: &[(&str, &str)] = &[
    (
        "templates/styles/html.css",
        "47fbf42dfac57e994581712060c25dddf6c2da75",
    ),
    (
        "templates/styles/minimalist.css",
        "bf1be7aa072c0b275e014121a48d0420453c9613",
    ),
    (
        "templates/styles/modern.css",
        "fe7845049bcce3185e47bea28a01c1338f09c9fe",
    ),
    (
        "templates/styles/tui.css",
        "801e03c1454f3bdb0496db718d97fb04a898397d",
    ),
];
const TEMPLATE_2_5_WEB_FILES: &[(&str, &str)] = &[
    (
        "templates/index.html.tmpl",
        "a5997959c24bb25f1dfe70e77f2631552833d1b3",
    ),
    (
        "templates/styles/modern.css",
        "4b51d56c3fc3f49adcdf52c2b201b53d8a73cf6b",
    ),
    (
        "templates/styles/tui.css",
        "f8339010e4fba041b1e6b175da60544e0691f82b",
    ),
    (
        "templates/styles/minimalist.css",
        "cf48c24475bd4c9acea30a3794abfca99b24035a",
    ),
    (
        "templates/styles/html.css",
        "0eee899055eb18a74bc2e1298198e3979cd26659",
    ),
];

fn migration_name(version: &str) -> &'static str {
    if version == "2.6.0" {
        "group-package-versions-2.7.0"
    } else if version == "2.5.0" {
        "workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "2.4.1" {
        "partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "2.4.0" {
        "restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "2.3.0" {
        "update-artifact-dotfiles-2.4.0+restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "2.2.0" {
        "catalog-experience-2.3.0+update-artifact-dotfiles-2.4.0+restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "2.1.0" {
        "guided-setup-styles-2.2.0+catalog-experience-2.3.0+update-artifact-dotfiles-2.4.0+restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "1.0.0" {
        "archive-assets-1.1.0+build-network-2.0.0+request-ci-2.1.0+guided-setup-styles-2.2.0+catalog-experience-2.3.0+update-artifact-dotfiles-2.4.0+restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else if version == "2.0.0" {
        "request-ci-2.1.0+guided-setup-styles-2.2.0+catalog-experience-2.3.0+update-artifact-dotfiles-2.4.0+restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    } else {
        "build-network-2.0.0+request-ci-2.1.0+guided-setup-styles-2.2.0+catalog-experience-2.3.0+update-artifact-dotfiles-2.4.0+restore-package-schema-compatibility-2.4.1+partial-update-prs-2.5.0+workflow-logs-and-readable-prs-2.6.0+group-package-versions-2.7.0"
    }
}

fn migration_preflight(repo: &config::Managed, force: bool) -> Result<()> {
    if !matches!(
        repo.metadata.template_version.as_str(),
        "1.0.0"
            | "1.1.0"
            | "2.0.0"
            | "2.1.0"
            | "2.2.0"
            | "2.3.0"
            | "2.4.0"
            | "2.4.1"
            | "2.5.0"
            | "2.6.0"
    ) {
        bail!(
            "no tested migration from {} to {}; no files changed",
            repo.metadata.template_version,
            TEMPLATE
        );
    }
    // Documentation content is not an executable compatibility boundary.
    // Regeneration repairs stale generated README content, preserving handwriting.
    check_markers(&repo.root)?;
    if repo.metadata.template_version == "2.6.0" {
        for parent in [".caur", "templates/styles"] {
            if !fs::symlink_metadata(repo.root.join(parent))?
                .file_type()
                .is_dir()
            {
                bail!("{parent} must be a real directory");
            }
        }
        for (relative, expected) in
            std::iter::once((".caur/automation.py", TEMPLATE_2_6_AUTOMATION))
                .chain(TEMPLATE_2_6_STYLES.iter().copied())
        {
            config::regular(&repo.root.join(relative))?;
            let actual = crate::command_at("git", &["hash-object", "--", relative], &repo.root)?;
            if actual.trim() != expected && !force {
                bail!("{relative} differs from the supported 2.6.0 baseline; preserve and reconcile your edits before migration {}", migration_name("2.6.0"));
            }
        }
        return Ok(());
    }
    for (relative, expected) in ARCHIVE_MIGRATION {
        let path = repo.root.join(relative);
        let parent = path.parent().unwrap();
        if !fs::symlink_metadata(parent)?.file_type().is_dir() {
            bail!(
                "migration parent {} must be a real directory",
                parent.display()
            );
        }
        config::regular(&path)?;
        let actual = crate::command_at("git", &["hash-object", "--", relative], &repo.root)?;
        let supported = if repo.metadata.template_version == "2.5.0" {
            actual.trim() == TEMPLATE_2_5_AUTOMATION
        } else if repo.metadata.template_version == "2.4.1" {
            actual.trim() == TEMPLATE_2_4_1_AUTOMATION
        } else if repo.metadata.template_version == "2.4.0" {
            actual.trim() == TEMPLATE_2_4_AUTOMATION
        } else if repo.metadata.template_version == "2.3.0" {
            TEMPLATE_2_3_AUTOMATION.contains(&actual.trim())
        } else if repo.metadata.template_version == "2.2.0" {
            actual.trim() == TEMPLATE_2_2_AUTOMATION
        } else if repo.metadata.template_version == "2.1.0" {
            actual.trim() == TEMPLATE_2_1_AUTOMATION
        } else if repo.metadata.template_version == "1.0.0" {
            actual.trim() == expected
        } else if repo.metadata.template_version == "1.1.0" {
            NETWORK_BASELINES.contains(&actual.trim())
        } else {
            actual.trim() == "aec4164f5ed6174512ed6dd6d7fd0265cb71f2e5"
        };
        if !supported && !force {
            bail!("{relative} differs from the supported {} baseline; preserve your edits and reconcile them before migration {}", repo.metadata.template_version, migration_name(&repo.metadata.template_version));
        }
    }
    for parent in [".github", ".github/workflows"] {
        if !fs::symlink_metadata(repo.root.join(parent))?
            .file_type()
            .is_dir()
        {
            bail!("{parent} must be a real directory");
        }
    }
    if matches!(
        repo.metadata.template_version.as_str(),
        "2.3.0" | "2.4.0" | "2.4.1" | "2.5.0"
    ) {
        for (relative, expected) in TEMPLATE_2_5_WEB_FILES {
            config::regular(&repo.root.join(relative))?;
            let actual = crate::command_at("git", &["hash-object", "--", relative], &repo.root)?;
            if actual.trim() != *expected && !force {
                bail!("{relative} differs from the supported {} baseline; preserve your edits and reconcile them before migration {}", repo.metadata.template_version, migration_name(&repo.metadata.template_version));
            }
        }
    }
    let workflow = repo.root.join(".github/workflows/validate.yml");
    config::regular(&workflow)?;
    let expected = if matches!(
        repo.metadata.template_version.as_str(),
        "2.1.0" | "2.2.0" | "2.3.0" | "2.4.0" | "2.4.1"
    ) {
        include_str!("../templates/baselines/validate-2.1.0.yml")
            .replace("@BRANCH@", &repo.config.github.default_branch)
    } else if repo.metadata.template_version == "2.5.0" {
        include_str!("../templates/baselines/validate-2.5.0.yml")
            .replace("@BRANCH@", &repo.config.github.default_branch)
    } else {
        include_str!("../templates/baselines/validate-2.0.0.yml")
            .replace("@BRANCH@", &repo.config.github.default_branch)
    };
    if fs::read_to_string(&workflow)? != expected && !force {
        bail!("validate.yml differs from the supported baseline; preserve and reconcile your workflow edits before migration");
    }
    let update_workflow = repo.root.join(".github/workflows/check-updates.yml");
    config::regular(&update_workflow)?;
    let expected = if repo.metadata.template_version == "2.5.0" {
        include_str!("../templates/baselines/check-updates-2.5.0.yml")
    } else if matches!(repo.metadata.template_version.as_str(), "2.4.0" | "2.4.1") {
        include_str!("../templates/baselines/check-updates-2.4.1.yml")
    } else {
        include_str!("../templates/baselines/check-updates-2.3.0.yml")
    }
    .replace("@SCHEDULE@", &repo.config.updates.schedule)
    .replace("@BRANCH@", &repo.config.github.default_branch);
    if fs::read_to_string(&update_workflow)? != expected && !force {
        bail!("check-updates.yml differs from the supported baseline; preserve and reconcile your workflow edits before migration");
    }
    let publish_workflow = repo.root.join(".github/workflows/publish.yml");
    if publish_workflow.exists() {
        let publish_workflow = repo.root.join(".github/workflows/publish.yml");
        config::regular(&publish_workflow)?;
        let expected = include_str!("../templates/baselines/publish-2.5.0.yml")
            .replace("@BRANCH@", &repo.config.github.default_branch);
        if fs::read_to_string(&publish_workflow)? != expected && !force {
            bail!("publish.yml differs from the supported baseline; preserve and reconcile your workflow edits before migration");
        }
    } else if repo.metadata.template_version == "2.5.0" {
        bail!("publish.yml is missing from the supported 2.5.0 baseline; preserve and reconcile the workflow before migration");
    }
    Ok(())
}

fn apply_archive_migration(repo: &config::Managed, force: bool) -> Result<()> {
    migration_preflight(repo, force)?;
    write_archive_migration(repo)
}

fn write_archive_migration(repo: &config::Managed) -> Result<()> {
    fs::write(repo.root.join(".caur/automation.py"), crate::AUTOMATION)?;
    fs::write(
        repo.root.join(".github/workflows/validate.yml"),
        include_str!("../templates/validate.yml")
            .replace("@BRANCH@", &repo.config.github.default_branch),
    )?;
    fs::write(
        repo.root.join(".github/workflows/check-updates.yml"),
        include_str!("../templates/check-updates.yml")
            .replace("@SCHEDULE@", &repo.config.updates.schedule)
            .replace("@BRANCH@", &repo.config.github.default_branch),
    )?;
    fs::write(
        repo.root.join(".github/workflows/publish.yml"),
        include_str!("../templates/publish.yml")
            .replace("@BRANCH@", &repo.config.github.default_branch),
    )?;
    write_web_templates(&repo.root)?;
    let docs = repo.root.join("docs/maintainers.md");
    let parent = docs.parent().unwrap();
    match fs::symlink_metadata(parent) {
        Ok(metadata) if metadata.file_type().is_dir() => {}
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => fs::create_dir(parent)?,
        _ => bail!("{} must be a real directory", parent.display()),
    }
    let previous = match fs::symlink_metadata(&docs) {
        Ok(_) => {
            config::regular(&docs)?;
            fs::read_to_string(&docs)?
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => String::new(),
        Err(error) => return Err(error.into()),
    };
    fs::write(&docs, maintenance_documentation(&previous))?;
    let mut settings: Repository = serde_yaml::from_str(&serde_yaml::to_string(&repo.config)?)?;
    settings.schema_version = 2;
    if settings.website.is_none() {
        settings.website = Some(config::Website {
            style: "modern".into(),
        });
    }
    config::write(&repo.root.join("repository.yaml"), &settings)?;
    let mut metadata = repo.metadata.clone();
    metadata.template_version = TEMPLATE.into();
    metadata.last_upgraded_by = VERSION.into();
    config::write(&repo.root.join(".caur.yaml"), &metadata)?;
    regenerate(&repo.root, &settings)?;
    Ok(())
}

fn apply_update_artifact_migration(repo: &config::Managed) -> Result<()> {
    fs::write(repo.root.join(".caur/automation.py"), crate::AUTOMATION)?;
    fs::write(
        repo.root.join(".github/workflows/check-updates.yml"),
        include_str!("../templates/check-updates.yml")
            .replace("@SCHEDULE@", &repo.config.updates.schedule)
            .replace("@BRANCH@", &repo.config.github.default_branch),
    )?;
    let mut metadata = repo.metadata.clone();
    metadata.template_version = "2.4.0".into();
    metadata.last_upgraded_by = VERSION.into();
    config::write(&repo.root.join(".caur.yaml"), &metadata)
}

fn apply_schema_compatibility_migration(repo: &config::Managed) -> Result<()> {
    fs::write(repo.root.join(".caur/automation.py"), crate::AUTOMATION)?;
    let mut metadata = repo.metadata.clone();
    metadata.template_version = "2.4.1".into();
    metadata.last_upgraded_by = VERSION.into();
    config::write(&repo.root.join(".caur.yaml"), &metadata)
}

fn apply_partial_update_migration(repo: &config::Managed) -> Result<()> {
    fs::write(repo.root.join(".caur/automation.py"), crate::AUTOMATION)?;
    fs::write(
        repo.root.join(".github/workflows/check-updates.yml"),
        include_str!("../templates/check-updates.yml")
            .replace("@SCHEDULE@", &repo.config.updates.schedule)
            .replace("@BRANCH@", &repo.config.github.default_branch),
    )?;
    let mut metadata = repo.metadata.clone();
    metadata.template_version = "2.5.0".into();
    metadata.last_upgraded_by = VERSION.into();
    config::write(&repo.root.join(".caur.yaml"), &metadata)
}

fn apply_observability_migration(repo: &config::Managed) -> Result<()> {
    fs::write(repo.root.join(".caur/automation.py"), crate::AUTOMATION)?;
    for (name, content) in [
        ("validate.yml", include_str!("../templates/validate.yml")),
        (
            "check-updates.yml",
            include_str!("../templates/check-updates.yml"),
        ),
        ("publish.yml", include_str!("../templates/publish.yml")),
    ] {
        fs::write(
            repo.root.join(".github/workflows").join(name),
            content
                .replace("@SCHEDULE@", &repo.config.updates.schedule)
                .replace("@BRANCH@", &repo.config.github.default_branch),
        )?;
    }
    write_web_templates(&repo.root)?;
    let mut metadata = repo.metadata.clone();
    metadata.template_version = TEMPLATE.into();
    metadata.last_upgraded_by = VERSION.into();
    config::write(&repo.root.join(".caur.yaml"), &metadata)?;
    regenerate(&repo.root, &repo.config)
}

fn apply_group_versions_migration(repo: &config::Managed) -> Result<()> {
    fs::write(repo.root.join(".caur/automation.py"), crate::AUTOMATION)?;
    for (name, content) in [
        ("modern.css", include_str!("../templates/styles/modern.css")),
        ("tui.css", include_str!("../templates/styles/tui.css")),
        (
            "minimalist.css",
            include_str!("../templates/styles/minimalist.css"),
        ),
        ("html.css", include_str!("../templates/styles/html.css")),
    ] {
        fs::write(repo.root.join("templates/styles").join(name), content)?;
    }
    let mut metadata = repo.metadata.clone();
    metadata.template_version = TEMPLATE.into();
    metadata.last_upgraded_by = VERSION.into();
    config::write(&repo.root.join(".caur.yaml"), &metadata)?;
    regenerate(&repo.root, &repo.config)
}

fn write_web_templates(root: &Path) -> Result<()> {
    fs::create_dir_all(root.join("templates/styles"))?;
    fs::write(
        root.join("templates/index.html.tmpl"),
        include_str!("../templates/index.html.tmpl"),
    )?;
    fs::write(
        root.join("templates/setup.sh.tmpl"),
        include_str!("../templates/setup.sh.tmpl"),
    )?;
    for (name, content) in [
        ("modern.css", include_str!("../templates/styles/modern.css")),
        ("tui.css", include_str!("../templates/styles/tui.css")),
        (
            "minimalist.css",
            include_str!("../templates/styles/minimalist.css"),
        ),
        ("html.css", include_str!("../templates/styles/html.css")),
    ] {
        fs::write(root.join("templates/styles").join(name), content)?;
    }
    Ok(())
}

fn maintenance_documentation(previous: &str) -> String {
    let template = include_str!("../templates/maintainers.md");
    let section = template
        .split_once(MAINTENANCE_START)
        .unwrap()
        .1
        .split_once(MAINTENANCE_END)
        .unwrap()
        .0
        .trim();
    let starts = previous.matches(MAINTENANCE_START).count();
    let ends = previous.matches(MAINTENANCE_END).count();
    if starts == 0 && ends == 0 {
        return format!("{previous}\n\n{MAINTENANCE_START}\n{section}\n{MAINTENANCE_END}\n");
    }
    if starts == 1 && ends == 1 {
        let start = previous.find(MAINTENANCE_START).unwrap() + MAINTENANCE_START.len();
        let end = previous.find(MAINTENANCE_END).unwrap();
        if start <= end {
            return format!("{}\n{section}\n{}", &previous[..start], &previous[end..]);
        }
    }
    // Do not make handwritten documentation or malformed optional markers a gate.
    crate::progress::warning("Warning: maintainer documentation markers are ambiguous; preserved the file unchanged. See the current caur archive/upgrade guide.");
    previous.to_owned()
}

fn change_pages_url(root: &Path, value: &str) -> Result<()> {
    let path = root.join("repository.yaml");
    config::regular(&path)?;
    let previous = fs::read_to_string(&path)?;
    let expression = regex::Regex::new(r"(?m)^([ \t]+pages_url:[ \t]*)([^\n]*)$")?;
    if expression.captures_iter(&previous).count() != 1 {
        bail!("repository.yaml must have one literal indented pages_url field; update its URL manually in a reviewed PR");
    }
    let updated = expression.replace(&previous, |capture: &regex::Captures<'_>| {
        let comment = capture[2]
            .split_once('#')
            .map(|(_, comment)| format!(" #{comment}"))
            .unwrap_or_default();
        format!("{}{value}{comment}", &capture[1])
    });
    fs::write(path, updated.as_bytes())?;
    Ok(())
}

fn upgrade_prompt(
    current: &str,
    proposed: &str,
    current_url: &str,
    proposed_url: &str,
    branch: &str,
    force: bool,
) -> String {
    let url_change = if current_url == proposed_url {
        "Keep the Pages URL in repository.yaml unchanged."
    } else {
        "Update repository.yaml with the proposed Pages URL."
    };
    let network = if semver::Version::parse(current)
        .is_ok_and(|v| v < semver::Version::new(2, 0, 0))
    {
        "  • Enable network access by default for prepare/build/package.\n    Review each package; schema 3 build.network can disable individual stages."
    } else {
        "  • Keep existing build network policies unchanged."
    };
    let focused = matches!(current, "2.3.0" | "2.4.0" | "2.4.1" | "2.5.0" | "2.6.0");
    let forced_replacement = if force && current == "2.6.0" {
        "\nWARNING: --force bypasses supported-content checks.\n  • Replace customized .caur/automation.py and style templates; review the pull-request diff.\n"
    } else if force && focused {
        "\nWARNING: --force bypasses the supported-content checks.\n  • Replace .caur/automation.py, validate.yml, check-updates.yml, publish.yml, the index template and all style templates even if customized; preserve unrelated managed files.\n  • Review the pull-request diff and reapply any required custom behavior.\n"
    } else if force {
        "\nWARNING: --force bypasses the supported-content checks.\n  • Replace .caur/automation.py, validate.yml and check-updates.yml even if customized.\n  • Review the pull-request diff and reapply any required custom behavior to the new versions.\n"
    } else {
        ""
    };
    let local_changes = if current == "2.6.0" {
        format!("  • Update managed automation, style templates and .caur.yaml; regenerate the site preview.\n  • {url_change}\n  • Preserve workflows, package metadata, build policies and the selected website style.")
    } else if current == "2.5.0" {
        format!(
            "  • Update .caur/automation.py, all workflows, web templates and .caur.yaml.\n  • Add detailed maximum-safe workflow logs, structured update-PR Markdown and a published-binary storage inventory.\n  • Keep credentials, signing diagnostics and machine-readable output suppressed.\n  • {url_change}\n  • Preserve package metadata, build policies and the selected website style."
        )
    } else if current == "2.4.1" {
        format!(
            "  • Update managed automation, all workflows, web templates and .caur.yaml.\n  • Let valid package updates open PRs even when another package fails.\n  • Add detailed maximum-safe workflow logs, structured update-PR Markdown and a published-binary storage inventory.\n  • {url_change}\n  • Preserve package metadata, build policies and the selected website style."
        )
    } else if current == "2.4.0" {
        format!(
            "  • Update managed automation, workflows, web templates and .caur.yaml.\n  • Restore package-schema compatibility, then let valid package updates open PRs before reporting failures.\n  • Add the published-binary storage inventory.\n  • {url_change}\n  • Preserve package metadata, build policies and the selected website style."
        )
    } else if focused {
        format!(
            "  • Update managed automation, workflows, web templates and .caur.yaml.\n  • Update check-updates.yml so artifacts include .SRCINFO and valid updates proceed despite package failures.\n  • Report the workflow failed after all valid PR attempts when any package failed.\n  • Add the published-binary storage inventory.\n  • {url_change}\n  • Preserve package metadata, build policies and the selected website style."
        )
    } else {
        format!(
            "  • Update .caur/automation.py and .caur.yaml.\n  • {url_change}\n  • Preserve your maintainer notes and add the new guidance.\n  • Add Quick/Manual setup tabs, reviewed copy controls and package cards.\n  • Preserve the selected website style and regenerate README and website content.\n  • Validate the updated repository.\n  • Update validate.yml: build affected packages only; no removal builds.\n  • Update check-updates.yml so artifacts include .SRCINFO and valid update PRs proceed before package failures are reported.\n{network}"
        )
    };
    format!(
        "Upgrade repository template: {current} → {proposed}

Pages URL
  Current:  {current_url}
  Proposed: {proposed_url}

Local changes
{local_changes}
  • Group retained versions under each latest package and document secure remote-archive installation.
{forced_replacement}

Git and GitHub
  • Create migration branch: {branch}
  • Commit and push the changes without force.
  • Open a pull request for your review.

No automatic merge or deployment.
DNS and GitHub Pages settings will not be changed.
"
    )
}

pub fn upgrade(
    original: &config::Managed,
    pages_url: Option<&str>,
    force: bool,
    yes: bool,
) -> Result<()> {
    // Build a proposed configuration in memory; write only after confirmation
    // and on the dedicated migration branch.
    let mut settings: Repository = serde_yaml::from_str(&serde_yaml::to_string(&original.config)?)?;
    if let Some(url) = pages_url {
        settings.github.pages_url = url.into();
        settings.validate()?;
    }
    let migration = config::Managed {
        root: original.root.clone(),
        metadata: original.metadata.clone(),
        config: settings,
        packages: original.packages.clone(),
    };
    let repo = &migration;
    crate::progress::action("Checking migration compatibility and local Git state...");
    migration_preflight(repo, force)?;
    let migration_id = migration_name(&repo.metadata.template_version);
    // A Git ref component must fit filesystem name limits even for the longest
    // historical migration path; retain the complete path in the PR summary.
    let branch_id = if migration_id.len() > 180 {
        format!("from-{}-to-{TEMPLATE}", repo.metadata.template_version)
    } else {
        migration_id.to_owned()
    };
    let branch = format!("caur/upgrade/{branch_id}");
    let branch = branch.as_str();
    crate::progress::action(
        "Verifying GitHub authentication, repository identity and migration base...",
    );
    crate::github::verify(&repo.config)?;
    crate::confirm(
        &upgrade_prompt(
            &original.metadata.template_version,
            TEMPLATE,
            &original.config.github.pages_url,
            &repo.config.github.pages_url,
            branch,
            force,
        ),
        yes,
    )?;
    let request = crate::pull_request::Request::new(original, &format!("upgrade/{branch_id}"))?;
    request.apply(|root| {
        let migration = config::Managed {
            root: root.clone(),
            metadata: repo.metadata.clone(),
            config: config::read(&root.join("repository.yaml"))?,
            packages: repo.packages.clone(),
        };
        // Preflight against the unchanged known baseline before applying the URL.
        migration_preflight(&migration, force)?;
        if repo.config.github.pages_url != original.config.github.pages_url {
            change_pages_url(root, &repo.config.github.pages_url)?;
        }
        let migration = config::Managed { config: config::read(&root.join("repository.yaml"))?, ..migration };
        crate::progress::action("Applying the migration and validating configuration/documentation...");
        if migration.metadata.template_version == "2.6.0" {
            apply_group_versions_migration(&migration)?;
        } else if migration.metadata.template_version == "2.5.0" {
            apply_observability_migration(&migration)?;
        } else if migration.metadata.template_version == "2.4.1" {
            apply_partial_update_migration(&migration)?;
            let migration = config::Managed::load_at(root, true)?;
            apply_observability_migration(&migration)?;
            if repo.config.github.pages_url != original.config.github.pages_url {
                regenerate(root, &repo.config)?;
            }
        } else if migration.metadata.template_version == "2.4.0" {
            apply_schema_compatibility_migration(&migration)?;
            let migration = config::Managed::load_at(root, true)?;
            apply_partial_update_migration(&migration)?;
            let migration = config::Managed::load_at(root, true)?;
            apply_observability_migration(&migration)?;
            if repo.config.github.pages_url != original.config.github.pages_url {
                regenerate(root, &repo.config)?;
            }
        } else if migration.metadata.template_version == "2.3.0" {
            apply_update_artifact_migration(&migration)?;
            let migration = config::Managed::load_at(root, true)?;
            apply_schema_compatibility_migration(&migration)?;
            let migration = config::Managed::load_at(root, true)?;
            apply_partial_update_migration(&migration)?;
            let migration = config::Managed::load_at(root, true)?;
            apply_observability_migration(&migration)?;
            if repo.config.github.pages_url != original.config.github.pages_url {
                regenerate(root, &repo.config)?;
            }
        } else {
            apply_archive_migration(&migration, force)?;
        }
        let updated = config::Managed::load_at(root, false)?;
        check_generated(root, &updated.config)?;
        let paths = if original.metadata.template_version == "2.6.0" {
            let mut paths = [".caur/automation.py", ".caur.yaml", "templates/styles", "site/index.html", "site/style.css"].map(String::from).to_vec();
            if repo.config.github.pages_url != original.config.github.pages_url {
                paths.extend(["repository.yaml", "README.md", "site/setup.sh", "site/packages.json"].map(String::from));
            }
            paths
        } else if matches!(original.metadata.template_version.as_str(), "2.3.0" | "2.4.0" | "2.4.1" | "2.5.0") {
            let mut paths = vec![".caur/automation.py".into(), ".github/workflows/validate.yml".into(), ".github/workflows/check-updates.yml".into(), ".github/workflows/publish.yml".into(), ".caur.yaml".into(), "templates/index.html.tmpl".into(), "templates/styles".into(), "site/index.html".into(), "site/style.css".into()];
            if repo.config.github.pages_url != original.config.github.pages_url {
                paths.extend(["repository.yaml", "README.md", "site/index.html", "site/setup.sh", "site/style.css", "site/packages.json"].map(String::from));
            }
            paths
        } else {
            [".caur/automation.py", ".github/workflows/validate.yml", "docs/maintainers.md",
                ".github/workflows/check-updates.yml", ".github/workflows/publish.yml", ".caur.yaml", "repository.yaml", "README.md", "templates/index.html.tmpl", "templates/setup.sh.tmpl",
                "templates/styles", "site/index.html", "site/setup.sh", "site/style.css", "site/packages.json"]
                .map(String::from).to_vec()
        };
        let network = if semver::Version::parse(&original.metadata.template_version).is_ok_and(|v| v < semver::Version::new(2, 0, 0)) {
            "Template 2.0.0 enables networking by default, including existing packages. Review exposure and use schema 3 build.network for offline stages. check() follows build."
        } else { "Build network policies are unchanged." };
        request.finish(&format!("Upgrade caur template to {TEMPLATE}"), &paths,
            &format!("Migrations: {migration_id}. {network} Template 2.3.0 improves the catalog, 2.4.x preserves update artifacts and compatibility, and 2.5.0 isolates package update failures. Template 2.6.0 adds maximum-safe workflow logs, structured update-PR Markdown and a published-binary storage inventory while suppressing credentials and machine-readable output. Template 2.7.0 groups package versions and adds version-specific installation guidance. Existing package metadata and the selected website style are preserved.{} DNS and GitHub Pages settings are unchanged. No merge or deployment is automatic.", if force { " --force replaced customized managed automation/workflow/template content; review the diff and reapply required custom behavior." } else { "" }))
    })
}

pub fn pages_request(repo: &config::Managed, url: &str, yes: bool) -> Result<()> {
    if url == repo.config.github.pages_url {
        crate::progress::summary(
            "Pages URL is already current.",
            &[],
            &["Nothing changed or published."],
            &[],
        );
        return Ok(());
    }
    crate::confirm(&format!("Update the configured Pages URL.\nCurrent: {}\nProposed: {url}\nRegenerate documentation, commit and push a separate branch, and create a pull request.\nDNS and GitHub Pages settings are unchanged. No automatic merge or deployment.", repo.config.github.pages_url), yes)?;
    let request = crate::pull_request::Request::new(repo, "pages-url")?;
    request.apply(|root| {
        change_pages_url(root, url)?;
        let updated = config::Managed::load_at(root, false)?;
        regenerate(root, &updated.config)?;
        check_generated(root, &updated.config)?;
        request.finish("Update Pages URL", &["repository.yaml", "README.md", "site/index.html", "site/setup.sh", "site/style.css", "site/packages.json"].map(String::from),
            &format!("Pages URL: {} → {url}. The proposed endpoint was verified with GitHub. Consumers must update their pacman Server URL after publication. DNS and GitHub Pages settings are not changed.", repo.config.github.pages_url))
    })
}

pub fn scaffold(root: &Path, config: &Repository, public_key: &str) -> Result<()> {
    config::write(
        &root.join(".caur.yaml"),
        &Metadata {
            schema_version: 1,
            template_version: TEMPLATE.into(),
            created_by: VERSION.into(),
            last_upgraded_by: VERSION.into(),
        },
    )?;
    config::write(&root.join("repository.yaml"), config)?;
    for dir in [
        "packages",
        "templates",
        "docs",
        "site",
        ".github/workflows",
        ".caur",
    ] {
        fs::create_dir_all(root.join(dir))?;
    }
    fs::write(root.join("packages/.gitkeep"), "")?;
    // Discovery allows this tracked empty-directory placeholder.
    fs::write(root.join("repository-signing-key.asc"), public_key)?;
    fs::write(root.join(".caur/automation.py"), crate::AUTOMATION)?;
    fs::write(root.join(".gitignore"), "/.caur-work/\n/__pycache__/\n")?;
    fs::write(
        root.join("templates/README.md.tmpl"),
        include_str!("../templates/README.md.tmpl"),
    )?;
    write_web_templates(root)?;
    fs::write(
        root.join("docs/maintainers.md"),
        include_str!("../templates/maintainers.md"),
    )?;
    for (name, content) in [
        ("validate.yml", include_str!("../templates/validate.yml")),
        (
            "check-updates.yml",
            include_str!("../templates/check-updates.yml"),
        ),
        ("publish.yml", include_str!("../templates/publish.yml")),
    ] {
        fs::write(
            root.join(".github/workflows").join(name),
            content
                .replace("@SCHEDULE@", &config.updates.schedule)
                .replace("@BRANCH@", &config.github.default_branch),
        )?;
    }
    fs::write(root.join("README.md"), format!("# {}\n\n{START}\n{END}\n\n## Maintainer notes\n\nSee [maintainer documentation](docs/maintainers.md).\n", config.repository.database_name))?;
    regenerate(root, config)
}
pub fn check_markers(root: &Path) -> Result<()> {
    config::regular(&root.join("README.md"))?;
    for path in [
        "templates/README.md.tmpl",
        "templates/index.html.tmpl",
        "templates/setup.sh.tmpl",
        "site/index.html",
        "site/setup.sh",
        "site/style.css",
        "site/packages.json",
    ] {
        let path = root.join(path);
        if path.exists() || path.symlink_metadata().is_ok() {
            config::regular(&path)?;
        }
    }
    for dir in ["templates", "site"] {
        let path = root.join(dir);
        if !path.is_dir() || fs::symlink_metadata(&path)?.file_type().is_symlink() {
            bail!("{} must be a real managed directory", path.display());
        }
    }
    let readme = fs::read_to_string(root.join("README.md"))?;
    replace_section(&readme, "")?;
    Ok(())
}
pub fn check_generated(root: &Path, config: &Repository) -> Result<()> {
    check_markers(root)?;
    if config.schema_version == 2 {
        let styles = root.join("templates/styles");
        if !styles.is_dir() || fs::symlink_metadata(&styles)?.file_type().is_symlink() {
            bail!("{} must be a real managed directory", styles.display());
        }
        for style in ["modern", "tui", "minimalist", "html"] {
            config::regular(&styles.join(format!("{style}.css")))?;
        }
        for path in ["templates/setup.sh.tmpl", "site/setup.sh", "site/style.css"] {
            config::regular(&root.join(path))?;
        }
    }
    let readme = fs::read_to_string(root.join("README.md"))?;
    let section = readme
        .split_once(START)
        .unwrap()
        .1
        .split_once(END)
        .unwrap()
        .0;
    if section.trim() != generated_section(root, config)?.trim() {
        bail!("README generated section contains edits or is stale; reconcile it with authoritative templates/configuration before maintenance. Handwritten content outside markers is preserved.");
    }
    Ok(())
}
pub fn replace_section(text: &str, section: &str) -> Result<String> {
    if text.matches(START).count() != 1 || text.matches(END).count() != 1 {
        bail!("README.md must contain exactly one ordered caur generated marker pair; restore markers before regeneration");
    }
    let start = text.find(START).unwrap() + START.len();
    let end = text.find(END).unwrap();
    if start > end {
        bail!("generated README markers are reversed");
    }
    Ok(format!("{}\n{}\n{}", &text[..start], section, &text[end..]))
}
pub fn instructions(config: &Repository) -> String {
    format!("Only x86_64 is supported. Obtain the expected full fingerprint through a separate maintainer-controlled channel. The download URL alone does not prove authenticity.\n\nExpected fingerprint: `{fingerprint}`\n\n```bash\ncurl --fail --silent --show-error --location \\\n  --output /tmp/repository-signing-key.asc \\\n  {url}/repository-signing-key.asc\ngpg --show-keys --with-fingerprint /tmp/repository-signing-key.asc\n```\n\n**STOP: manually compare the entire fingerprint with the independently obtained fingerprint. Do not continue if it differs.**\n\n```bash\nsudo pacman-key --add /tmp/repository-signing-key.asc\nsudo pacman-key --finger '{fingerprint}'\n```\n\n**Manually compare the full fingerprint again before locally trusting it.**\n\n```bash\nsudo pacman-key --lsign-key '{fingerprint}'\nrm /tmp/repository-signing-key.asc\n```\n\nAdd to `/etc/pacman.conf`:\n\n```ini\n[{database}]\nSigLevel = Required DatabaseRequired\nServer = {url}\n```\n\n```bash\nsudo pacman -Syy\nsudo pacman -S <package-name>\n```\n\nAfter this setup, `yay` and `paru` use the same binary repository through pacman. Never disable signature verification.\n",
        fingerprint = config.signing.fingerprint, url = config.github.pages_url, database = config.repository.database_name)
}
fn escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}
fn generated_section(root: &Path, config: &Repository) -> Result<String> {
    let setup = instructions(config);
    let mut catalog = String::new();
    let mut packages = Vec::<config::Package>::new();
    for entry in fs::read_dir(root.join("packages"))? {
        let path = entry?.path().join("package.yaml");
        if path.is_file() {
            packages.push(config::read(&path)?);
        }
    }
    packages.sort_by(|a, b| a.name.cmp(&b.name));
    for package in packages.iter().filter(|p| p.enabled) {
        catalog.push_str(&format!("- `{}` — [source](https://github.com/{}) (reviewed definition; publication pending until a successful build)\n",
            package.name, package.source.repository));
    }
    if catalog.is_empty() {
        catalog.push_str("No enabled package definitions yet.\n");
    }
    let template = fs::read_to_string(root.join("templates/README.md.tmpl"))?;
    Ok(template
        .replace("{{setup}}", &setup)
        .replace("{{catalog}}", &catalog))
}
pub fn regenerate(root: &Path, config: &Repository) -> Result<()> {
    check_markers(root)?;
    let setup = instructions(config);
    let section = generated_section(root, config)?;
    let readme = fs::read_to_string(root.join("README.md"))?;
    fs::write(root.join("README.md"), replace_section(&readme, &section)?)?;
    let site_template = fs::read_to_string(root.join("templates/index.html.tmpl"))?;
    let site = site_template
        .replace("{{database}}", &escape(&config.repository.database_name))
        .replace("{{pages_url}}", &escape(&config.github.pages_url))
        .replace("{{fingerprint}}", &escape(&config.signing.fingerprint))
        .replace("{{setup}}", &format!("<pre>{}</pre>", escape(&setup)))
        .replace(
            "{{catalog}}",
            "<p>No packages published yet. Package definitions are not the published catalog.</p>",
        )
        .replace("{{binary_inventory}}", "<details class=\"binary-inventory\"><summary>Browse published binaries — 0 binaries, 0 B</summary><p>No package binaries are currently stored.</p></details>");
    fs::write(root.join("site/index.html"), site)?;
    if config.schema_version == 2 {
        let setup = fs::read_to_string(root.join("templates/setup.sh.tmpl"))?
            .replace("{{database}}", &config.repository.database_name)
            .replace("{{pages_url}}", &config.github.pages_url)
            .replace("{{fingerprint}}", &config.signing.fingerprint);
        fs::write(root.join("site/setup.sh"), setup)?;
        let style = config.website.as_ref().unwrap().style.as_str();
        fs::write(
            root.join("site/style.css"),
            fs::read_to_string(root.join("templates/styles").join(format!("{style}.css")))?,
        )?;
    }
    fs::write(root.join("site/packages.json"), "[]\n")?;
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn upgrade_prompt_separates_urls_local_changes_and_remote_effects() {
        let prompt = upgrade_prompt(
            "1.0.0",
            "1.1.0",
            "https://merlos.github.io/caur-repo",
            "https://www.merlos.org/caur-repo",
            "caur/upgrade/archive-assets-1.1.0",
            false,
        );
        assert!(prompt.starts_with("Upgrade repository template: 1.0.0 → 1.1.0\n"));
        assert!(prompt.contains("\nPages URL\n  Current:  https://merlos.github.io/caur-repo\n  Proposed: https://www.merlos.org/caur-repo\n"));
        assert!(prompt.contains("\nLocal changes\n  • Update .caur/automation.py and .caur.yaml."));
        assert!(prompt.contains("  • Update repository.yaml with the proposed Pages URL."));
        assert!(prompt.contains(
            "\nGit and GitHub\n  • Create migration branch: caur/upgrade/archive-assets-1.1.0\n"
        ));
        assert!(prompt.contains("No automatic merge or deployment.\nDNS and GitHub Pages settings will not be changed.\n"));
        assert!(!prompt.contains("Continue?")); // The common confirmation helper adds this once.
    }
    #[test]
    fn upgrade_prompt_does_not_claim_an_unchanged_url_will_be_modified() {
        let prompt = upgrade_prompt(
            "1.0.0",
            "1.1.0",
            "https://owner.github.io/repo",
            "https://owner.github.io/repo",
            "migration-branch",
            false,
        );
        assert!(prompt.contains("Keep the Pages URL in repository.yaml unchanged."));
        assert!(!prompt.contains("Update repository.yaml with the proposed Pages URL."));
    }
    #[test]
    fn forced_upgrade_prompt_warns_about_managed_file_replacement() {
        let prompt = upgrade_prompt(
            "2.0.0",
            "2.2.0",
            "https://owner.github.io/repo",
            "https://owner.github.io/repo",
            "migration-branch",
            true,
        );
        assert!(prompt.contains("WARNING: --force bypasses the supported-content checks"));
        assert!(prompt.contains("Replace .caur/automation.py, validate.yml and check-updates.yml"));
        assert!(prompt.contains("Open a pull request for your review"));
    }
    #[test]
    fn pages_url_change_preserves_other_configuration_and_comments() {
        let temp = tempfile::tempdir().unwrap();
        let previous = "# custom configuration\ngithub:\n  owner: owner\n  pages_url: 'https://owner.github.io/repo' # keep this\nrepository:\n  database_name: repo\n";
        fs::write(temp.path().join("repository.yaml"), previous).unwrap();
        change_pages_url(temp.path(), "https://packages.example.org/repo").unwrap();
        assert_eq!(
            fs::read_to_string(temp.path().join("repository.yaml")).unwrap(),
            previous.replace(
                "'https://owner.github.io/repo'",
                "https://packages.example.org/repo"
            )
        );
    }
    #[test]
    fn migration_renders_custom_domain_consumer_urls() {
        let (_temp, mut repo) = migration_fixture();
        repo.config.github.pages_url = "https://www.merlos.org/caur-repo".into();
        change_pages_url(&repo.root, &repo.config.github.pages_url).unwrap();
        write_archive_migration(&repo).unwrap();
        let settings: Repository = config::read(&repo.root.join("repository.yaml")).unwrap();
        assert_eq!(settings.github.pages_url, repo.config.github.pages_url);
        let readme = fs::read_to_string(repo.root.join("README.md")).unwrap();
        assert!(readme.contains("Server = https://www.merlos.org/caur-repo"));
        assert!(readme.contains("https://www.merlos.org/caur-repo/repository-signing-key.asc"));
    }
    fn migration_fixture() -> (tempfile::TempDir, config::Managed) {
        let temp = tempfile::tempdir().unwrap();
        let settings = Repository::new("owner", "repo", &"A".repeat(40));
        scaffold(temp.path(), &settings, "public key fixture").unwrap();
        crate::command_at("git", &["init", "-b", "main"], temp.path()).unwrap();
        let metadata = Metadata {
            schema_version: 1,
            template_version: "1.0.0".into(),
            created_by: "1.0.0".into(),
            last_upgraded_by: "1.0.0".into(),
        };
        config::write(&temp.path().join(".caur.yaml"), &metadata).unwrap();
        let repo = config::Managed {
            root: temp.path().into(),
            metadata,
            config: settings,
            packages: vec![],
        };
        (temp, repo)
    }
    #[test]
    fn archive_migration_writes_idempotently_and_preserves_handwritten_docs() {
        let (_temp, repo) = migration_fixture();
        let readme = repo.root.join("README.md");
        fs::write(
            &readme,
            format!(
                "Custom introduction\n{}\nCustom footer\n",
                fs::read_to_string(&readme).unwrap()
            ),
        )
        .unwrap();
        write_archive_migration(&repo).unwrap();
        let first = fs::read_to_string(&readme).unwrap();
        assert!(first.starts_with("Custom introduction\n"));
        assert!(first.ends_with("Custom footer\n"));
        let metadata: Metadata = config::read(&repo.root.join(".caur.yaml")).unwrap();
        assert_eq!(metadata.template_version, TEMPLATE);
        assert_eq!(metadata.created_by, "1.0.0");
        assert_eq!(
            fs::read_to_string(repo.root.join(".caur/automation.py")).unwrap(),
            crate::AUTOMATION
        );
        write_archive_migration(&repo).unwrap();
        assert_eq!(first, fs::read_to_string(&readme).unwrap());
    }
    #[test]
    fn maintenance_documentation_accepts_older_and_custom_text() {
        for previous in [
            "# Maintainer notes\n\ncaur package add owner/project\n",
            "# My custom instructions\n\nKeep these bytes.\n\n",
            "",
        ] {
            let updated = maintenance_documentation(previous);
            assert!(updated.starts_with(previous));
            assert_eq!(updated.matches(MAINTENANCE_START).count(), 1);
            assert!(updated.contains("## Template 1.1.0 maintenance"));
            assert_eq!(maintenance_documentation(&updated), updated);
        }
    }
    #[test]
    fn malformed_optional_documentation_markers_preserve_text_without_blocking() {
        for previous in [
            format!("custom\n{MAINTENANCE_START}\nunclosed"),
            format!("{MAINTENANCE_END}\ncustom\n{MAINTENANCE_START}"),
            format!("{MAINTENANCE_START}\n{MAINTENANCE_START}\n{MAINTENANCE_END}"),
        ] {
            assert_eq!(maintenance_documentation(&previous), previous);
        }
    }
    #[test]
    fn migration_preserves_custom_maintainer_documentation_and_handles_missing_file() {
        let (_temp, repo) = migration_fixture();
        let docs = repo.root.join("docs/maintainers.md");
        let original = "# My repository\n\ncaur package add owner/project\nCustom instructions.\n";
        fs::write(&docs, original).unwrap();
        write_archive_migration(&repo).unwrap();
        let first = fs::read_to_string(&docs).unwrap();
        assert!(first.starts_with(original));
        write_archive_migration(&repo).unwrap();
        assert_eq!(fs::read_to_string(&docs).unwrap(), first);
        fs::remove_file(&docs).unwrap();
        write_archive_migration(&repo).unwrap();
        assert!(fs::read_to_string(&docs)
            .unwrap()
            .contains("## Template 1.1.0 maintenance"));
    }
    #[test]
    fn archive_migration_refuses_nonbaseline_files_without_overwriting() {
        let (_temp, repo) = migration_fixture();
        let path = repo.root.join(".caur/automation.py");
        fs::write(&path, "maintainer work\n").unwrap();
        assert!(apply_archive_migration(&repo, false)
            .unwrap_err()
            .to_string()
            .contains("differs"));
        assert_eq!(fs::read_to_string(path).unwrap(), "maintainer work\n");
        let metadata: Metadata = config::read(&repo.root.join(".caur.yaml")).unwrap();
        assert_eq!(metadata.template_version, "1.0.0");
    }
    #[test]
    fn forced_migration_replaces_modified_managed_files() {
        let (_temp, repo) = migration_fixture();
        let automation = repo.root.join(".caur/automation.py");
        let workflow = repo.root.join(".github/workflows/validate.yml");
        fs::write(&automation, "maintainer automation\n").unwrap();
        fs::write(&workflow, "maintainer workflow\n").unwrap();

        apply_archive_migration(&repo, true).unwrap();

        assert_eq!(fs::read_to_string(automation).unwrap(), crate::AUTOMATION);
        assert_eq!(
            fs::read_to_string(workflow).unwrap(),
            include_str!("../templates/validate.yml").replace("@BRANCH@", "main")
        );
    }
    #[test]
    fn maintainer_documentation_describes_secure_prompts() {
        let docs = include_str!("../templates/maintainers.md");
        assert!(docs.contains("terminal echo disabled"));
        assert!(docs.contains("requires a terminal and explicit confirmation"));
        assert!(docs.contains("unsupported, including before `init`"));
        assert!(!docs.contains("For unattended"));
    }

    #[test]
    fn regeneration_preserves_handwritten_content() {
        let text = format!("custom intro\n{START}\nold\n{END}\ncustom footer");
        assert_eq!(
            replace_section(&text, "new").unwrap(),
            format!("custom intro\n{START}\nnew\n{END}\ncustom footer")
        );
        assert!(replace_section("no markers", "x").is_err());
        assert!(replace_section(&format!("{END}{START}"), "x").is_err());
    }
    #[test]
    fn safe_consumer_instructions() {
        let config = Repository::new("owner", "repo", &"A".repeat(40));
        let text = instructions(&config);
        assert!(text.contains("SigLevel = Required DatabaseRequired"));
        assert!(text.find("STOP:").unwrap() < text.find("--lsign-key").unwrap());
        assert!(!text.contains("TrustAll"));
    }
    #[test]
    fn scaffold_and_python_documentation_are_consistent() {
        let temp = tempfile::tempdir().unwrap();
        let config = Repository::new("owner", "repo", &"A".repeat(40));
        scaffold(temp.path(), &config, "public key fixture").unwrap();
        let before = fs::read_to_string(temp.path().join("README.md")).unwrap();
        regenerate(temp.path(), &config).unwrap();
        assert_eq!(
            before,
            fs::read_to_string(temp.path().join("README.md")).unwrap()
        );
        crate::command_at("git", &["init", "-b", "main"], temp.path()).unwrap();
        let script = temp.path().join("check.py");
        fs::write(&script, "import runpy\nm=runpy.run_path('.caur/automation.py',run_name='caur_test')\nc,p=m['load']()\nm['check_docs'](c,p)\nm['check_definition_site'](c)\n").unwrap();
        crate::command_at("python3", &["check.py"], temp.path()).unwrap();
    }
}
