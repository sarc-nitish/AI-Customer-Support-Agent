"""Placeholder memory module for future enhancements."""

class MemoryStore:
    def __init__(self) -> None:
        self._items = []

    def add(self, item: str) -> None:
        self._items.append(item)

    def all(self) -> list:
        return list(self._items)
