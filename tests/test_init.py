"""Initialization UX/recovery with fake GitHub, fake remote pushes, and isolated GPG.

Build the CLI first (cargo test or cargo build); no GitHub/network resources are used.
"""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("CAUR_TEST_BINARY", ROOT / "target/debug/caur")).resolve()

FAKE = r'''
import json, os, pathlib, subprocess, sys
state_path = pathlib.Path(os.environ["FAKE_STATE"])
state = json.loads(state_path.read_text())
args = sys.argv[1:]
tool = pathlib.Path(sys.argv[0]).name
if tool == "gpg" and "--list-secret-keys" in args and os.environ.get("FAKE_FAIL") == "gpg-list":
    print("private-gpg-diagnostic", file=sys.stderr)
    sys.exit(1)
if os.environ.get("FAKE_DIAGNOSTICS"):
    credential = tool == "gpg" or (tool == "gh" and (
        args[:2] == ["auth", "status"] or args[:2] == ["secret", "set"] or
        "--input" in args or os.environ.get("GH_TOKEN")))
    print("credential-operation-hidden" if credential else f"{tool}-detail",
          file=sys.stderr, flush=True)
    print(os.environ["CAUR_UPDATE_TOKEN"], file=sys.stderr, flush=True)
def save():
    state_path.write_text(json.dumps(state))
def fail(message):
    print(message, file=sys.stderr)
    sys.exit(1)
def emit(value):
    print(json.dumps(value))
    sys.exit(0)
if tool == "gh":
    if args[:2] == ["auth", "status"]:
        sys.exit(0)
    if args[:2] == ["repo", "create"]:
        state["created"] += 1
        save()
        if os.environ.get("FAKE_FAIL") == "create-timeout":
            fail("request timed out")
        sys.exit(0)
    if args[:2] == ["secret", "set"]:
        sys.stdin.read()  # deliberately discard, never persist or log a secret
        state["secret_names"].append(args[2])
        save()
        sys.exit(0)
    assert args[0] == "api", args
    endpoint = args[3] if args[1] == "--method" else (
        args[1] if args[1] != "--include" else args[2])
    method = args[args.index("--method") + 1] if "--method" in args else "GET"
    body = json.load(sys.stdin) if "--input" in args else {}
    if endpoint in ("user", "users/owner"):
        emit({"id": 1, "login": "owner"})
    if not state["created"]:
        fail("HTTP 404: Not Found")
    if endpoint == "repos/owner/repo":
        if method != "GET":
            state.update(body)
            save()
        emit({"id": state.get("id", 42), "owner": {"id": 1},
              "full_name": "owner/repo", "private": False,
              "default_branch": state.get("default_branch", "master"),
              "permissions": {"admin": True, "push": True}})
    if endpoint.endswith("/actions/permissions"):
        if method != "GET":
            state["actions"] = body["enabled"]
            state["events"].append("actions:" + str(body["enabled"]))
            save()
        emit({"enabled": state["actions"]})
    if "/environments/" in endpoint:
        state["events"].append("environment")
        if method != "GET":
            if body.get("prevent_self_review") and not body.get("reviewers"):
                fail("HTTP 422: Required reviewers must have at least one reviewer to set prevent_self_review.")
            state.setdefault("environments", {})[endpoint] = body
        save()
        emit(state.get("environments", {}).get(endpoint, {}))
    if endpoint.endswith("/pages"):
        if method == "GET" and not state["pages"]:
            fail("HTTP 404: Not Found")
        if os.environ.get("FAKE_FAIL") == "pages" and method != "GET":
            fail("injected Pages configuration failure")
        if method != "GET":
            state["pages"] = True
            save()
        emit({"build_type": "workflow"})
    if endpoint.endswith("/branches/main/protection"):
        if method != "GET":
            if os.environ.get("FAKE_FAIL") == "protection":
                fail("injected branch protection failure")
            state["protected"] = True
            state["branch_protection"] = body
            state["events"].append("protection")
            save()
        protection = {"enforce_admins": {"enabled": state["protected"]},
              "required_pull_request_reviews": (
                  {"required_approving_review_count": 1}
                  if os.environ.get("FAKE_FAIL") == "review-policy"
                  else state.get("branch_protection", {}).get("required_pull_request_reviews")),
              "required_status_checks": {"strict": True, "contexts": ["validate"]},
              "allow_force_pushes": {"enabled": False},
              "allow_deletions": {"enabled": False}}
        if os.environ.get("FAKE_FAIL") == "review-rule-absent":
            protection.pop("required_pull_request_reviews")
        emit(protection)
    fail("unexpected fake GitHub endpoint: " + endpoint)
if tool == "git":
    stripped = list(args)
    while stripped[:1] == ["-c"]:
        stripped = stripped[2:]
    if stripped[:1] == ["ls-remote"]:
        if state.get("remote_commit"):
            print(state["remote_commit"] + "\tHEAD")
            print(state["remote_commit"] + "\trefs/heads/main")
        sys.exit(0)
    if stripped[:1] == ["push"]:
        assert not state["actions"], "push must happen with Actions disabled"
        state["remote_commit"] = subprocess.check_output(
            [os.environ["REAL_GIT"], "rev-parse", "HEAD"], text=True).strip()
        state["events"].append("push")
        save()
        if os.environ.get("FAKE_FAIL") == "push-timeout":
            fail("push outcome unknown")
        sys.exit(0)
    os.execv(os.environ["REAL_GIT"], [os.environ["REAL_GIT"]] + args)
if tool == "gpg":
    for operation in ("--quick-generate-key", "--quick-add-key"):
        if operation in args:
            state["events"].append(operation)
            save()
    if "--quick-generate-key" in args and os.environ.get("FAKE_FAIL") == "after-primary":
        code = subprocess.call([os.environ["REAL_GPG"]] + args)
        sys.exit(code or 1)
    os.execv(os.environ["REAL_GPG"], [os.environ["REAL_GPG"]] + args)
sys.exit(0)
'''


