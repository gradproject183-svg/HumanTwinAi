"""Delete photos from object storage (called by account deletion and, once more later, by the RQ worker)."""

from app.media.storage import StorageService


def delete_photos(keys: list[str]) -> int:
    """Deleting a photo that is already gone is not an error, so this can be repeated."""
    storage = StorageService()
    for key in keys:
        storage.delete(key)
    return len(keys)
