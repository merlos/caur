//! Maintenance requests are isolated from the accepted default-branch checkout.
use crate::config::Managed;
use anyhow::{bail, Context, Result};
use std::{fs, path::PathBuf};

pub struct Maintenance {
    lock: PathBuf,
}

impl Maintenance {
    pub fn start(repo: &Managed, pages_url: Option<&str>) -> Result<Self> {
        crate::progress::action("Checking authentication and local default-branch state...");
        let mut settings = crate::config::read(&repo.root.join("repository.yaml"))?;
        if let Some(url) = pages_url {
            let config: &mut crate::config::Repository = &mut settings;
            config.github.pages_url = url.into();
            config.validate()?;
        }
        crate::github::verify(&settings)?;
        let common = crate::command_at("git", &["rev-parse", "--git-common-dir"], &repo.root)?;
        let lock = repo.root.join(common.trim()).join("caur-maintenance.lock");
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&lock)
            .context("maintenance is already running, or its lock survived an interruption; inspect the Git caur-maintenance.lock before removing it")?;
        let guard = Self { lock };
        if !crate::command_at(
            "git",
            &["status", "--porcelain", "--untracked-files=all"],
            &repo.root,
        )?
        .trim()
        .is_empty()
        {
            bail!("maintenance requires a clean working tree; preserve your changes first (no automatic stash or reset)");
        }
        let base = &repo.config.github.default_branch;
        if crate::command_at("git", &["branch", "--show-current"], &repo.root)?.trim() != base {
            bail!("maintenance must start on {base}; switch there after preserving your work");
        }
        crate::progress::action("Fetching the accepted default branch...");
        crate::command_at(
            "git",
            &[
                "fetch",
                "--no-tags",
                "origin",
                &format!("refs/heads/{base}"),
            ],
            &repo.root,
        )?;
        // Fetch into FETCH_HEAD, never overwrite a divergent local branch.
        let remote = crate::command_at("git", &["rev-parse", "FETCH_HEAD"], &repo.root)?;
        crate::command_at("git", &["merge-base", "--is-ancestor", "HEAD", remote.trim()], &repo.root)
            .context("local default branch has unmerged or divergent commits; reconcile them before maintenance")?;
        crate::command_at(
            "git",
            &[
                "-c",
                "core.hooksPath=/dev/null",
                "merge",
                "--ff-only",
                remote.trim(),
            ],
            &repo.root,
        )?;
        Ok(guard)
    }
}

impl Drop for Maintenance {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.lock);
    }
}

pub struct Request {
    pub root: PathBuf,
    branch: String,
    base: String,
    slug: String,
    original: PathBuf,
}

impl Request {
    /// Call only after the operation's single confirmation.
    pub fn new(repo: &Managed, operation: &str) -> Result<Self> {
        if crate::command_at("git", &["branch", "--show-current"], &repo.root)?.trim()
            != repo.config.github.default_branch
            || !crate::command_at(
                "git",
                &["status", "--porcelain", "--untracked-files=all"],
                &repo.root,
            )?
            .trim()
            .is_empty()
        {
            bail!("local default-branch state changed during confirmation; preserve your work and retry");
        }
        let base_commit = crate::command_at("git", &["rev-parse", "FETCH_HEAD"], &repo.root)?;
        if crate::command_at("git", &["rev-parse", "HEAD"], &repo.root)?.trim()
            != base_commit.trim()
        {
            bail!(
                "local HEAD changed after synchronization; retry from the accepted default branch"
            );
        }
        let directory = tempfile::Builder::new().prefix("caur-request-").tempdir()?;
        let suffix = directory.path().file_name().unwrap().to_string_lossy();
        let branch = format!("caur/{operation}/{suffix}");
        // Retain failures for inspection; never delete an operation's uncommitted work.
        let root = directory.into_path();
        crate::progress::action("Preparing the request in a separate Git worktree...");
        crate::command_at(
            "git",
            &[
                "-c",
                "core.hooksPath=/dev/null",
                "worktree",
                "add",
                "-b",
                &branch,
                root.to_str().context("non-UTF-8 request path")?,
                base_commit.trim(),
            ],
            &repo.root,
        )
        .with_context(|| {
            format!(
                "request preparation failed; inspect {} and branch {branch}",
                root.display()
            )
        })?;
        Ok(Self {
            root,
            branch,
            base: repo.config.github.default_branch.clone(),
            slug: repo.config.slug(),
            original: repo.root.clone(),
        })
    }

    pub fn apply<F>(&self, action: F) -> Result<()>
    where
        F: FnOnce(&PathBuf) -> Result<()>,
    {
        action(&self.root).with_context(|| format!(
            "request failed; local {} is unchanged by this request. Worktree: {}. Branch: {}. Inspect and retry without resetting your work",
            self.base, self.root.display(), self.branch
        ))
    }

