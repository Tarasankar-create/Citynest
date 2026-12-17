from django.core.files.storage import storages


def private_storage():
    """Storage for identity/KYC files.

    USE_R2_STORAGE=True  -> private R2 bucket, URLs are signed and expire.
    USE_R2_STORAGE=False -> local media/ folder (same as every other upload).

    Used as a callable (storage=private_storage) so migrations only record this
    function, and switching the toggle never creates new migrations.
    """
    return storages["private"]
