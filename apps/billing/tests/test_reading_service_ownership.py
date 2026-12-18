"""Tests that submission and disposition workflows have distinct service owners.

Covers:
- The submission workflow and the disposition workflow are reachable through
  separate public service owners.
- Each owner exposes only its own workflow entry point.
- ``ReadingSubmissionResult`` is a plain named-field result, so callers read
  attributes instead of relying on a tuple/index compatibility surface.
"""

import pytest

from apps.billing.services import (
    ReadingReviewService,
    ReadingSubmissionInput,
    ReadingSubmissionResult,
    ReadingSubmissionService,
)


class TestReadingWorkflowServiceOwnership:
    def test_submission_workflow_has_a_dedicated_owner(self):
        public_attrs = [
            name for name in vars(ReadingSubmissionService) if not name.startswith("_")
        ]
        assert public_attrs == ["submit_reading"]
        assert callable(ReadingSubmissionService.submit_reading)
        assert ReadingSubmissionInput is not None

    def test_disposition_workflow_has_a_dedicated_owner(self):
        assert callable(ReadingReviewService.approve_reading)
        assert callable(ReadingReviewService.hold_reading)
        assert callable(ReadingReviewService.reject_reading)

    def test_submission_owner_does_not_expose_disposition(self):
        for transition in ("approve_reading", "hold_reading", "reject_reading"):
            assert not hasattr(ReadingSubmissionService, transition)

    def test_disposition_owner_does_not_expose_submission(self):
        assert not hasattr(ReadingReviewService, "submit_reading")

    def test_submission_result_exposes_named_fields_only(self):
        result = ReadingSubmissionResult(reading=None, tariff=None, calc_result={})

        assert result.is_replay is False
        with pytest.raises(TypeError):
            tuple(result)
        with pytest.raises(TypeError):
            result[0]
