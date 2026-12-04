use crate::{
    command,
    config::Repository,
    secret_command,
    signing::{Inputs, Prepared},
};
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};

pub fn auth() -> Result<()> {
    crate::dependencies(&["gh"])?;
    command("gh", &["auth", "status"]).context("GitHub authentication failed; run gh auth login with only the permissions needed for this operation")?;
    Ok(())
}
pub fn api(endpoint: &str) -> Result<Value> {
    serde_json::from_str(&command("gh", &["api", endpoint])?)
        .context("malformed GitHub API response")
}
pub fn ensure_absent(slug: &str) -> Result<()> {
    let output = command("gh", &["api", "--include", &format!("repos/{slug}")]);
    match output {
        Ok(_) => bail!("GitHub repository {slug} already exists; choose a new name"),
        Err(error) if error.to_string().contains("HTTP 404") => Ok(()),
        Err(error) => Err(error.context(
            "could not check repository existence; verify owner permissions and API availability",
        )),
    }
}
pub fn verify(config: &Repository) -> Result<()> {
    auth()?;
    let remote = command("git", &["remote", "get-url", "origin"])?;
    let expected = config.slug();
    let remote = remote.trim().trim_end_matches(".git");
    if remote != format!("https://github.com/{expected}")
        && remote != format!("git@github.com:{expected}")
        && remote != format!("ssh://git@github.com/{expected}")
    {
        bail!("origin does not match repository.yaml ({expected}); correct the remote before continuing");
    }
    let info = api(&format!("repos/{expected}"))?;
    if info["private"] != false
        || info["full_name"].as_str().map(str::to_ascii_lowercase)
            != Some(expected.to_ascii_lowercase())
        || info["default_branch"] != config.github.default_branch
    {
        bail!("GitHub repository identity, visibility, or default branch differs from repository.yaml");
    }
    let pages = api(&format!("repos/{expected}/pages"))?;
    if pages["html_url"].as_str().map(|s| s.trim_end_matches('/'))
        != Some(config.github.pages_url.as_str())
    {
        bail!("GitHub Pages URL differs from repository.yaml; resolve Pages configuration before continuing");
    }
    Ok(())
}
pub fn validate_automation_token(token: &str, owner: &str, name: &str) -> Result<()> {
    if !token.starts_with("github_pat_") {
        bail!("CAUR_UPDATE_TOKEN must be a fine-grained GitHub PAT, not a classic token");
    }
    let info = secret_command(
        "gh",
        &["api", &format!("users/{owner}")],
        b"",
        Some(("GH_TOKEN", token)),
    )?;
    let _: Value = serde_json::from_str(&info)?;
    // GitHub exposes accepted endpoint permissions but not a token's configured scope.
    // Require an explicit human attestation instead of pretending an API probe proves scope.
    let scope = std::env::var("CAUR_TOKEN_SCOPE_CONFIRMED");
    if matches!(scope, Err(std::env::VarError::NotPresent)) {
        crate::confirm(&format!("Confirm you reviewed the fine-grained PAT: only {owner}/{name} is selected, with Contents and Pull requests read/write. GitHub cannot fully introspect its scope."), false)?;
    } else if scope.as_deref() != Ok(&format!("{owner}/{name}")) {
        bail!("GitHub has no token-introspection API proving fine-grained scope. Create a PAT limited to {owner}/{name}, Contents: read/write and Pull requests: read/write, then set CAUR_TOKEN_SCOPE_CONFIRMED={owner}/{name}. For a new repository, finish token selection after creation using docs/maintainers.md");
    }
    Ok(())
}
pub fn validate_token_access(token: &str, slug: &str) -> Result<()> {
    crate::progress::action("Checking update-token access to the selected repository...");
    let info: Value = serde_json::from_str(&secret_command(
        "gh",
        &["api", &format!("repos/{slug}")],
        b"",
        Some(("GH_TOKEN", token)),
    )?)?;
    if info["full_name"].as_str().map(str::to_ascii_lowercase) != Some(slug.to_ascii_lowercase())
        || info["permissions"]["push"] != true
    {
        bail!("automation PAT lacks access to the selected repository; review repository selection, permissions, and organization approval");
    }
    Ok(())
}
fn mutate(endpoint: &str, method: &str, body: Value) -> Result<()> {
    secret_command(
        "gh",
        &["api", "--method", method, endpoint, "--input", "-"],
        serde_json::to_string(&body)?.as_bytes(),
        None,
    )?;
    Ok(())
}
pub fn configure(config: &Repository, signing: &Prepared, inputs: &Inputs) -> Result<()> {
    let slug = config.slug();
    validate_token_access(&inputs.token, &slug)?;
    crate::progress::action("Configuring the protected publication environment...");
    // Solo maintainers need no external approval. Leave environment reviewers
    // optional; GitHub also rejects prevent_self_review without reviewers.
    mutate(
        &format!("repos/{slug}/environments/publication"),
        "PUT",
        json!({
            "deployment_branch_policy": {"protected_branches": true, "custom_branch_policies": false}
        }),
    )?;
    crate::progress::action("Configuring the protected update-automation environment...");
    mutate(
        &format!("repos/{slug}/environments/update-automation"),
        "PUT",
        json!({
            "deployment_branch_policy": {"protected_branches": true, "custom_branch_policies": false}
        }),
    )?;
    crate::progress::action("Verifying protected environment branch policies...");
    for environment in ["publication", "update-automation"] {
        let info = api(&format!("repos/{slug}/environments/{environment}"))?;
        if info["deployment_branch_policy"]["protected_branches"] != true
            || info["deployment_branch_policy"]["custom_branch_policies"] != false
        {
            bail!("protected {environment} environment policy could not be verified; no secrets uploaded");
        }
    }
    for (name, value, environment) in [
        (
            "CAUR_SIGNING_KEY",
            signing.private_key.as_str(),
            "publication",
        ),
        (
            "CAUR_SIGNING_PASSPHRASE",
            inputs.passphrase.as_str(),
            "publication",
        ),
        (
            "CAUR_UPDATE_TOKEN",
            inputs.token.as_str(),
            "update-automation",
        ),
    ] {
        let mut args = vec!["secret", "set", name, "--repo", &slug];
        args.extend(["--env", environment]);
        crate::progress::action(&format!(
            "Uploading {name} to {environment} (value hidden)..."
        ));
        secret_command("gh", &args, value.as_bytes(), None)?;
    }
    crate::progress::action("Configuring GitHub Pages to use GitHub Actions...");
    let method = match api(&format!("repos/{slug}/pages")) {
        Ok(_) => "PUT",
        Err(error) if error.to_string().contains("HTTP 404") => "POST",
        Err(error) => return Err(error),
    };
    mutate(
        &format!("repos/{slug}/pages"),
        method,
        json!({"build_type": "workflow"}),
    )?;
    if api(&format!("repos/{slug}/pages"))?["build_type"] != "workflow" {
        bail!("GitHub Pages workflow build source could not be verified");
    }
    Ok(())
}
pub fn actions(slug: &str, enabled: bool) -> Result<()> {
    crate::progress::action(if enabled {
        "Enabling GitHub Actions after branch protection..."
    } else {
        "Disabling GitHub Actions during initialization; no workflows will run..."
    });
    mutate(
        &format!("repos/{slug}/actions/permissions"),
        "PUT",
        json!({"enabled": enabled}),
    )?;
    let info = api(&format!("repos/{slug}/actions/permissions"))?;
    if info["enabled"] != enabled {
        bail!("could not verify GitHub Actions enabled={enabled}; inspect repository settings");
    }
    Ok(())
}
pub fn default_branch(slug: &str) -> Result<()> {
    crate::progress::action("Setting the GitHub default branch to main...");
    mutate(
        &format!("repos/{slug}"),
        "PATCH",
        json!({"default_branch": "main"}),
    )?;
    if api(&format!("repos/{slug}"))?["default_branch"] != "main" {
        bail!("GitHub default branch could not be verified as main");
    }
    Ok(())
}
pub fn protect_branch(config: &Repository) -> Result<()> {
    mutate(
        &format!(
            "repos/{}/branches/{}/protection",
            config.slug(),
            config.github.default_branch
        ),
        "PUT",
        json!({
            "required_status_checks": {"strict": true, "contexts": ["validate"]},
            "enforce_admins": true,
            "required_pull_request_reviews": null,
            "restrictions": null,
            "allow_force_pushes": false,
            "allow_deletions": false
        }),
    )
}
