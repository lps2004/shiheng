from __future__ import annotations

import pytest
from pydantic import ValidationError

from shiheng.application.share_contracts import (
    DEFAULT_SHARE_TTL_DAYS,
    MAX_SHARE_TTL_DAYS,
    SHARE_SCHEMA_VERSION,
    ShareLinkCreateRequest,
    hash_share_token,
)


def test_share_token_hash_is_deterministic_and_does_not_embed_token() -> None:
    token = "raw-secret-token-for-share-link-test"
    digest = hash_share_token(token)
    assert len(digest) == 64
    assert digest == hash_share_token(token)
    assert digest != hash_share_token(token + "x")
    assert token not in digest
    assert SHARE_SCHEMA_VERSION == "p1-share-v1"


def test_share_link_create_request_bounds_and_forbids_extra_fields() -> None:
    default = ShareLinkCreateRequest()
    assert default.expires_in_days == DEFAULT_SHARE_TTL_DAYS == 7
    assert ShareLinkCreateRequest(expires_in_days=1).expires_in_days == 1
    assert (
        ShareLinkCreateRequest(expires_in_days=MAX_SHARE_TTL_DAYS).expires_in_days
        == 90
    )
    for bad in (0, -1, 91):
        with pytest.raises(ValidationError):
            ShareLinkCreateRequest(expires_in_days=bad)
    with pytest.raises(ValidationError):
        ShareLinkCreateRequest(expires_in_days=7, household_id="h1")