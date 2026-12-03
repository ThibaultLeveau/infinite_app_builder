"""Shared application service for operator-reviewed external writes."""

from devloop.workflow.publishing_contracts import PublicationView


def view(value):
    return PublicationView(
        **value,
        base_commit=value["checkpoint"].get("base_sha"),
        commit=value["checkpoint"].get("commit"),
    )


class Publishing:
    def __init__(self, repository):
        self.repository = repository

    def listing(self):
        return [view(v) for v in self.repository.listing()]

    def get(self, identity):
        return view(self.repository.get(str(identity)))

    def prepare(self, data, key):
        return view(self.repository.prepare(data.model_dump(mode="json"), key))

    def enqueue(self, identity, data, key):
        return view(self.repository.enqueue(str(identity), data.model_dump(mode="json"), key))
