"""Publisher attribution is independent of translated article words."""

from urllib.parse import urlsplit

from src.core.security.utils import decrypt_data


def source_label(
    label_encrypted: str | None, url_encrypted: str | None, public_url: str | None
) -> str:
    """Use a person's source name or the source hostname, never a foreign article title."""
    if label_encrypted is not None:
        return decrypt_data(label_encrypted)
    address = decrypt_data(url_encrypted) if url_encrypted is not None else public_url
    return urlsplit(address).hostname or "" if address else ""
