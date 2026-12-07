"""
Per-user settings manager backed by SQLite `BotDatabase`.
Preserves original API (`get`, `set`, `update`, `reset`) while synchronizing
with the central admin-editable database.
"""

from database import db


class UserSettings:
    def get(self, user_id: int) -> dict:
        return db.get_user_settings(user_id)

    def set(self, user_id: int, key: str, value) -> dict:
        return db.update_user_settings(user_id, {key: value})

    def update(self, user_id: int, updates: dict) -> dict:
        return db.update_user_settings(user_id, updates)

    def reset(self, user_id: int) -> dict:
        return db.reset_user_settings(user_id)


user_settings = UserSettings()
