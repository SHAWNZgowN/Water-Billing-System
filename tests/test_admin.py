

class TestAdminAccess:
    def test_staff_can_access_admin(self, client, staff_user):
        client.force_login(staff_user)
        response = client.get('/admin/')
        assert response.status_code == 200

    def test_inactive_staff_denied_admin(self, client, inactive_user):
        """Inactive staff cannot log in to admin."""
        logged_in = client.login(username='inactive', password='testpass123')
        assert not logged_in
        response = client.get('/admin/', follow=True)
        # Should redirect to login page, not get 200
        assert '/admin/login/' in response.request['PATH_INFO'] or response.status_code == 302

    def test_non_staff_denied_admin(self, client, regular_user):
        client.force_login(regular_user)
        response = client.get('/admin/')
        # Non-staff get redirected to login
        assert response.status_code == 302


class TestAuditLogAdminPermissions:
    def test_audit_log_visible_in_admin(self, client, admin_user):
        client.force_login(admin_user)
        response = client.get('/admin/billing/auditlog/')
        assert response.status_code == 200

    def test_cannot_add_audit_log_via_admin(self, client, admin_user):
        client.force_login(admin_user)
        response = client.get('/admin/billing/auditlog/add/')
        assert response.status_code == 403

    def test_cannot_delete_audit_log_via_admin(self, client, admin_user, db):
        from tests.factories import AuditLogFactory
        log = AuditLogFactory()
        client.force_login(admin_user)
        response = client.post(f'/admin/billing/auditlog/{log.pk}/delete/', {'post': 'yes'})
        assert response.status_code == 403
