"""Closed value sets shared by the models, the migration and the JSON Schemas."""
from __future__ import annotations

import enum


class OutputType(str, enum.Enum):
    """What kind of IP artefact a row describes."""

    CHAPTERS = "chapters"
    SHOW_NOTES = "show_notes"
    QUOTE_CARD = "quote_card"
    CLIP_SCRIPT = "clip_script"


class ReviewStatus(str, enum.Enum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class VersionSource(str, enum.Enum):
    """Whether a version was produced by a model or typed/edited by a person."""

    AI = "ai"
    HUMAN = "human"


class FlagType(str, enum.Enum):
    THIRD_PARTY_PERSONAL = "third_party_personal"
    UNPUBLISHED_BUSINESS = "unpublished_business"
    UNLICENSED_BRAND = "unlicensed_brand"
    OTHER = "other"


class Detector(str, enum.Enum):
    RULE = "rule"
    MODEL = "model"


class Disposition(str, enum.Enum):
    """Reviewer verdict on a sensitive span.

    ``pending`` is the only state without an accountable reviewer, so it is the
    only one allowed to leave ``disposed_by`` empty.
    """

    PENDING = "pending"
    KEEP = "keep"
    REMOVE = "remove"
    NEED_LICENSE = "need_license"


#: ``disposition`` values that require a reviewer id (mirrors the CHECK constraint).
DISPOSITIONS_REQUIRING_REVIEWER = tuple(
    d.value for d in Disposition if d is not Disposition.PENDING
)
