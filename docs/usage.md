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

**Arrêt** prevents further stages and cancels the running Codex/command process.
Wait for “À l’arrêt” before editing configuration. Completed command snapshots and
the Codex thread survive. A command interrupted before its snapshot may lose its
unfinished edits. An external write already in flight cannot be recalled; its
checkpoint is reconciled on the next Start before another write is attempted.

**Marche** resumes the same feature and Goal. Saving settings while stopped cancels
the unfinished cycle and makes the next Start use the edited objective/target
settings. The selected repository/folder identity is fixed for the project.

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
