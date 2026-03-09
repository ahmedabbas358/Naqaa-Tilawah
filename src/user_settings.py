import json
import os
import logging
from config import SETTINGS_DIR, DEFAULT_SETTINGS

logger = logging.getLogger(__name__)

class UserSettings:
    """Manages per-user settings stored as JSON files."""
    
    def __init__(self):
        self._cache = {}
    
    def _get_path(self, user_id: int) -> str:
        return os.path.join(SETTINGS_DIR, f"{user_id}.json")
    
    def get(self, user_id: int) -> dict:
        """Get settings for a user, returns defaults if not found."""
        if user_id in self._cache:
            return self._cache[user_id]
        
        path = self._get_path(user_id)
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
                # Merge with defaults (in case new settings were added)
                merged = {**DEFAULT_SETTINGS, **settings}
                self._cache[user_id] = merged
                return merged
            except Exception as e:
                logger.error(f"Error loading settings for {user_id}: {e}")
        
        self._cache[user_id] = DEFAULT_SETTINGS.copy()
        return self._cache[user_id]
    
    def set(self, user_id: int, key: str, value) -> dict:
        """Set a specific setting for a user."""
        settings = self.get(user_id)
        settings[key] = value
        self._cache[user_id] = settings
        self._save(user_id, settings)
        return settings
    
    def update(self, user_id: int, updates: dict) -> dict:
        """Update multiple settings at once."""
        settings = self.get(user_id)
        settings.update(updates)
        self._cache[user_id] = settings
        self._save(user_id, settings)
        return settings
    
    def reset(self, user_id: int) -> dict:
        """Reset user settings to defaults."""
        self._cache[user_id] = DEFAULT_SETTINGS.copy()
        self._save(user_id, self._cache[user_id])
        return self._cache[user_id]
    
    def _save(self, user_id: int, settings: dict):
        path = self._get_path(user_id)
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Error saving settings for {user_id}: {e}")


# Global instance
user_settings = UserSettings()
