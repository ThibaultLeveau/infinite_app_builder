"""Shared workspace application logic for HTML and versioned API entry points."""

from uuid import UUID

from devloop.storage.workspace import WorkspaceRepository
from devloop.workflow import contracts as c


class Workspace:
    def __init__(self, repository: WorkspaceRepository):
        self.repository = repository

    def projects(self):
        return [c.Project(**item) for item in self.repository.projects()]

    def project(self, identity: UUID):
        return c.Project(**self.repository.project(str(identity)))

    def create_project(self, data: c.ProjectCreate, key: UUID):
        return c.Project(**self.repository.save_project(data.model_dump(mode="json"), str(key)))

    def update_project(self, identity: UUID, data: c.ProjectUpdate, key: UUID):
        return c.Project(
            **self.repository.save_project(data.model_dump(mode="json"), str(key), str(identity))
        )

    def folders(self, project_id: UUID):
        return [c.Folder(**item) for item in self.repository.folders(str(project_id))]

    def create_folder(self, project_id: UUID, data: c.FolderInput, key: UUID):
        return c.Folder(
            **self.repository.create_folder(str(project_id), data.model_dump(), str(key))
        )

    def chats(self, project_id: UUID, folder_id: UUID | None = None):
        return [
            c.Chat(**item)
            for item in self.repository.chats(
                str(project_id), str(folder_id) if folder_id else None
            )
        ]

    def chat(self, identity: UUID):
        return c.Chat(**self.repository.chat(str(identity)))

    def create_chat(self, project_id: UUID, data: c.ChatInput, key: UUID):
        values = data.model_dump(mode="json")
        values["title"] = data.title or " ".join(data.message.split())[:80]
        return c.Chat(**self.repository.create_chat(str(project_id), values, str(key)))

    def update_chat(self, identity: UUID, data: c.ChatUpdate, key: UUID):
        return c.Chat(
            **self.repository.update_chat(str(identity), data.model_dump(mode="json"), str(key))
        )

    def messages(self, chat_id: UUID):
        return [c.Message(**item) for item in self.repository.messages(str(chat_id))]

    def create_message(self, chat_id: UUID, data: c.MessageInput, key: UUID):
        return c.Message(
            **self.repository.create_message(str(chat_id), data.model_dump(), str(key))
        )

    def decisions(self, project_id: UUID):
        return c.DecisionsView(**self.repository.decisions(str(project_id)))

    def save_decisions(self, project_id: UUID, data: c.DecisionsInput, key: UUID):
        return c.DecisionsView(
            **self.repository.save_decisions(str(project_id), data.model_dump(), str(key))
        )

    def loop(self, project_id: UUID):
        values = self.repository.loop(str(project_id)) or {"project_id": project_id}
        return c.LoopSettings(**values)

    def save_loop(self, project_id: UUID, data: c.LoopInput, key: UUID):
        return c.LoopSettings(
            **self.repository.save_loop(str(project_id), data.model_dump(), str(key))
        )

    def integrations(self):
        saved = {item["kind"]: item for item in self.repository.integrations()}
        defaults = {"github": c.GitHubConfig(), "codex": c.CodexConfig(), "ssh": c.SSHConfig()}
        return [
            c.Integration(**saved.get(kind, {"kind": kind, "version": 0, "config": config}))
            for kind, config in defaults.items()
        ]

    def save_integration(self, data: c.GitHubInput | c.CodexInput | c.SSHInput, key: UUID):
        return c.Integration(**self.repository.save_integration(data.model_dump(), str(key)))