    pub fn finish(&self, title: &str, paths: &[String], explanation: &str) -> Result<()> {
        crate::progress::action("Checking intended changes and pending pull requests...");
        let changed = crate::command_at(
            "git",
            &["status", "--porcelain", "--untracked-files=all"],
            &self.root,
        )?;
        // Git's NUL form avoids quoting ambiguities and rejects unexpected generated files.
        let names = crate::command_at(
            "git",
            &[
                "ls-files",
                "--modified",
                "--others",
                "--exclude-standard",
                "-z",
            ],
            &self.root,
        )?;
        for name in names.split('\0').filter(|s| !s.is_empty()) {
            if !paths
                .iter()
                .any(|p| name == p || name.starts_with(&format!("{p}/")))
            {
                bail!("unexpected request file {name:?}; nothing committed");
            }
        }
        if changed.trim().is_empty() {
            bail!("request has no changes; nothing committed or pushed");
        }
        let prs: serde_json::Value = serde_json::from_str(&crate::command_at(
            "gh",
            &[
                "pr",
                "list",
                "--repo",
                &self.slug,
                "--base",
                &self.base,
                "--state",
                "open",
                "--limit",
                "100",
                "--json",
                "url,files",
            ],
            &self.root,
        )?)?;
        let prs = prs
            .as_array()
            .context("invalid pending pull-request list")?;
        if prs.len() >= 100 {
            bail!("too many pending requests to safely check conflicts; narrow the pending queue first");
        }
        for pr in prs {
            let files = pr["files"]
                .as_array()
                .context("pending PR has no file list")?;
            if files.len() >= 100 {
                bail!("pending request {} has a potentially truncated file list; inspect it before creating another request", pr["url"]);
            }
            for file in files {
                let name = file["path"]
                    .as_str()
                    .context("pending PR has an invalid path")?;
                if paths
                    .iter()
                    .any(|p| name == p || name.starts_with(&format!("{p}/")))
                {
                    bail!("pending request {} changes {name}; merge or close it before creating a conflicting request", pr["url"]);
                }
            }
        }
        crate::progress::action("Committing only the requested files...");
        let mut args = vec!["add", "--"];
        args.extend(paths.iter().map(String::as_str));
        crate::command_at("git", &args, &self.root)?;
        crate::command_at(
            "git",
            &[
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-m",
                title,
            ],
            &self.root,
        )?;
        crate::progress::action("Pushing the request branch without force...");
        crate::command_at(
            "git",
            &[
                "-c",
                "core.hooksPath=/dev/null",
                "push",
                "--set-upstream",
                "origin",
                &self.branch,
            ],
            &self.root,
        )?;
        crate::progress::action("Creating the pull request...");
        let body = format!(
            "## Summary\n\n{explanation}\n\n## Validation\n\n- Quick local configuration and generated-documentation validation passed.\n- Required PR CI checks run before merge.\n\n## Review and publication\n\n- Review the diff and required checks before merging.\n- No automatic merge or deployment.\n- Publication happens separately after merge.\n- A failed deployment leaves the live repository at its previous state.\n"
        );
        let url = crate::command_at("gh", &["pr", "create", "--repo", &self.slug, "--base", &self.base,
                                        "--head", &self.branch, "--title", title, "--body", &body], &self.root)
            .with_context(|| format!("branch {} was pushed; check gh pr list --repo {} --head {} before retrying PR creation", self.branch, self.slug, self.branch))?;
        let pattern = regex::Regex::new(&format!(
            r"^https://github\.com/{}/pull/[0-9]+$",
            regex::escape(&self.slug)
        ))?;
        if !pattern.is_match(url.trim()) {
            bail!(
                "PR creation returned no valid URL; inspect the pushed branch {} before retrying",
                self.branch
            );
        }
        crate::progress::summary(
            &format!("{title} — pull request created."),
            &[("Pull request", url.trim()), ("Local checkout", &self.base)],
            &[
                "Request changes are separate from the local default branch.",
                "Live repository unchanged. Nothing published.",
            ],
            &["Review the pull request and required CI checks, then merge."],
        );
        // Never force removal; ignored scratch files may be discarded only inside
        // this caur-owned request worktree, so leave them for explicit inspection.
        if crate::command_at(
            "git",
            &["worktree", "remove", self.root.to_str().unwrap()],
            &self.original,
        )
        .is_err()
        {
            crate::progress::warning(&format!(
                "PR created; request worktree retained at {} for inspection.",
                self.root.display()
            ));
        }
        Ok(())
    }
}

pub fn package_paths(name: &str) -> Vec<String> {
    vec![
        format!("packages/{name}"),
        "README.md".into(),
        "site/index.html".into(),
        "site/setup.sh".into(),
        "site/style.css".into(),
        "site/packages.json".into(),
    ]
}
