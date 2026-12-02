"""Starts Foundry Local once and loads models from its catalog.

FoundryLocalManager is a singleton, so the chat model and the embedding model must share it.
"""
from foundry_local_sdk import Configuration, FoundryLocalManager

from config import FOUNDRY_APP_NAME

_manager = None


def get_manager():
    global _manager
    if _manager is None:
        FoundryLocalManager.initialize(Configuration(app_name=FOUNDRY_APP_NAME))
        _manager = FoundryLocalManager.instance
        _manager.download_and_register_eps()
    return _manager


def load_model(alias, label):
    """Download (if needed) and load a catalog model; returns the loaded model."""
    model = get_manager().catalog.get_model(alias)
    model.download(lambda p: print(f"\r{label} indiriliyor: {p:.1f}%", end=""))
    print()
    model.load()
    return model