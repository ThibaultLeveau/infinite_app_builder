"""Synthetic target: completion is initially lost when the store is reloaded."""

import json


class Store:
    def __init__(self, path):
        self.path = path
        self.tasks = json.loads(path.read_text()) if path.exists() else []

    def add(self, title):
        self.tasks.append({"title": title, "completed": False})
        self.path.write_text(json.dumps(self.tasks))

    def complete(self, index):
        self.tasks[index]["completed"] = True
