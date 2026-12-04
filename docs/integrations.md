# Connect your tools

Open **Workspace settings → Integrations**. The four-step guide connects GitHub, Codex and
Remote SSH and ends with a review of what has been verified. You can leave and
return; setup is saved on the server. Each provider can be configured independently.

These are real provider connections. No token, private key or credential-reference
name is needed in the normal setup flow. Signing in requires your own account;
DevLoop does not inherit the credentials used by a developer’s terminal or editor.

**GitHub publishing creates real issues and draft PRs from reviewed text changes.**
The separate **Development** workflow can generate a static application, verify it
in isolation, publish and merge through the trusted publisher, then deploy over
SSH. It requires explicit project configuration and Start. AI replies in saved
chats remain unavailable; fixture workflows remain explicitly labeled.

## GitHub

1. Select **Set up GitHub → Connect GitHub**. For an organization, expand the
   organization option and enter its name; you need permission to register an App.
2. Select **Continue on GitHub**. GitHub shows a prefilled private App registration.
   Confirm it. The App requests write access to issues, repository contents and
   pull requests, plus metadata, checks and commit statuses read. You choose the repositories it can access.
3. On returning to DevLoop, select **Finish connecting GitHub**.
4. Open **Choose repositories on GitHub**. Install your App on selected repositories.
   Return to DevLoop and select **I installed it · check access**.
5. Select a repository from the verified list and choose **Verify repository**.

Your App belongs to you. DevLoop’s platform repository is excluded from target
selection. A repository selection here records verified access; it does not
create a project or start a run. Repositories outside the installation are never
accepted merely because their names were typed into an API request.

If the list is empty, add a separate target repository to the App installation.
For permission or rate-limit errors, check the installation in GitHub Settings
and retry. The initial integration supports fewer than 1,000 selected repositories.
App registration expires after 15 minutes in DevLoop; start again if necessary.
If GitHub rejects the registration form, return to DevLoop, expand **Disconnect
or restart setup**, and select **Restart GitHub setup** before continuing on
GitHub. This generates a fresh manifest and invalidates the previous return link.
An expired setup instead shows **Connect GitHub** again.
The manifest includes both required URLs (App homepage and webhook configuration);
webhook delivery is disabled and no events are subscribed.
An ambiguous registration exchange may require deleting the unused App in GitHub
before retrying. DevLoop never silently creates another App.

**Disconnect GitHub** removes the local App credentials. To revoke access at
GitHub, also uninstall/delete the DevLoop App in GitHub Settings. Changing to a
different App owner requires disconnecting the current App first.