@unittest.skipUnless(BINARY.is_file() and shutil.which("gpg") and shutil.which("git"),
                     "build caur first; Git and GnuPG required")
class InitializationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            prefix="caur-init-",
            dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None,
        )
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.state_path = self.root / "github.json"
        self.state_path.write_text(json.dumps({
            "created": 0, "actions": True, "pages": False,
            "protected": False, "events": [], "secret_names": [],
        }))
        for name in ("gh", "git", "gpg", "docker", "makepkg", "vercmp"):
            file = self.tools / name
            file.write_text("#!" + sys.executable + "\n" + FAKE)
            file.chmod(0o755)
        (self.tools / "python3").symlink_to(sys.executable)
        self.env = {
            **os.environ,
            "HOME": str(self.home), "GNUPGHOME": str(self.home / ".gnupg"),
            "PATH": str(self.tools) + ":" + os.environ["PATH"],
            "FAKE_STATE": str(self.state_path),
            "REAL_GIT": shutil.which("git"), "REAL_GPG": shutil.which("gpg"),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "CAUR_UPDATE_TOKEN": "github_pat_fixture-must-not-be-printed",
            "CAUR_SIGNING_PASSPHRASE": "passphrase-must-not-be-printed",
            "CAUR_TOKEN_SCOPE_CONFIRMED": "owner/repo",
            "NO_COLOR": "1",
        }
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                     "GIT_ALTERNATE_OBJECT_DIRECTORIES", "CAUR_UPDATE_TOKEN_FD",
                     "CAUR_SIGNING_PASSPHRASE_FD"):
            self.env.pop(name, None)
        self.addCleanup(self.kill_agents)

    def kill_agents(self):
        homes = list(self.home.glob(".local/share/caur/keys/*")) + [self.home / ".gnupg"]
        for home in homes:
            subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def github(self):
        return json.loads(self.state_path.read_text())

    def checkpoint(self):
        return json.loads((self.work / ".caur-init-repo.json").read_text())

    def run_init(self, responses, resume=False, env=None, signing_key=None, mode=None):
        master, slave = pty.openpty()
        original = termios.tcgetattr(slave)

        def terminal_session():
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

        args = [str(BINARY), "init", "repo", "--email", "fixture@example.invalid"]
        if mode:
            args.append(mode)
        if resume:
            args.append("--resume")
        if signing_key:
            args.extend(["--signing-key", signing_key, "--expected-fingerprint", signing_key])
        child = subprocess.Popen(args, cwd=self.work, env=env or self.env,
                                 stdin=slave, stdout=slave, stderr=slave,
                                 preexec_fn=terminal_session)
        transcript = bytearray()
        cursor = 0

        def read_until(marker):
            nonlocal cursor
            deadline = time.monotonic() + 20
            while marker not in transcript[cursor:]:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or child.poll() is not None:
                    self.fail("prompt not reached:\n" + transcript.decode(errors="replace"))
                if select.select([master], [], [], min(remaining, 0.1))[0]:
                    transcript.extend(os.read(master, 8192))
            cursor = transcript.index(marker, cursor) + len(marker)

        try:
            for marker, response in responses:
                read_until(marker)
                if isinstance(response, int):
                    os.killpg(child.pid, response)
                else:
                    os.write(master, response)
            deadline = time.monotonic() + 30
            while child.poll() is None:
                if time.monotonic() > deadline:
                    self.fail("initializer did not finish:\n" + transcript.decode(errors="replace"))
                if select.select([master], [], [], 0.1)[0]:
                    transcript.extend(os.read(master, 8192))
            while select.select([master], [], [], 0)[0]:
                transcript.extend(os.read(master, 8192))
            self.assertEqual(termios.tcgetattr(slave), original)
            self.assertNotIn(b"fixture-must-not-be-printed", transcript)
            self.assertNotIn(b"passphrase-must-not-be-printed", transcript)
            if (env or self.env).get("NO_COLOR") is not None or (env or self.env).get("TERM") == "dumb":
                self.assertNotIn(b"\x1b[", transcript)
            return child.returncode, transcript.decode()
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            os.close(master)
            os.close(slave)

    def complete(self, resume=False, env=None):
        return self.run_init([(b"Continue? [y/N]", b"y\n"),
                              (b"Continue? [y/N]", b"y\n")], resume, env)

    def test_cancel_before_confirmation_creates_nothing(self):
        code, output = self.run_init([(b"Continue? [y/N]", b"n\n")])
        self.assertNotEqual(code, 0)
        self.assertEqual(self.github()["created"], 0)
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertIn("Retry from the original parent directory: caur init repo", output)

    def test_safe_and_verbose_initialization_keep_credential_operations_hidden(self):
        env = dict(self.env, TERM="dumb", FAKE_DIAGNOSTICS="1")
        code, output = self.run_init([(b"Continue? [y/N]", b"n\n")],
                                    env=env, mode="--safe")
        self.assertNotEqual(code, 0)
        self.assertNotIn("gh-detail", output)
        self.assertNotIn("git-detail", output)
        self.assertEqual(self.github()["created"], 0)
        code, output = self.run_init([(b"Continue? [y/N]", b"y\n"),
                                     (b"Continue? [y/N]", b"y\n")],
                                    env=env, mode="--verbose")
        self.assertEqual(code, 0, output)
        self.assertIn("gh-detail", output)
        self.assertIn("git-detail", output)
        self.assertNotIn("credential-operation-hidden", output)

    def test_gpg_failures_do_not_expose_tool_diagnostics_in_verbose_mode(self):
        env = dict(self.env, TERM="dumb", FAKE_FAIL="gpg-list")
        code, output = self.run_init([], env=env, signing_key="A" * 40, mode="--verbose")
        self.assertNotEqual(code, 0)
        self.assertIn("GPG diagnostics suppressed", output)
        self.assertNotIn("private-gpg-diagnostic", output)
        self.assertEqual(self.github()["created"], 0)

    def test_cancel_pat_then_resume_without_duplicate_resources(self):
        env = dict(self.env)
        env.pop("CAUR_UPDATE_TOKEN")
        code, output = self.run_init([(b"Continue? [y/N]", b"y\n"),
                                     (b"Fine-grained PAT: ", signal.SIGINT)], env=env)
        self.assertNotEqual(code, 0)
        self.assertIn("caur init repo --resume", output)
        self.assertIn("1. Open the prefilled", output)
        self.assertIn("8. Confirm the repository scope", output)
        self.assertEqual(self.github()["created"], 1)
        self.assertEqual(self.github()["secret_names"], [])
        self.assertFalse((self.work / "repo").exists())
        self.assertEqual(self.checkpoint()["remote_id"], 42)
        self.assertIsNone(self.checkpoint()["key_home"])
        code, output = self.complete(resume=True)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.github()["created"], 1)
        self.assertTrue(self.checkpoint()["completed"])
        self.assertIn("[10/10] OK", output)
        self.assertTrue(self.github()["actions"])
        events = self.github()["events"]
        self.assertLess(events.index("push"), events.index("protection"))
        self.assertLess(events.index("protection"), events.index("actions:True"))

    def test_configuration_failure_reuses_generated_key_and_preserves_local_edits(self):
        env = dict(self.env, FAKE_FAIL="pages")
        code, output = self.complete(env=env)
        self.assertNotEqual(code, 0, output)
        fingerprint = self.checkpoint()["generated_fingerprint"]
        self.assertIsNotNone(fingerprint)
        readme = self.work / "repo/README.md"
        original = readme.read_text()
        readme.write_text(original + "\nUser work\n")
        code, output = self.complete(resume=True)
        self.assertNotEqual(code, 0, output)
        self.assertIn("no files overwritten", output)
        self.assertTrue(readme.read_text().endswith("User work\n"))
        readme.write_text(original)  # restore only this test's own edit
        code, output = self.complete(resume=True)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.checkpoint()["generated_fingerprint"], fingerprint)
        self.assertEqual(self.github()["events"].count("--quick-generate-key"), 1)
        self.assertEqual(self.github()["events"].count("--quick-add-key"), 1)

    def test_publication_without_reviewers_can_be_created_and_resumed(self):
        code, output = self.complete(env=dict(self.env, FAKE_FAIL="pages"))
        self.assertNotEqual(code, 0, output)
        self.assertIn("Configuring GitHub Pages to use GitHub Actions...", output)
        publication = self.github()["environments"]["repos/owner/repo/environments/publication"]
        self.assertEqual(publication["deployment_branch_policy"], {
            "protected_branches": True, "custom_branch_policies": False,
        })
        self.assertNotIn("reviewers", publication)
        self.assertNotIn("prevent_self_review", publication)
        self.assertFalse(self.github()["actions"])
        fingerprint = self.checkpoint()["generated_fingerprint"]

        code, output = self.complete(resume=True)
        self.assertEqual(code, 0, output)
        self.assertEqual(
            self.github()["environments"]["repos/owner/repo/environments/publication"],
            publication,
        )
        self.assertEqual(self.checkpoint()["generated_fingerprint"], fingerprint)
        self.assertEqual(self.github()["created"], 1)
        self.assertEqual(self.github()["events"].count("--quick-generate-key"), 1)
        self.assertIn("no mandatory PR approvals or publication reviewers", output)
        self.assertTrue(self.checkpoint()["completed"])

    def test_solo_branch_protection_keeps_checks_and_blocks_destructive_updates(self):
        code, output = self.complete()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.github()["branch_protection"], {
            "required_status_checks": {"strict": True, "contexts": ["validate"]},
            "enforce_admins": True,
            "required_pull_request_reviews": None,
            "restrictions": None,
            "allow_force_pushes": False,
            "allow_deletions": False,
        })
        self.assertIn("no mandatory PR approvals or publication reviewers", output)
        self.assertIn(
            "Next:\n1. Review docs/maintainers.md:\n"
            "   https://github.com/owner/repo/blob/main/docs/maintainers.md\n"
            "2. Back up the key and revocation certificate.\n"
            "3. To add a package, run caur package add github-user/project-repo",
            output.replace("\r\n", "\n"),
        )
        self.assertNotIn("Next: review", output)
        self.assertNotIn("Live publication has not been verified", output)
        documentation = (self.work / "repo/docs/maintainers.md").read_text()
        self.assertIn("caur package add github-user/project-repo", documentation)
        self.assertIn("PR approvals are not required", documentation)
        self.assertIn("Leave **Prevent self-review** disabled", documentation)
        self.assertNotIn("one approving review", documentation)

    def test_unexpected_required_reviews_keep_actions_disabled(self):
        code, output = self.complete(env=dict(self.env, FAKE_FAIL="review-policy"))
        self.assertNotEqual(code, 0, output)
        self.assertIn("branch protection could not be verified", output)
        self.assertFalse(self.github()["actions"])
        self.assertFalse(self.checkpoint()["completed"])

    def test_absent_review_rule_is_valid_for_solo_protection(self):
        code, output = self.complete(env=dict(self.env, FAKE_FAIL="review-rule-absent"))
        self.assertEqual(code, 0, output)
        self.assertTrue(self.github()["actions"])
        self.assertTrue(self.checkpoint()["completed"])

    def test_unknown_creation_outcome_requires_explicit_adoption(self):
        code, output = self.run_init([(b"Continue? [y/N]", b"y\n")],
                                    env=dict(self.env, FAKE_FAIL="create-timeout"))
        self.assertNotEqual(code, 0, output)
        self.assertIsNone(self.checkpoint()["remote_id"])
        self.assertTrue(self.checkpoint()["remote_requested"])
        code, output = self.run_init([(b"Continue? [y/N]", b"y\n"),
                                     (b"Continue? [y/N]", b"y\n"),
                                     (b"Continue? [y/N]", b"y\n")], resume=True)
        self.assertEqual(code, 0, output)
        self.assertIn("will not be silently adopted", output)
        self.assertEqual(self.github()["created"], 1)

    def test_push_timeout_resume_and_protection_failure_keep_actions_disabled(self):
        code, output = self.complete(env=dict(self.env, FAKE_FAIL="push-timeout"))
        self.assertNotEqual(code, 0, output)
        commit = self.checkpoint()["commit"]
        self.assertEqual(commit, self.github()["remote_commit"])
        self.assertFalse(self.github()["actions"])
        code, output = self.complete(resume=True, env=dict(self.env, FAKE_FAIL="protection"))
        self.assertNotEqual(code, 0, output)
        self.assertFalse(self.github()["actions"])
        code, output = self.complete(resume=True)
        self.assertEqual(code, 0, output)
        self.assertEqual(commit, self.checkpoint()["commit"])

    def test_resume_rejects_replaced_repository_before_secret_upload(self):
        env = dict(self.env)
        env.pop("CAUR_UPDATE_TOKEN")
        self.run_init([(b"Continue? [y/N]", b"y\n"),
                       (b"Fine-grained PAT: ", signal.SIGINT)], env=env)
        state = self.github()
        state["id"] = 999
        self.state_path.write_text(json.dumps(state))
        code, output = self.run_init([(b"Continue? [y/N]", b"y\n")], resume=True)
        self.assertNotEqual(code, 0, output)
        self.assertIn("identity", output)
        self.assertEqual(self.github()["secret_names"], [])

    def test_terminal_colors_and_dumb_terminal_fallback(self):
        env = dict(self.env, TERM="xterm-256color")
        env.pop("NO_COLOR")
        code, output = self.run_init([(b"Continue? [y/N]", b"n\n")], env=env)
        self.assertNotEqual(code, 0)
        for color in ("36", "33", "31"):
            self.assertIn("\x1b[" + color + "m", output)
        env["TERM"] = "dumb"
        code, output = self.run_init([(b"Continue? [y/N]", b"n\n")], env=env)
        self.assertNotEqual(code, 0)
        self.assertNotIn("\x1b[", output)

    def test_completion_highlights_package_add_command(self):
        env = dict(self.env, TERM="xterm-256color")
        env.pop("NO_COLOR")
        code, output = self.complete(env=env)
        self.assertEqual(code, 0, output)
        self.assertIn(
            "3. To add a package, run "
            "\x1b[1;36mcaur package add github-user/project-repo\x1b[0m",
            output,
        )

    def test_interrupted_primary_generation_reuses_primary_on_resume(self):
        code, output = self.run_init([(b"Continue? [y/N]", b"y\n")],
                                    env=dict(self.env, FAKE_FAIL="after-primary"))
        self.assertNotEqual(code, 0, output)
        self.assertIsNotNone(self.checkpoint()["key_home"])
        self.assertIsNone(self.checkpoint()["generated_fingerprint"])
        self.assertEqual(self.github()["secret_names"], [])
        code, output = self.complete(resume=True)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.github()["events"].count("--quick-generate-key"), 1)
        self.assertEqual(self.github()["events"].count("--quick-add-key"), 1)

    def test_unrelated_staged_file_is_not_committed(self):
        code, output = self.complete(env=dict(self.env, FAKE_FAIL="pages"))
        self.assertNotEqual(code, 0, output)
        repo = self.work / "repo"
        git = self.env["REAL_GIT"]
        blob = subprocess.check_output([git, "hash-object", "-w", "--stdin"],
                                       input=b"unrelated staged data", cwd=repo, env=self.env).decode().strip()
        subprocess.check_call([git, "update-index", "--add", "--cacheinfo",
                               "100644," + blob + ",unrelated-index-file"], cwd=repo, env=self.env)
        code, output = self.complete(resume=True)
        self.assertNotEqual(code, 0, output)
        self.assertIn("Git index contains unrelated", output)
        self.assertEqual(subprocess.run([git, "rev-parse", "--verify", "HEAD"], cwd=repo,
                                       env=self.env, capture_output=True).returncode, 128)
        self.assertNotIn("remote_commit", self.github())

    def test_existing_signing_key_does_not_generate_a_dedicated_key(self):
        home = self.home / ".gnupg"
        home.mkdir(mode=0o700)
        subprocess.run(
            [self.env["REAL_GPG"], "--batch", "--pinentry-mode", "loopback",
             "--passphrase-fd", "0", "--quick-generate-key",
             "existing fixture <fixture@example.invalid>", "ed25519", "sign", "1d"],
            input=self.env["CAUR_SIGNING_PASSPHRASE"].encode(), env=self.env,
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        listing = subprocess.check_output(
            [self.env["REAL_GPG"], "--with-colons", "--list-secret-keys"],
            env=self.env, stderr=subprocess.DEVNULL, text=True,
        )
        fingerprint = next(line.split(":")[9] for line in listing.splitlines()
                           if line.startswith("fpr:"))
        code, output = self.run_init(
            [(b"Continue? [y/N]", b"y\n"), (b"Continue? [y/N]", b"y\n")],
            signing_key=fingerprint,
        )
        self.assertEqual(code, 0, output)
        self.assertEqual(self.checkpoint()["signing_key"], fingerprint)
        self.assertIsNone(self.checkpoint()["key_home"])
        self.assertNotIn("--quick-generate-key", self.github()["events"])
