class TestAdminAccess:
    def test_staff_can_access_admin(self, client, staff_user):
        client.force_login(staff_user)
        response = client.get("/admin/")
        assert response.status_code == 200

    def test_inactive_staff_denied_admin(self, client, inactive_user):
        """Inactive staff cannot log in to admin via credentials."""
        logged_in = client.login(username="inactive", password="testpass123")
        assert not logged_in

    def test_inactive_staff_redirected_by_http_layer(self, client, inactive_user):
        """Even if an inactive user holds a session, admin redirects them to login."""
        client.force_login(inactive_user)
        response = client.get("/admin/")
        assert response.status_code == 302
        assert "/admin/login/" in response["Location"]

    def test_non_staff_denied_admin(self, client, regular_user):
        client.force_login(regular_user)
        response = client.get("/admin/")
        # Non-staff get redirected to login
        assert response.status_code == 302


class TestAuditLogAdminPermissions:
    def test_audit_log_visible_in_admin(self, client, admin_user):
        client.force_login(admin_user)
        response = client.get("/admin/billing/auditlog/")
        assert response.status_code == 200

    def test_cannot_add_audit_log_via_admin(self, client, admin_user):
        client.force_login(admin_user)
        response = client.get("/admin/billing/auditlog/add/")
        assert response.status_code == 403

    def test_cannot_delete_audit_log_via_admin(self, client, admin_user, db):
        from apps.billing.tests.factories import AuditLogFactory

        log = AuditLogFactory()
        client.force_login(admin_user)
        response = client.post(f"/admin/billing/auditlog/{log.pk}/delete/", {"post": "yes"})
        assert response.status_code == 403

    def test_cannot_change_audit_log_via_admin(self, client, admin_user, db):
        """Change URL renders read-only (200) — all fields are readonly, no save button.

        Django's has_change_permission=False still renders the change view as a
        read-only detail page rather than returning 403. Posting changes is blocked.
        """
        from apps.billing.tests.factories import AuditLogFactory

        log = AuditLogFactory()
        client.force_login(admin_user)
        # GET shows the record (read-only view)
        response = client.get(f"/admin/billing/auditlog/{log.pk}/change/")
        assert response.status_code == 200
        # POST to save is blocked
        change_url = f"/admin/billing/auditlog/{log.pk}/change/"
        post_response = client.post(change_url, {"action": "tampered"})
        assert post_response.status_code == 403
