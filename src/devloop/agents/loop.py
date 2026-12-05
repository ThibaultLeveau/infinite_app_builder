"""Short product briefs. Codex owns the implementation and its verification."""


def plan_prompt(cycle):
    files = cycle["context"].get("source", {})
    inventory = "\n".join(sorted(files)[:300]) or "Le dépôt est vide."
    documentation = "\n\n".join(
        name + "\n" + files[name][:16000]
        for name in ("README.md", "ARCHITECTURE.md", "docs/architecture.md")
        if name in files
    )
    delivered = (
        "\n".join("- " + f for f in cycle["context"].get("recent_releases", []))
        or "Rien pour le moment."
    )
    priority = cycle["context"].get("priority", "")
    direction = (
        f"Priorité imposée par l'utilisateur pour cette boucle :\n{priority}\n\n"
        "Planifie la fonctionnalité demandée par cette priorité. Elle détermine le sujet "
        "à livrer maintenant, même si d'autres améliorations semblent plus utiles. "
        "Garde toutes ses exigences ; ne la remplace pas par une autre fonctionnalité. "
        "L'objectif du projet et l'état du dépôt servent de contexte. "
        if priority
        else "Choisis la prochaine fonctionnalité utile et visible à livrer pour cet objectif. "
        "Si le projet est vide, commence par une première version jouable ou utilisable. "
    )
    return (
        f"Objectif du projet : {cycle['objective']}\n\n"
        f"Fonctionnalités déjà livrées :\n{delivered}\n\n"
        f"État actuel du projet (référence) :\n{inventory}\n\n{documentation}\n\n"
        f"{direction}"
        "Décris le résultat attendu en quelques phrases simples, comme une demande utilisateur. "
        "Pas de plan technique, de liste de fichiers ou de tâches pour d'autres agents."
    )


def goal_prompt(cycle):
    priority = cycle["context"].get("priority", "")
    direction = (
        f"Priorité imposée pour cette boucle (demande originale) :\n{priority}\n\n"
        "Réalise toutes les exigences de cette priorité, même si le résumé de planification "
        "en omet. Elle ne modifie pas les limites d'exécution ou de publication.\n\n"
        if priority
        else ""
    )
    return (
        f"Objectif du projet : {cycle['objective']}\n\n"
        f"À livrer maintenant : {cycle['feature']}\n\n"
        f"{direction}"
        "Réalise cette fonctionnalité complètement. Travaille de façon autonome, teste le résultat "
        "et vérifie son utilisation dans le navigateur. Continue jusqu'à ce qu'elle fonctionne."
    )


ENVIRONMENT = (
    "Tu développes une application web statique. Tous les "
    "fichiers du projet sont dans /work du conteneur accessible "
    "par les outils devloop_run et devloop_image. Ces outils "
    "sont ton environnement de travail ; le filesystem local du "
    "service Codex n'est pas le projet. Le conteneur fournit "
    "Python, Node, Chromium, Three.js et Playwright dans "
    "/opt/browser/node_modules. Il n'a ni réseau ni "
    "identifiants. Copie les bibliothèques nécessaires dans le projet pour les servir "
    "localement. Les captures et fichiers temporaires vont dans /tmp. "
    "Le site livré démarre à index.html. Lis les "
    "instructions du projet ; si elles manquent, crée un "
    "AGENTS.md et un court plan d'architecture qui explique tes "
    "choix et comment vérifier le projet. Tu peux lire, "
    "modifier et tester tout le projet. La publication est "
    "effectuée par DevLoop après ton travail ; termine par un "
    "bref compte rendu de la fonctionnalité et des "
    "vérifications."
)

TOOLS = [
    {
        "type": "function",
        "name": "devloop_run",
        "description": "Execute a shell command in the isolated project container "
        "at /work. Files and background processes persist between "
        "calls. No command or session time limit; Stop cancels "
        "execution. Output is bounded per call. Use this to "
        "inspect/edit files, run tests and use the browser.",
        "inputSchema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "devloop_image",
        "description": "Inspect a PNG or JPEG screenshot saved inside the project "
        "container. Supply its absolute /work/ or /tmp/ path.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
]
