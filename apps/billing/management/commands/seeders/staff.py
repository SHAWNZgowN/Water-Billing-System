from django.contrib.auth.models import Group, User


def provision_staff_users(stdout=None) -> dict[str, User]:
    """Create deterministic demo staff users for all 4 roles."""
    user_specs = [
        ("admin", "Administrator", True, True),
        ("supervisor", "Supervisor", True, False),
        ("billing_clerk", "Billing Clerk", True, False),
        ("cashier", "Cashier", True, False),
    ]
    users = {}
    for username, group_name, is_staff, is_superuser in user_specs:
        user = User.objects.filter(username=username).first()
        if not user:
            user = User(
                username=username,
                is_staff=is_staff,
                is_superuser=is_superuser,
                is_active=True,
                email=f"{username}@cortes.gov.ph",
            )
            user.set_password("cortes2026demo!")
            user.save()
        else:
            user.is_staff = is_staff
            user.is_superuser = is_superuser
            user.is_active = True
            user.save(update_fields=["is_staff", "is_superuser", "is_active"])

        group, _ = Group.objects.get_or_create(name=group_name)
        user.groups.add(group)
        users[username] = user
    return users
