from django.core.cache import cache
from django.contrib.auth import authenticate, get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()


class BaseAPITest(TestCase):
    def setUp(self):
        cache.clear()  # throttle counters live in the cache
        self.user = User.objects.create_user(
            email="ada@example.com", password="Old-pass-48213!", username="ada"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)


class ProfileUpdateTests(BaseAPITest):
    url = "/api/auth/me/"

    def test_patch_updates_profile_and_returns_full_user(self):
        response = self.client.patch(
            self.url, {"first_name": "Ada", "username": "ada_l"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "ada_l")
        self.assertEqual(response.data["email"], "ada@example.com")
        self.assertIn("date_joined", response.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Ada")

    def test_email_and_privileged_fields_are_ignored(self):
        response = self.client.patch(
            self.url,
            {"email": "new@example.com", "is_staff": True, "is_superuser": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "ada@example.com")
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)

    def test_put_not_allowed(self):
        self.assertEqual(self.client.put(self.url, {}, format="json").status_code, 405)

    def test_duplicate_username_rejected_but_own_username_allowed(self):
        User.objects.create_user(email="b@example.com", password="x", username="bob")
        taken = self.client.patch(self.url, {"username": "bob"}, format="json")
        self.assertEqual(taken.status_code, 400)
        own = self.client.patch(self.url, {"username": "ada"}, format="json")
        self.assertEqual(own.status_code, 200)

    def test_requires_authentication(self):
        response = APIClient().patch(self.url, {"first_name": "X"}, format="json")
        self.assertIn(response.status_code, (401, 403))


class PasswordChangeTests(BaseAPITest):
    url = "/api/auth/password/change/"

    def test_success(self):
        response = self.client.post(
            self.url,
            {"old_password": "Old-pass-48213!", "new_password": "New-pass-90817?"},
            format="json",
        )
        self.assertEqual(response.status_code, 204)
        self.assertIsNone(
            authenticate(username="ada@example.com", password="Old-pass-48213!")
        )
        self.assertIsNotNone(
            authenticate(username="ada@example.com", password="New-pass-90817?")
        )

    def test_wrong_old_password(self):
        response = self.client.post(
            self.url,
            {"old_password": "wrong", "new_password": "New-pass-90817?"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("old_password", response.data)

    def test_weak_new_password(self):
        response = self.client.post(
            self.url,
            {"old_password": "Old-pass-48213!", "new_password": "12345678"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)

    def test_new_password_similar_to_email_rejected(self):
        response = self.client.post(
            self.url,
            {"old_password": "Old-pass-48213!", "new_password": "ada@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)

    def test_same_password_rejected(self):
        response = self.client.post(
            self.url,
            {"old_password": "Old-pass-48213!", "new_password": "Old-pass-48213!"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)

    def test_requires_authentication(self):
        response = APIClient().post(
            self.url, {"old_password": "a", "new_password": "b"}, format="json"
        )
        self.assertIn(response.status_code, (401, 403))

    def test_throttled_after_repeated_attempts(self):
        payload = {"old_password": "wrong", "new_password": "New-pass-90817?"}
        codes = [
            self.client.post(self.url, payload, format="json").status_code
            for _ in range(6)
        ]
        self.assertEqual(codes[:5], [400] * 5)
        self.assertEqual(codes[5], 429)