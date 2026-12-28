use crate::{
    command, command_at, config, confirm, github, interrupt, progress, signing, templates,
};
use anyhow::{bail, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    fs::{self, OpenOptions},
    io::{self, IsTerminal, Write},
    os::unix::fs::{OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

#[derive(Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Checkpoint {
    schema_version: u32,
    template_version: String,
    owner: String,
    name: String,
    target: PathBuf,
    account_id: u64,
    owner_id: u64,
    remote_requested: bool,
    remote_id: Option<u64>,
    signing_key: Option<String>,
    email: Option<String>,
    key_home: Option<PathBuf>,
    generated_fingerprint: Option<String>,
    scaffold_started: bool,
    commit: Option<String>,
    completed: bool,
}

impl Checkpoint {
    fn save(&self, path: &Path) -> Result<()> {
        if path.symlink_metadata().is_ok() {
            protected_file(path)?;
        }
        let mut file =
            tempfile::NamedTempFile::new_in(path.parent().context("missing checkpoint parent")?)?;
        file.as_file()
            .set_permissions(fs::Permissions::from_mode(0o600))?;
        serde_json::to_writer_pretty(&mut file, self)?;
        file.write_all(b"\n")?;
        file.as_file().sync_all()?;
        file.persist(path).map_err(|error| error.error)?;
        fs::File::open(path.parent().unwrap())?.sync_all()?;
        Ok(())
    }

    fn load(path: &Path, target: &Path) -> Result<Self> {
        protected_file(path)?;
        let state: Self = serde_json::from_slice(&fs::read(path)?).map_err(|_| {
            anyhow::anyhow!("invalid initialization checkpoint; inspect it without adding secrets")
        })?;
        if state.schema_version != 1
            || state.template_version != crate::TEMPLATE
            || state.target != target
        {
            bail!("checkpoint version or local target differs; use the original CLI and parent directory");
        }
        config::validate_owner(&state.owner)?;
        config::validate_repo_name(&state.name)?;
        let fingerprint_pattern = regex::Regex::new(r"^[A-F0-9]{40}$")?;
        for fingerprint in [&state.signing_key, &state.generated_fingerprint]
            .into_iter()
            .flatten()
        {
            if !fingerprint_pattern.is_match(fingerprint) {
                bail!("invalid checkpoint signing fingerprint");
            }
        }
        if state.commit.as_ref().is_some_and(|id| !valid_commit(id)) {
            bail!("invalid checkpoint commit");
        }
        if state.signing_key.is_some()
            && (state.key_home.is_some() || state.generated_fingerprint.is_some())
        {
            bail!("inconsistent checkpoint signing mode");
        }
        if (state.remote_id.is_some() && !state.remote_requested)
            || (state.generated_fingerprint.is_some() && state.key_home.is_none())
            || (state.commit.is_some() && !state.scaffold_started)
            || (state.completed && (state.remote_id.is_none() || state.commit.is_none()))
        {
            bail!("inconsistent initialization checkpoint stages");
        }
        Ok(state)
    }

    fn slug(&self) -> String {
        format!("{}/{}", self.owner, self.name)
    }
}

fn protected_file(path: &Path) -> Result<()> {
    config::regular(path)?;
    if fs::metadata(path)?.permissions().mode() & 0o077 != 0 {
        bail!(
            "{} must be private (chmod 600 after inspecting it)",
            path.display()
        );
    }
    Ok(())
}

fn valid_commit(id: &str) -> bool {
    id.len() == 40 && id.bytes().all(|byte| byte.is_ascii_hexdigit())
}

// Exclusive per-target lock. An uncatchable termination can leave this behind:
// report it for explicit inspection/removal, never guess whether another run lives.
struct Lock(PathBuf);
impl Lock {
    fn acquire(path: &Path) -> Result<Self> {
        OpenOptions::new().write(true).create_new(true).mode(0o600).open(path)
            .with_context(|| format!("initialization lock {} exists or cannot be created; verify no initializer is running before removing a stale lock", path.display()))?;
        Ok(Self(path.into()))
    }
}
impl Drop for Lock {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

pub fn run(
    name: &str,
    owner: Option<String>,
    key: Option<String>,
    email: Option<String>,
    expected: Option<String>,
    resume: bool,
) -> Result<()> {
    if !io::stdin().is_terminal() {
        bail!("caur init requires an interactive terminal; run it from a terminal to review and confirm repository creation");
    }
    let _signals = interrupt::Guard::install()?;
    let mut progress = progress::Progress::new();
    progress.start("Check host prerequisites")?;
    for name in [
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    ] {
        if std::env::var_os(name).is_some() {
            bail!("unset {name} before initialization; Git must use only the checkpointed local repository");
        }
    }
    config::validate_repo_name(name)?;
    crate::dependencies(&["git", "gh", "gpg", "docker", "python3", "vercmp", "makepkg"])?;
    progress.done()?;
    progress.start("Check GitHub authentication")?;
    progress::action("Running gh auth status...");
    github::auth()?;
    progress::action("Reading the authenticated GitHub identity...");
    let account = github::api("user")?;
    let account_id = account["id"]
        .as_u64()
        .context("GitHub user has no immutable ID")?;
    progress.done()?;
    progress.start("Validate repository details and signing identity")?;
    let parent = std::env::current_dir()?.canonicalize()?;
    let target = parent.join(name);
    let checkpoint_path = parent.join(format!(".caur-init-{name}.json"));
    let lock_path = parent.join(format!(".caur-init-{name}.lock"));
    let mut state = if resume {
        let state = Checkpoint::load(&checkpoint_path, &target)?;
        if state.name != name
            || state.account_id != account_id
            || owner.as_ref().is_some_and(|owner| owner != &state.owner)
            || key
                .as_ref()
                .is_some_and(|key| Some(key) != state.signing_key.as_ref())
            || email
                .as_ref()
                .is_some_and(|email| Some(email) != state.email.as_ref())
        {
            bail!("resume identity or signing options differ from the checkpoint; use the original account and choices");
        }
        if state.completed {
            verify_remote(&state, &github::api(&format!("repos/{}", state.slug()))?)?;
            verify_remote_refs(&state.slug(), state.commit.as_deref())?;
            if git(&["rev-parse", "--verify", "HEAD"], &state.target)?.trim()
                != state.commit.as_deref().unwrap_or_default()
            {
                bail!("completed initialization's local HEAD changed; use normal maintenance rather than resume");
            }
            progress::summary(
                "Initialization is already complete; no changes made.",
                &[(
                    "Repository",
                    &format!("https://github.com/{}", state.slug()),
                )],
                &[],
                &[],
            );
            return Ok(());
        }
        state
    } else {
        if checkpoint_path.symlink_metadata().is_ok() {
            bail!("initialization checkpoint exists; run caur init {name} --resume from this parent directory");
        }
        empty_target(&target)?;
        let owner = owner.unwrap_or(
            account["login"]
                .as_str()
                .context("GitHub user has no login")?
                .into(),
        );
        config::validate_owner(&owner)?;
        let owner_id = github::api(&format!("users/{owner}"))?["id"]
            .as_u64()
            .context("resource owner has no immutable ID")?;
        progress::action("Checking that the GitHub repository does not already exist...");
        github::ensure_absent(&format!("{owner}/{name}"))?;
        Checkpoint {
            schema_version: 1,
            template_version: crate::TEMPLATE.into(),
            owner,
            name: name.into(),
            target: target.clone(),
            account_id,
            owner_id,
            remote_requested: false,
            remote_id: None,
            signing_key: key,
            email,
            key_home: None,
            generated_fingerprint: None,
            scaffold_started: false,
            commit: None,
            completed: false,
        }
    };
    let identity = signing::Identity::read(
        state.signing_key.clone(),
        state.email.clone(),
        if state.key_home.is_some() {
            None
        } else {
            expected.clone()
        },
    )?;
    if let Some(expected) = &expected {
        if state.key_home.is_some() && state.generated_fingerprint.as_ref() != Some(expected) {
            bail!("expected fingerprint differs from the retained generated key");
        }
    }
    state.email.clone_from(&identity.email);
    progress.done()?;
    let result = execute(
        &mut state,
        &checkpoint_path,
        &lock_path,
        identity,
        &mut progress,
        resume,
    );
    if let Err(error) = result {
        recovery(&state, &checkpoint_path, progress.step);
        return Err(error.context(format!("initialization stopped at [{}/10]", progress.step)));
    }
    Ok(())
}

fn execute(
    state: &mut Checkpoint,
    checkpoint: &Path,
    lock_path: &Path,
    identity: signing::Identity,
    progress: &mut progress::Progress,
    resume: bool,
) -> Result<()> {
    progress.start("Review and confirm the initialization plan")?;
    confirm(&format!(
        "{} public GitHub repository {} and local directory {}.\n\
         Create the empty remote before PAT setup so it can be selected in GitHub.\n\
         Prepare the signing key only after token validation; confirm its fingerprint.\n\
         Configure protected environments, secrets, Pages, and branch protection;\n\
         Require validate with administrator enforcement; no mandatory PR approvals.\n\
         Publication reviewers are optional; prevent self-review stays disabled by default.\n\
         commit and push the reviewed scaffold. Actions stay disabled until protection succeeds.\n\
         Schedule: 17 4 * * *; architectures: x86_64, aarch64; retention: 2 versions per architecture; warning budget: 1 GiB.\n\
         Cancellation retains completed resources. Non-secret checkpoint: {}\n\
         Resume from this parent directory with: caur init {} --resume",
        if resume { "Resume" } else { "Create" }, state.slug(), state.target.display(),
        checkpoint.display(), state.name), false)?;
    let _lock = Lock::acquire(lock_path)?;
    // Recheck under the lock: never replace another attempt's checkpoint.
    if !resume && checkpoint.symlink_metadata().is_ok() {
        bail!("a checkpoint appeared while confirming; inspect it and use --resume");
    }
    if resume && Checkpoint::load(checkpoint, &state.target)? != *state {
        bail!("checkpoint changed while confirming; restart resume and review the new state");
    }
    state.save(checkpoint)?;
    progress.done()?;
    progress.start("Create or verify the empty GitHub repository")?;
    let slug = state.slug();
    if state.remote_id.is_none() {
        if state.remote_requested {
            progress::warning("The previous creation request has an unknown outcome. Inspecting GitHub; no blind retry.");
            match github::api(&format!("repos/{slug}")) {
                Ok(info) => {
                    verify_remote(state, &info)?;
                    verify_remote_refs(&slug, None)?;
                    confirm(&format!("Repository {slug} exists after an interrupted request. Confirm you verified that this empty repository belongs to this initialization attempt; it will not be silently adopted."), false)?;
                    state.remote_id = info["id"].as_u64();
                }
                Err(error) if error.to_string().contains("HTTP 404") => {
                    confirm("GitHub reports no repository. Retry the previously interrupted creation request?", false)?;
                }
                Err(error) => return Err(error),
            }
        }
        if state.remote_id.is_none() {
            state.remote_requested = true;
            state.save(checkpoint)?;
            progress::action(&format!(
                "Creating empty public GitHub repository {slug} (no workflows or secrets)..."
            ));
            command(
                "gh",
                &[
                    "repo",
                    "create",
                    &slug,
                    "--public",
                    "--description",
                    "Signed custom Arch Linux package repository",
                ],
            )?;
            let info = github::api(&format!("repos/{slug}"))?;
            verify_remote(state, &info)?;
            state.remote_id = info["id"].as_u64();
        }
        state.save(checkpoint)?;
    }
    verify_remote(state, &github::api(&format!("repos/{slug}"))?)?;
    verify_remote_refs(&slug, state.commit.as_deref())?;
    github::actions(&slug, false)?;
    progress.done()?;
    progress.start("Configure and validate the package-update PAT")?;
    pat_instructions(&state.owner, &state.name);
    let inputs = signing::Inputs::read(identity)?;
    progress::action("Validating the update credential and confirming its reviewed scope...");
    github::validate_automation_token(&inputs.token, &state.owner, &state.name)?;
    github::validate_token_access(&inputs.token, &slug)?;
    progress.done()?;
    progress.start("Prepare and confirm the signing key")?;
    if inputs.identity.fingerprint.is_none() {
        if state.key_home.is_none() {
            let base = key_base()?;
            let nonce = SystemTime::now().duration_since(UNIX_EPOCH)?.as_nanos();
            state.key_home =
                Some(base.join(format!("{}-{nonce}-{}", state.name, std::process::id())));
            // Record the location BEFORE any key generation, including interruptions.
            state.save(checkpoint)?;
        }
        let home = state.key_home.as_ref().unwrap();
        if home.parent() != Some(key_base()?.as_path()) || home.starts_with(&state.target) {
            bail!("checkpoint key directory is outside the approved dedicated-key location");
        }
        if !home.exists() {
            fs::create_dir(home)?;
            fs::set_permissions(home, fs::Permissions::from_mode(0o700))?;
        }
        private_directory(home)?;
    }
    let signing = inputs.prepare(&state.name, state.key_home.as_deref())?;
    if state
        .generated_fingerprint
        .as_ref()
        .is_some_and(|expected| expected != &signing.fingerprint)
    {
        bail!("retained generated key fingerprint changed; no secrets uploaded");
    }
    if state.signing_key.is_none() {
        state.generated_fingerprint = Some(signing.fingerprint.clone());
        state.save(checkpoint)?;
    }
    progress.done()?;
    let repo = config::Repository::new(&state.owner, &state.name, &signing.fingerprint);
    progress.start("Create or verify the local scaffold")?;
    if !state.scaffold_started {
        empty_target(&state.target)?;
        state.scaffold_started = true;
        state.save(checkpoint)?;
    }
    // Generate a non-secret expected scaffold separately. Resume fills only
    // missing files and rejects differences or unrelated files, never overwrites.
    let expected = tempfile::tempdir_in(checkpoint.parent().unwrap())?;
    templates::scaffold(expected.path(), &repo, &signing.public_key)?;
    let files = scaffold_files(expected.path())?;
    install_scaffold(&state.target, &files)?;
    progress::action("Initializing or verifying the local Git repository...");
    if !state.target.join(".git").exists() {
        git(&["init", "-b", "main"], &state.target)?;
    }
    let git_dir = state.target.join(".git");
    if !fs::symlink_metadata(&git_dir)?.is_dir() {
        bail!("local .git must be a real directory");
    }
    if PathBuf::from(git(&["rev-parse", "--show-toplevel"], &state.target)?.trim())
        .canonicalize()?
        != state.target
    {
        bail!("local Git root differs from the checkpoint target");
    }
    if git(&["symbolic-ref", "--short", "HEAD"], &state.target)?.trim() != "main" {
        bail!("local branch differs from main; inspect it before resuming");
    }
    let remote = format!("https://github.com/{slug}.git");
    let remotes = git(&["remote"], &state.target)?;
    if remotes.trim().is_empty() {
        git(&["remote", "add", "origin", &remote], &state.target)?;
    } else if remotes.trim() != "origin"
        || git(&["remote", "get-url", "origin"], &state.target)?.trim() != remote
    {
        bail!("local Git remote differs; no remote was overwritten");
    }
    progress.done()?;
    progress.start("Configure protected environments, secrets, and Pages")?;
    verify_remote(state, &github::api(&format!("repos/{slug}"))?)?;
    verify_remote_refs(&slug, state.commit.as_deref())?;
    github::configure(&repo, &signing, &inputs)?;
    progress.done()?;
    progress.start("Commit, push, protect main, and enable Actions")?;
    let head = git(&["rev-parse", "--verify", "HEAD"], &state.target);
    let commit = match head {
        Ok(head) => {
            let head = head.trim().to_owned();
            if state
                .commit
                .as_ref()
                .is_some_and(|expected| expected != &head)
            {
                bail!("local HEAD differs from the checkpoint; no commits will be overwritten");
            }
            verify_initial_commit(&state.target, &head, &files)?;
            progress::action("Reusing the verified initial scaffold commit...");
            head
        }
        Err(_) if state.commit.is_none() => {
            progress::action("Staging only the verified scaffold files...");
            let mut args = vec!["add", "--"];
            let paths: Vec<_> = files
                .keys()
                .map(|path| path.to_str().context("non-UTF8 scaffold path"))
                .collect::<Result<_>>()?;
            args.extend(paths);
            verify_index(&state.target, &files, false)?;
            git(&args, &state.target)?;
            verify_index(&state.target, &files, true)?;
            progress::action("Committing the reviewed initial scaffold (Git hooks disabled)...");
            git(
                &["commit", "-m", "Initialize caur repository"],
                &state.target,
            )?;
            let head = git(&["rev-parse", "HEAD"], &state.target)?
                .trim()
                .to_owned();
            verify_initial_commit(&state.target, &head, &files)?;
            head
        }
        Err(error) => return Err(error),
    };
    state.commit = Some(commit.clone());
    state.save(checkpoint)?;
    verify_remote(state, &github::api(&format!("repos/{slug}"))?)?;
    verify_remote_refs(&slug, Some(&commit))?;
    progress::action("Pushing the initial scaffold; GitHub Actions are still disabled...");
    git(&["push", "-u", "origin", "main"], &state.target)?;
    verify_remote_refs(&slug, Some(&commit))?;
    github::default_branch(&slug)?;
    progress::action("Configuring main branch protection...");
    github::protect_branch(&repo)?;
    let branch = github::api(&format!("repos/{slug}/branches/main/protection"))?;
    if branch["enforce_admins"]["enabled"] != true
        || !branch["required_pull_request_reviews"].is_null()
        || branch["required_status_checks"]["strict"] != true
        || !branch["required_status_checks"]["contexts"]
            .as_array()
            .is_some_and(|values| values.contains(&Value::String("validate".into())))
        || branch["allow_force_pushes"]["enabled"] != false
        || branch["allow_deletions"]["enabled"] != false
    {
        bail!("branch protection could not be verified; Actions remain disabled");
    }
    github::actions(&slug, true)?;
    interrupt::check()?;
    state.completed = true;
    state.save(checkpoint)?;
    progress.done()?;
    progress::summary(
        "Initialization complete. Enabling Actions does not replay the initial push; review settings before a manual workflow run.",
        &[
            ("Repository", &format!("https://github.com/{slug}")),
            ("Pages", &repo.github.pages_url),
            ("Fingerprint", &signing.fingerprint),
            ("Private key", &signing.location),
            ("Secrets", "CAUR_SIGNING_KEY, CAUR_SIGNING_PASSPHRASE (publication); CAUR_UPDATE_TOKEN (update-automation)"),
            ("Defaults", "validate required; no mandatory PR approvals or publication reviewers."),
        ],
        &[],
        &[
            &format!("Review docs/maintainers.md:\n   https://github.com/{slug}/blob/main/docs/maintainers.md"),
            "Back up the key and revocation certificate.",
            &format!("To add a package, run {}", progress::highlight("caur package add github-user/project-repo")),
        ],
    );
    Ok(())
}

fn git(args: &[&str], root: &Path) -> Result<String> {
    interrupt::check()?;
    let mut full = vec![
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "commit.gpgSign=false",
    ];
    full.extend_from_slice(args);
    command_at("git", &full, root)
}

fn verify_remote(state: &Checkpoint, info: &Value) -> Result<()> {
    if info["id"].as_u64().is_none()
        || state
            .remote_id
            .is_some_and(|id| info["id"].as_u64() != Some(id))
        || info["owner"]["id"].as_u64() != Some(state.owner_id)
        || info["full_name"].as_str().map(str::to_ascii_lowercase)
            != Some(state.slug().to_ascii_lowercase())
        || info["private"] != false
        || info["permissions"]["admin"] != true
    {
        bail!("GitHub repository identity, visibility, or administration access differs from the checkpoint");
    }
    Ok(())
}

fn verify_remote_refs(slug: &str, commit: Option<&str>) -> Result<()> {
    progress::action("Verifying remote refs; unexpected history will never be overwritten...");
    let refs = command(
        "git",
        &["ls-remote", &format!("https://github.com/{slug}.git")],
    )?;
    for line in refs.lines() {
        let fields: Vec<_> = line.split_whitespace().collect();
        if fields.len() != 2
            || Some(fields[0]) != commit
            || !matches!(fields[1], "HEAD" | "refs/heads/main")
        {
            bail!(
                "remote contains unexpected branches, tags, or history; inspect it before resuming"
            );
        }
    }
    Ok(())
}

fn empty_target(target: &Path) -> Result<()> {
    match target.symlink_metadata() {
        Ok(metadata) if metadata.is_dir() && fs::read_dir(target)?.next().is_none() => Ok(()),
        Ok(_) => bail!(
            "{} is not an empty real directory; choose a new name or resume its checkpoint",
            target.display()
        ),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

fn private_directory(path: &Path) -> Result<()> {
    let metadata = path.symlink_metadata()?;
    if !metadata.is_dir() || metadata.permissions().mode() & 0o077 != 0 {
        bail!(
            "{} must be a real private directory (mode 700)",
            path.display()
        );
    }
    Ok(())
}

fn key_base() -> Result<PathBuf> {
    let home = PathBuf::from(
        std::env::var_os("HOME").context("HOME is required for dedicated signing keys")?,
    )
    .canonicalize()?;
    let mut base = home;
    for component in [".local", "share", "caur", "keys"] {
        base.push(component);
        if base.symlink_metadata().is_err() {
            fs::create_dir(&base)?;
            fs::set_permissions(&base, fs::Permissions::from_mode(0o700))?;
        } else if !base.symlink_metadata()?.is_dir() {
            bail!(
                "dedicated key path contains a symlink or non-directory: {}",
                base.display()
            );
        }
    }
    private_directory(&base)?;
    Ok(base)
}

fn scaffold_files(root: &Path) -> Result<BTreeMap<PathBuf, Vec<u8>>> {
    fn visit(root: &Path, relative: &Path, files: &mut BTreeMap<PathBuf, Vec<u8>>) -> Result<()> {
        for entry in fs::read_dir(root.join(relative))? {
            let entry = entry?;
            let path = relative.join(entry.file_name());
            if entry.file_type()?.is_dir() {
                visit(root, &path, files)?;
            } else {
                config::regular(&entry.path())?;
                files.insert(path, fs::read(entry.path())?);
            }
        }
        Ok(())
    }
    let mut files = BTreeMap::new();
    visit(root, Path::new(""), &mut files)?;
    Ok(files)
}

fn install_scaffold(target: &Path, files: &BTreeMap<PathBuf, Vec<u8>>) -> Result<()> {
    if !target.exists() {
        fs::create_dir(target)?;
    }
    if !target.symlink_metadata()?.is_dir() {
        bail!("local target must be a real directory");
    }
    fn inspect(target: &Path, relative: &Path, files: &BTreeMap<PathBuf, Vec<u8>>) -> Result<()> {
        for entry in fs::read_dir(target.join(relative))? {
            let entry = entry?;
            let path = relative.join(entry.file_name());
            if path == Path::new(".git") && entry.file_type()?.is_dir() {
                continue;
            }
            if entry.file_type()?.is_dir() && files.keys().any(|file| file.starts_with(&path)) {
                inspect(target, &path, files)?;
            } else if entry.file_type()?.is_file()
                && files.get(&path) == Some(&fs::read(entry.path())?)
            {
                continue;
            } else {
                bail!(
                    "unrelated, modified, or unsafe local path {}; no files overwritten",
                    entry.path().display()
                );
            }
        }
        Ok(())
    }
    inspect(target, Path::new(""), files)?;
    progress::action("Writing missing scaffold files; preserving matching existing files...");
    for (relative, contents) in files {
        let path = target.join(relative);
        fs::create_dir_all(path.parent().unwrap())?;
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(mut file) => file.write_all(contents)?,
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {
                config::regular(&path)?;
                if fs::read(&path)? != *contents {
                    bail!("scaffold changed during initialization; no existing file overwritten");
                }
            }
            Err(error) => return Err(error.into()),
        }
    }
    Ok(())
}

fn verify_initial_commit(
    root: &Path,
    head: &str,
    files: &BTreeMap<PathBuf, Vec<u8>>,
) -> Result<()> {
    if !valid_commit(head) || git(&["rev-list", "--count", head], root)?.trim() != "1" {
        bail!("local history is not the single initial scaffold commit");
    }
    for entry in git(&["ls-tree", "-r", head], root)?.lines() {
        if !entry.starts_with("100644 blob ") {
            bail!("initial scaffold commit contains unexpected file modes");
        }
    }
    let paths = git(&["ls-tree", "-r", "--name-only", head], root)?;
    let mut actual: Vec<_> = paths.lines().map(PathBuf::from).collect();
    actual.sort();
    if actual != files.keys().cloned().collect::<Vec<_>>() {
        bail!("initial commit contains unrelated or missing files");
    }
    for (path, content) in files {
        let spec = format!(
            "{head}:{}",
            path.to_str().context("non-UTF8 scaffold path")?
        );
        if git(&["show", &spec], root)?.as_bytes() != content {
            bail!("initial commit differs from the expected scaffold");
        }
    }
    git(&["diff", "--exit-code", head, "--"], root)?;
    git(&["diff", "--cached", "--exit-code", head, "--"], root)?;
    Ok(())
}

fn verify_index(root: &Path, files: &BTreeMap<PathBuf, Vec<u8>>, complete: bool) -> Result<()> {
    for entry in git(&["ls-files", "--stage"], root)?.lines() {
        let fields: Vec<_> = entry.split_whitespace().collect();
        if fields.len() != 4 || fields[0] != "100644" || fields[2] != "0" {
            bail!(
                "Git index contains unexpected file modes or conflicts; no staged data overwritten"
            );
        }
    }
    let paths = git(&["ls-files"], root)?;
    let mut actual: Vec<_> = paths.lines().map(PathBuf::from).collect();
    actual.sort();
    if (complete && actual != files.keys().cloned().collect::<Vec<_>>())
        || actual.iter().any(|path| !files.contains_key(path))
        || actual.windows(2).any(|pair| pair[0] == pair[1])
    {
        bail!("Git index contains unrelated or missing files; inspect it before committing");
    }
    for path in &actual {
        let content = &files[path];
        let spec = format!(":{}", path.to_str().context("non-UTF8 scaffold path")?);
        if git(&["show", &spec], root)?.as_bytes() != content {
            bail!("staged file differs from the reviewed scaffold");
        }
    }
    Ok(())
}

pub fn pat_url(owner: &str, name: &str) -> String {
    fn encode(value: &str) -> String {
        value
            .bytes()
            .map(|byte| {
                if byte.is_ascii_alphanumeric() || b"-._~".contains(&byte) {
                    (byte as char).to_string()
                } else {
                    format!("%{byte:02X}")
                }
            })
            .collect()
    }
    let token_name: String = format!("caur-update-{name}").chars().take(40).collect();
    let description = format!(
        "Push package-update branches and open reviewable pull requests for {owner}/{name}"
    );
    format!("https://github.com/settings/personal-access-tokens/new?name={}&description={}&target_name={}&expires_in=45&contents=write&pull_requests=write",
        encode(&token_name), encode(&description), encode(owner))
}

fn pat_instructions(owner: &str, name: &str) {
    progress::action("The PAT lets trusted package-update automation push branches and open reviewable pull requests.");
    println!("It is not a package-signing key or Pages deployment credential.\n\
        It is stored as CAUR_UPDATE_TOKEN only in the protected update-automation environment.\n\
        GitHub supports prefilling name, description, owner, expiry, and permissions.\n\
        Repository selection and organization approval must still be completed manually.\n\
        1. Open the prefilled creation link below (or use your existing fine-grained PAT).\n\
        2. Verify resource owner {owner} and choose an expiration (45 days is suggested, not mandatory).\n\
        3. Select “Only select repositories”. Never select “All repositories”.\n\
        4. Select only {owner}/{name}; the repository now exists.\n\
        5. Verify Contents: read/write and Pull requests: read/write; grant no extra permissions.\n\
        6. Generate the token and obtain organization approval if required.\n\
        7. Copy the token and paste it into the hidden terminal prompt.\n\
        8. Confirm the repository scope after reviewing it.\n\
        The URL's suggested expiry does not prove the generated token's actual expiration.\n\
        Creation link:\n{}", pat_url(owner, name));
    if std::env::var_os("CAUR_UPDATE_TOKEN").is_some()
        || std::env::var_os("CAUR_UPDATE_TOKEN_FD").is_some()
    {
        progress::action("Using the supplied environment/descriptor token instead of prompting; its scope still needs review.");
    }
}

fn recovery(state: &Checkpoint, checkpoint: &Path, step: usize) {
    progress::failure(&format!(
        "[{step}/10] Initialization {}. No resources were deleted.",
        if interrupt::cancelled() {
            "cancelled"
        } else {
            "incomplete"
        }
    ));
    progress::warning(&format!(
        "Local directory: {} ({})\nGitHub repository: https://github.com/{} ({})\nCheckpoint: {} ({})",
        state.target.display(), if state.target.exists() { "exists" } else { "not created" },
        state.slug(), if state.remote_id.is_some() { "identity recorded; inspect GitHub for current state" }
        else if state.remote_requested { "creation outcome unknown; resume will inspect before retrying" }
        else { "not created by this command" },
        checkpoint.display(), if checkpoint.exists() { "retained" } else { "not created" }));
    if let Some(home) = &state.key_home {
        progress::warning(&format!("Private-key directory: {} (retained if created); inspect it and retain any revocation certificate.", home.display()));
    } else if let Some(fingerprint) = &state.signing_key {
        progress::warning(&format!(
            "Existing signing key {fingerprint} remains in your GPG keyring."
        ));
    }
    progress::warning(&format!(
        "{} from the original parent directory: caur init {}{}\n\
         Checkpoints contain no secrets; supply credentials again when resuming.\n\
         A token generated in GitHub but not pasted cannot be revoked by caur: retain it securely or revoke it in GitHub.\n\
         If interrupted during the final stage, inspect GitHub Actions/protection before running workflows.\n\
         Remove only resources you have verified belong to this attempt.",
         if checkpoint.exists() { "Resume" } else { "Retry" }, state.name,
         if checkpoint.exists() { " --resume" } else { "" }));
}

#[cfg(test)]
mod tests {
    use super::*;

    fn state(target: &Path) -> Checkpoint {
        Checkpoint {
            schema_version: 1,
            template_version: crate::TEMPLATE.into(),
            owner: "owner".into(),
            name: "repo".into(),
            target: target.into(),
            account_id: 1,
            owner_id: 1,
            remote_requested: true,
            remote_id: Some(42),
            signing_key: None,
            email: Some("fixture@example.invalid".into()),
            key_home: None,
            generated_fingerprint: None,
            scaffold_started: false,
            commit: None,
            completed: false,
        }
    }

    #[test]
    fn checkpoint_is_private_atomic_and_contains_only_metadata() {
        let root = tempfile::tempdir().unwrap();
        let target = root.path().join("repo");
        let path = root.path().join("checkpoint.json");
        let mut original = state(&target);
        original.save(&path).unwrap();
        assert_eq!(
            fs::metadata(&path).unwrap().permissions().mode() & 0o777,
            0o600
        );
        original.remote_id = Some(43);
        original.save(&path).unwrap();
        let loaded = Checkpoint::load(&path, &target).unwrap();
        assert!(loaded == original);
        let json = fs::read_to_string(&path).unwrap();
        for secret in ["passphrase", "private_key", "token"] {
            assert!(!json.contains(secret), "{json}");
        }
        assert!(Checkpoint::load(&path, &root.path().join("other")).is_err());
    }

    #[test]
    fn checkpoint_rejects_symlinks_public_files_and_unknown_fields() {
        use std::os::unix::fs::symlink;
        let root = tempfile::tempdir().unwrap();
        let target = root.path().join("repo");
        let path = root.path().join("checkpoint.json");
        state(&target).save(&path).unwrap();
        let link = root.path().join("link");
        symlink(&path, &link).unwrap();
        assert!(Checkpoint::load(&link, &target).is_err());
        assert!(state(&target).save(&link).is_err());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert!(Checkpoint::load(&path, &target).is_err());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        let mut value = serde_json::to_value(state(&target)).unwrap();
        value["token"] = "must-not-be-printed".into();
        fs::write(&path, value.to_string()).unwrap();
        let error = Checkpoint::load(&path, &target).err().unwrap().to_string();
        assert!(!error.contains("must-not-be-printed"));
    }

    #[test]
    fn resume_scaffold_fills_missing_files_and_preserves_local_work() {
        let root = tempfile::tempdir().unwrap();
        let target = root.path().join("repo");
        let files = BTreeMap::from([
            (PathBuf::from("README.md"), b"expected".to_vec()),
            (PathBuf::from("docs/file"), b"other".to_vec()),
        ]);
        install_scaffold(&target, &files).unwrap();
        install_scaffold(&target, &files).unwrap();
        fs::write(target.join("README.md"), "handwritten").unwrap();
        assert!(install_scaffold(&target, &files).is_err());
        assert_eq!(
            fs::read_to_string(target.join("README.md")).unwrap(),
            "handwritten"
        );
        fs::write(target.join("README.md"), "expected").unwrap();
        fs::write(target.join("unrelated"), "user work").unwrap();
        assert!(install_scaffold(&target, &files).is_err());
        assert_eq!(
            fs::read_to_string(target.join("unrelated")).unwrap(),
            "user work"
        );
    }

    #[test]
    fn scaffold_rejects_symlinked_directories() {
        use std::os::unix::fs::symlink;
        let root = tempfile::tempdir().unwrap();
        let target = root.path().join("repo");
        fs::create_dir(&target).unwrap();
        let outside = root.path().join("outside");
        fs::create_dir(&outside).unwrap();
        symlink(&outside, target.join("docs")).unwrap();
        let files = BTreeMap::from([(PathBuf::from("docs/file"), b"expected".to_vec())]);
        assert!(install_scaffold(&target, &files).is_err());
        assert_eq!(fs::read_dir(outside).unwrap().count(), 0);
    }

    #[test]
    fn remote_verification_checks_immutable_identity_and_admin_access() {
        let state = state(Path::new("/fixture/repo"));
        let info = serde_json::json!({
            "id": 42, "owner": {"id": 1}, "full_name": "owner/repo",
            "private": false, "permissions": {"admin": true}
        });
        verify_remote(&state, &info).unwrap();
        for (field, value) in [
            ("id", serde_json::json!(43)),
            ("private", serde_json::json!(true)),
            ("full_name", serde_json::json!("other/repo")),
            ("owner", serde_json::json!({"id": 2})),
            ("permissions", serde_json::json!({"admin": false})),
        ] {
            let mut changed = info.clone();
            changed[field] = value;
            assert!(verify_remote(&state, &changed).is_err());
        }
    }

    #[test]
    fn pat_url_encodes_limits_and_requests_only_required_permissions() {
        let url = pat_url("my-org", &"long-repo".repeat(20));
        assert!(
            url.contains("&target_name=my-org&expires_in=45&contents=write&pull_requests=write")
        );
        assert!(!url.contains(' '));
        assert!(!url.contains("workflows="));
        assert!(!url.contains("administration="));
        let name = url
            .split("?name=")
            .nth(1)
            .unwrap()
            .split('&')
            .next()
            .unwrap();
        assert_eq!(name.len(), 40);
        assert!(pat_url("owner", "repo").contains("owner%2Frepo"));
    }
}
