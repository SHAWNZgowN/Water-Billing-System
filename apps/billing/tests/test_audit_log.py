import pytest

from apps.billing.models import AuditLog
from apps.billing.tests.factories import AuditLogFactory, UserFactory


class TestAuditLogCreation:
    def test_can_create_audit_log(self, db):
        user = UserFactory()
        log = AuditLog.objects.create(
            actor=user,
            action="test_create",
            target_type="billing.TestModel",
            target_id=1,
        )
        assert log.pk is not None
        assert log.action == "test_create"
        assert log.timestamp is not None

    def test_str_representation(self, db):
        log = AuditLogFactory(action="created_thing", target_type="billing.Widget", target_id=42)
        assert "created_thing" in str(log)
        assert "billing.Widget#42" in str(log)

    def test_snapshots_can_be_null(self, db):
        log = AuditLogFactory(old_snapshot=None, new_snapshot=None)
        assert log.old_snapshot is None
        assert log.new_snapshot is None

    def test_snapshots_store_json(self, db):
        old = {"field": "old_value"}
        new = {"field": "new_value"}
        log = AuditLogFactory(old_snapshot=old, new_snapshot=new)
        log.refresh_from_db()
        assert log.old_snapshot == old
        assert log.new_snapshot == new


class TestAuditLogImmutability:
    def test_cannot_update_existing_record(self, db):
        log = AuditLogFactory()
        log.action = "tampered"
        with pytest.raises(ValueError, match="immutable"):
            log.save()

    def test_cannot_delete_single_record(self, db):
        log = AuditLogFactory()
        with pytest.raises(ValueError, match="cannot be deleted"):
            log.delete()

    def test_cannot_bulk_delete(self, db):
        AuditLogFactory.create_batch(3)
        with pytest.raises(ValueError, match="cannot be deleted"):
            AuditLog.objects.all().delete()

    def test_record_persists_after_failed_delete(self, db):
        log = AuditLogFactory()
        pk = log.pk
        with pytest.raises(ValueError):
            log.delete()
        assert AuditLog.objects.filter(pk=pk).exists()

    def test_cannot_bulk_update(self, db):
        """Bulk update via queryset is blocked — closes the update() bypass."""
        AuditLogFactory.create_batch(2, action="original")
        with pytest.raises(ValueError, match="immutable"):
            AuditLog.objects.filter(action="original").update(action="tampered")
