use crate::{
    config::{self, Metadata, Repository},
    TEMPLATE, VERSION,
};
use anyhow::{bail, Result};
use std::{fs, path::Path};

pub const START: &str = "<!-- caur:generated:start -->";
pub const END: &str = "<!-- caur:generated:end -->";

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
    fs::write(
        root.join("templates/index.html.tmpl"),
        include_str!("../templates/index.html.tmpl"),
    )?;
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
        "site/index.html",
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
        );
    fs::write(root.join("site/index.html"), site)?;
    fs::write(root.join("site/packages.json"), "[]\n")?;
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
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
        fs::write(&script, "import runpy\nm=runpy.run_path('.caur/automation.py',run_name='caur_test')\nc,p=m['load']()\nm['check_docs'](c,p)\n").unwrap();
        crate::command_at("python3", &["check.py"], temp.path()).unwrap();
    }
}
