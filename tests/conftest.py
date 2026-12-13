import pytest
from django.contrib.auth.models import User


@pytest.fixture
def staff_user(db):
    """Active staff user."""
    user = User.objects.create_user(
        username="staffuser",
        password="testpass123",
        is_staff=True,
        is_active=True,
    )
    return user


@pytest.fixture
def admin_user(db):
    """Superuser for admin tests."""
    return User.objects.create_superuser(
        username="admin",
        password="adminpass123",
    )


@pytest.fixture
def inactive_user(db):
    """Inactive staff user."""
    return User.objects.create_user(
        username="inactive",
        password="testpass123",
        is_staff=True,
        is_active=False,
    )


@pytest.fixture
def regular_user(db):
    """Non-staff user."""
    return User.objects.create_user(
        username="regular",
        password="testpass123",
        is_staff=False,
        is_active=True,
    )


@pytest.fixture
def api_client():
    from rest_framework.test import APIClient

    return APIClient()


@pytest.fixture
def authenticated_api_client(api_client, staff_user):
    api_client.force_authenticate(user=staff_user)
    return api_client


@pytest.fixture(autouse=True)
def clear_cache_between_tests():
    """Ensure in-memory cache and throttle state is reset before and after every test."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def isolate_media_root(settings, tmp_path):
    """Isolate MEDIA_ROOT per test so CSV/image uploads never leak into media/."""
    settings.MEDIA_ROOT = tmp_path / "media"
