from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()

REGISTER = "/api/auth/register/"
LOGIN = "/api/auth/login/"
REFRESH = "/api/auth/refresh/"
LOGOUT = "/api/auth/logout/"
ME = "/api/auth/me/"
PASSWORD_CHANGE = "/api/auth/password/change/"
PASSWORD = "A-Strong-pass-9731"


class AuthFlowTests(TestCase):
    def setUp(self):
        cache.clear()  # throttle counters live in the cache
        self.client = APIClient()

    def register(self, email="ada@example.com", username="ada"):
        return self.client.post(
            REGISTER,
            {"username": username, "email": email, "password": PASSWORD},
            format="json",
        )

    def login(self, email="ada@example.com", password=PASSWORD):
        return self.client.post(
            LOGIN, {"email": email, "password": password}, format="json"
        )

    def test_register_login_and_access_me(self):
        self.assertEqual(self.register().status_code, 201)
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me = self.client.get(ME)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["email"], "ada@example.com")

    def test_login_updates_last_login(self):
        self.register()
        self.assertIsNone(User.objects.get(email="ada@example.com").last_login)
        self.login()
        self.assertIsNotNone(User.objects.get(email="ada@example.com").last_login)

    def test_login_email_is_case_insensitive(self):
        self.register()
        self.assertEqual(self.login(email="ADA@Example.COM").status_code, 200)

    def test_login_requires_email_not_username(self):
        self.register()
        response = self.client.post(
            LOGIN, {"username": "ada", "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_wrong_password_and_unknown_email_look_identical(self):
        self.register()
        wrong_password = self.login(password="not-the-password")
        unknown_email = self.login(email="nobody@example.com")
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_email.status_code, 401)
        self.assertEqual(wrong_password.data, unknown_email.data)

    def test_inactive_user_cannot_login(self):
        self.register()
        User.objects.filter(email="ada@example.com").update(is_active=False)
        self.assertEqual(self.login().status_code, 401)

    def test_me_requires_a_valid_token(self):
        self.assertEqual(self.client.get(ME).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer garbage")
        self.assertEqual(self.client.get(ME).status_code, 401)

    def test_refresh_rotates_and_revokes_old_refresh_token(self):
        self.register()
        old_refresh = self.login().data["refresh"]

        rotated = self.client.post(REFRESH, {"refresh": old_refresh}, format="json")
        self.assertEqual(rotated.status_code, 200)
        self.assertIn("access", rotated.data)
        self.assertNotEqual(rotated.data["refresh"], old_refresh)

        reuse = self.client.post(REFRESH, {"refresh": old_refresh}, format="json")
        self.assertEqual(reuse.status_code, 401)

    def test_logout_revokes_refresh_token(self):
        self.register()
        refresh = self.login().data["refresh"]

        out = self.client.post(LOGOUT, {"refresh": refresh}, format="json")
        self.assertEqual(out.status_code, 200)

        after = self.client.post(REFRESH, {"refresh": refresh}, format="json")
        self.assertEqual(after.status_code, 401)

    def test_login_is_throttled(self):
        self.register()
        codes = [self.login(password="wrong").status_code for _ in range(11)]
        self.assertEqual(codes[:10], [401] * 10)
        self.assertEqual(codes[10], 429)