Existing Apps must add **Checks: Read-only** and **Commit statuses: Read-only**
before autonomous Development can start publishing. **Read and write** also
satisfies these read requirements; DevLoop still requests only read access to
checks/statuses on each repository-scoped token. Missing permissions remain an error.
Save changes under the App's **Permissions & events**, then open its installation
under **Settings → Applications → Installed GitHub Apps → Configure** and approve
the new permissions. These are separate steps: an installation retains its old
permissions until the account owner accepts the update. The connector cannot
approve the update on the owner's behalf. See GitHub's
[permission approval guide](https://docs.github.com/en/apps/using-github-apps/approving-updated-permissions-for-a-github-app).
Manual reviewed publishing keeps its previous
permissions. Runtime checks inspect the actual installation permissions and the
exact PR commit; a saved connection alone does not establish these permissions.

The flow uses GitHub’s official [App manifest registration](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest).

## Codex

1. Select **Set up Codex → Sign in with ChatGPT**.
2. Copy the one-time code and open the sign-in link. Complete sign-in with OpenAI.
3. Return to DevLoop. It detects completion and shows the connected account.
4. Choose a model and select **Test a response**. This sends a short, fixed
   connection-test prompt and consumes a small amount of your account allowance.

Device login must be enabled in ChatGPT security settings or permitted by your
workspace administrator. A compatible account with Codex access is required.
The model list is a catalog; only the completed response check verifies inference
access. “Signed in” and “Response verified” therefore appear separately.

An expired/declined sign-in can be restarted. If already signed in, **Check
existing sign-in** verifies the saved session. A failed response check may mean
usage limits or unavailable model access; retry or select another listed model.
**Disconnect Codex** signs out locally and removes this workspace’s credential
home. This does not sign you out of your other devices.

The service pins Codex CLI/app-server 0.155.0 and uses its supported
[device-code authentication](https://learn.chatgpt.com/docs/auth) and
[app-server protocol](https://learn.chatgpt.com/docs/app-server). It never copies
the operator’s personal auth cache. The test uses an empty temporary workspace,
disabled tools, a fixed prompt and bounded process lifetime. Development uses
the same protected connector with validated role outputs and a bounded context
containing static source. Tools remain disabled; target tests execute only in the
isolated runner. Token usage and model-call limits are persisted per cycle.

## SSH

1. Select **Set up Remote SSH**. Enter a public server hostname/IP, SSH username
   and existing writable workspace directory. Port 22 is the default.
2. Select **Create connection key**. DevLoop generates a dedicated SSH key and
   shows an authorization command containing only its public key.
3. Open your server’s trusted console as the selected SSH user and run the command.
   It authorizes the public key and prints the server’s Ed25519 host fingerprint.
4. Copy the `SHA256:…` value into **Server fingerprint** and select **Verify SSH
   connection**.

The check verifies host identity, key authentication, directory permissions and
Git availability. If the server rejects the key, rerun the current authorization
command as the selected SSH user, then retry. The command keeps existing keys,
starts DevLoop's key on its own line even when the file has no final newline,
and sets the required directory/file permissions. Rerunning it does not duplicate
an already installed entry. Existing setup pages receive the corrected command
without disconnecting or generating another key. See the
[OpenSSH authorized-key format](https://man.openbsd.org/sshd.8#AUTHORIZED_KEYS_FILE_FORMAT).

Errors distinguish rejected authentication, missing/inaccessible directories,
insufficient workspace permissions and missing Git. Provider output is never
shown. The check does not clone code or run a target application. Create the
workspace directory on the server and install Git if the check reports these
prerequisites missing. Use a dedicated account with the access you intend to grant.

Private/loopback/metadata addresses are intentionally unsupported. The server
must offer an Ed25519 host key and permit public-key authentication. No SSH agent,
personal SSH config, forwarding or password is used. A changed fingerprint stops
the check: inspect it through your trusted server console before accepting a new
value. [OpenSSH warns that a key scan alone cannot authenticate a server](https://man.openbsd.org/ssh-keyscan).

**Disconnect Remote SSH** deletes DevLoop’s private key. Also remove the line
ending in `devloop-connection` from the server’s `~/.ssh/authorized_keys` to revoke
that authorization. Reconnecting after deletion generates a new key.

## Review and recovery

The Review page shows the account, selected repository, response-check result
and SSH host. Verification is considered current for 15 minutes; recheck after
that or after changing provider permissions. Saved state is not a continuous
health guarantee. A queued request is never shown as a verified connection.

Cancel stops pending work and fences its result. It does not undo an App created
on GitHub or remove a public key installed on your server. Use Disconnect and the
provider’s own access controls to revoke existing authorization.

Interrupted operations become retryable errors after lease recovery. A process
restart does not silently restart sign-in. If the browser loses its connection,
it shows this and retries status updates. Reload manually when JavaScript is off.

## Service unavailable

The connection service must be running on the current deployment, have database
access and own its credential volume. Operators can check its container state
and heartbeat following the [deployment guide](deployment.md#connection-service).
Do not share raw auth files, callback URLs, one-time codes, or credential backups
in logs or support tickets. The ordinary status API contains no login challenge.

Older profiles are retained at `/settings/profiles` and through the original
profile API for compatibility. Their credential-reference fields are not used
by the new setup. Existing non-secret configuration is carried into the wizard
without connecting or enabling anything automatically.

## Publish to GitHub

After verifying a separate repository, select **Open GitHub publishing**.

- **New issue:** enter a title and description, choose **Review request**, then
  **Create issue on GitHub**.
- **New draft pull request:** enter a title, description, file path and complete
  replacement text, review the saved contents, then **Create commit and draft PR**.
  The form handles one file; the API accepts up to 10 files. Each file allows
  12,000 characters, with 24 KB total UTF-8 content and a 64 KiB HTTP request limit.

The review is persisted before any external write. A completed request links to
its real GitHub issue or PR. PRs use a fresh `devloop/<request UUID>` branch and
the verified base commit. Existing files are replaced in full and their regular
file mode is preserved. This manual publishing flow does not update the default
branch or merge. No AI code
generation or code checks run here; existing GitHub Actions may run on normal
push/PR events. Workflow files, directories, symlinks and submodules are excluded.
Repositories must already have an initial commit for PRs; issues also work in
empty repositories. Large/truncated repository trees exceed this bounded editor.

The App has write permissions, but account/repository discovery uses a read-only
token. Each publishing token is restricted to that one selected repository and
the permissions its action needs. Write credentials are exclusive to the trusted
publisher, separate from Codex, SSH and target jobs. Existing read-only setup must
be reconnected once after this upgrade; no credentials are copied automatically.

### Publishing recovery

If access is stale, verify the repository again. A draft whose connection changed
must be prepared again; an interrupted request can be reconciled after verifying
the same repository and installation. If the base branch changed after review,
prepare a fresh request against the newly verified commit.

**Needs attention** means GitHub success has not been confirmed. Select
**Reconcile with GitHub** to inspect saved progress and look for the existing
operation marker. A branch/commit may already exist even if no PR was confirmed.
Do not create a replacement request until you have checked GitHub: an issue or PR
whose POST response was lost is never blindly sent again. If GitHub still cannot
confirm it (or the marker/object was manually removed), the request stays in
attention for manual inspection. Successful recovery can finish remaining safe
steps. Disconnection stops further calls but cannot undo a write already in flight.

## Repository creation permission

New project creation requires connected GitHub and SSH profiles. Existing-repository
selection works with the existing App permissions. To create a repository, the App
also needs **Repository creation: read and write** (`repository_creation: write`).
New registrations request it automatically. For an existing App, open its GitHub
**Settings → Developer settings → GitHub Apps → Permissions & events**, enable
that permission, save, then approve the update in the account's installation
settings. Run **Check access** again in DevLoop. No new credential store or personal
token is needed; existing publishing tokens remain scoped to their chosen repository.

This narrow permission supports personal and organization repositories; the
connected account owns the new repository. DevLoop creates it empty using the
chosen public/private visibility, then verifies installation access. It never
requests repository administration, deletion or transfer privileges. GitHub's
[permission announcement](https://github.blog/changelog/2026-10-13-github-app-improvements-for-least-privilege-and-management/)
and [creation API](https://docs.github.com/en/rest/repos/repos#create-a-repository-for-the-authenticated-user)
describe the supported permission.

If a creation request reports an uncertain result, refresh repository discovery
and inspect GitHub. Grant the App access if the created repository is missing from
its installation. An attempted name cannot be blindly resubmitted. Existing SSH
configuration defines the browsing root; browsing does not run project code.
