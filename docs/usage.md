# Use your workspace

## Create a project

Connect GitHub, Codex and Remote SSH in **Workspace settings**. Existing verified
connections survive the reset. Choose a Codex model that offers extra-high
reasoning; the loop checks the actual model catalog before starting inference.

Select **Créer un projet**, enter a name and a single objective in ordinary
language. For example: “Un jeu en 3D où un homme conduit une tondeuse dans son jardin.”
Select a repository from verified GitHub discovery and an existing child folder
from the SSH picker. You can explicitly create an empty GitHub repository through
the picker if the App has repository-creation permission.

Enter the application's already provisioned HTTPS origin, unused local serving
port and optional proxy socket. The folder must be empty or owned by this project.
DevLoop never uses its own repository as a target. See the
[static release recipe](deployment.md#static-application-release-recipe).
Saving the project does not execute anything.

## Marche / Arrêt

**Marche** starts or resumes the project. Its only workflow repeats:

1. Read the current repository and choose the next useful visible feature.
2. Give that feature to a native Codex Goal at extra-high reasoning. Codex owns
   implementation and verification, with commands, editing and browser access
   confined to an isolated project container.
3. Run fresh isolated checks, create an issue/branch/PR, respect GitHub checks and
   protection, merge, deploy the exact verified files, and verify public HTTPS.

A failed application check returns to the same Goal for correction. One successful
release completes the cycle; the next feature follows without a scheduled delay.
There are no local time, token, call or correction budgets. Provider account quotas,
model context windows and container/file resource bounds remain real constraints.

Codex checks the feature and affected regressions, then hands it to the release
checks so you can try the result yourself. It is instructed to reuse still-valid
test results after resumption and avoid repeating a full campaign without a new
change or failure. Automated verification does not replace your playtesting or
establish performance on your device.

**Arrêt** prevents further stages and cancels the running Codex/command process.
Wait for “À l’arrêt” before editing configuration. Completed command snapshots and
the Codex thread survive. A command interrupted before its snapshot may lose its
unfinished edits. An external write already in flight cannot be recalled; its
checkpoint is reconciled on the next Start before another write is attempted.

**Marche** resumes the same feature and Goal. Saving settings while stopped cancels
the unfinished cycle and makes the next Start use the edited objective/target
settings. The selected repository/folder identity is fixed for the project.

## Choose the next subject

On the project page, enter a **Priorité pour la prochaine boucle** and select
**Enregistrer la priorité**. For example: “Ajouter une course à deux joueurs
avec un classement à la fin.” This saves one pending subject, even while the
project is running. It does not start execution or change the project's objective.

The next newly created cycle takes the priority exactly once. Planning develops
that request into the next feature, and the original text also becomes the native
Goal's objective. Existing execution, static-target and release checks still apply.
The page distinguishes the pending priority from **Priorité de cette boucle**.
After that cycle, autonomous feature selection resumes unless you save another
priority. Empty the field and save to remove a pending priority; saving new text
replaces it. There is one pending subject, not a backlog.

A cycle already created, including repository reading or planning, keeps its
original scope. Arrêt/Marche, errors and restarts resume that cycle; any new
priority waits for the following one. Saving project settings while stopped
cancels the unfinished cycle as before: its consumed priority remains in history
and is not queued again. A separate pending priority survives a settings edit.

If another tab saves or the worker takes the priority while you are editing, the
server rejects the stale version. Your draft stays visible; copy it, reload the
current state and save again if still needed. Page refreshes never overwrite a
draft while you type. A saved priority is durable across service restarts.

## Read progress

The project page shows the current phase, feature, actual stop state, cumulative
token use and the latest 30 verified releases. A release entry links to the running
application and its GitHub changes. Corrections never appear as releases.
Unavailable services, authentication failures and ambiguous external writes are
shown as failures or unavailable execution, never successful delivery.

If a provider quota expires or access changes, resolve it in Settings then use
Marche again. A changed target identity requires saving the stopped project or
creating a new project with fresh source selection. A conflicting GitHub default
branch or removed operation marker requires operator inspection; DevLoop never
bypasses branch protection or invents a successful write.
