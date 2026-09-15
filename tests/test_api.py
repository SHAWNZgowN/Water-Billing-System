

class TestSmokeEndpoint:
    def test_anonymous_denied(self, api_client):
        response = api_client.get('/api/v1/')
        assert response.status_code == 403

    def test_authenticated_gets_ok(self, authenticated_api_client):
        response = authenticated_api_client.get('/api/v1/')
        assert response.status_code == 200
        assert response.json() == {'status': 'ok'}

    def test_unauthenticated_session_denied(self, client):
        """Regular Django client without login is denied."""
        response = client.get('/api/v1/')
        assert response.status_code == 403

    def test_authenticated_via_session(self, client, staff_user):
        """Session-authenticated user can access the endpoint."""
        client.force_login(staff_user)
        response = client.get('/api/v1/')
        assert response.status_code == 200
