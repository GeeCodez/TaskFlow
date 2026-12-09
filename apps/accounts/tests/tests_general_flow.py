from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()


class UserManagerTests(TestCase):
    def test_create_user_normalizes_and_hashes(self):
        user = User.objects.create_user(
            email="Ada@Example.COM", password="s3cret-pass!", username="ada"
        )
        self.assertEqual(user.email, "ada@example.com")
        self.assertNotEqual(user.password, "s3cret-pass!")
        self.assertTrue(user.check_password("s3cret-pass!"))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertIsNotNone(user.date_joined)

    def test_create_user_requires_email(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(email="", password="x", username="nobody")

    def test_create_superuser_sets_flags(self):
        admin = User.objects.create_superuser(
            email="root@example.com", password="s3cret-pass!", username="root"
        )
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

    def test_create_superuser_rejects_bad_flags(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="a@example.com", password="x", username="a", is_staff=False
            )
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="b@example.com", password="x", username="b", is_superuser=False
            )

    def test_str_is_email(self):
        user = User.objects.create_user(
            email="ada@example.com", password="x", username="ada"
        )
        self.assertEqual(str(user), "ada@example.com")


class EmailUniquenessTests(TestCase):
    def test_duplicate_email_rejected(self):
        User.objects.create_user(email="ada@example.com", password="x", username="a1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                email="ada@example.com", password="x", username="a2"
            )

    def test_case_insensitive_uniqueness_enforced_by_database(self):
        User.objects.create_user(email="ada@example.com", password="x", username="a1")
        # Bypass the manager (which lowercases) to prove the DB constraint holds.
        with self.assertRaises(IntegrityError), transaction.atomic():
            User(email="ADA@example.com", username="a2").save()


class AuthenticationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="ada@example.com", password="s3cret-pass!", username="ada"
        )

    def test_login_with_email(self):
        result = authenticate(username="ada@example.com", password="s3cret-pass!")
        self.assertEqual(result, self.user)

    def test_login_with_username_fails(self):
        self.assertIsNone(authenticate(username="ada", password="s3cret-pass!"))

    def test_wrong_password_fails(self):
        self.assertIsNone(authenticate(username="ada@example.com", password="nope"))

    def test_inactive_user_cannot_authenticate(self):
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(
            authenticate(username="ada@example.com", password="s3cret-pass!")
        )


class RegisterAPITests(TestCase):
    url = "/api/auth/register/"

    def setUp(self):
        self.client = APIClient()

    def payload(self, **overrides):
        data = {
            "username": "ada",
            "email": "Ada@Example.com",
            "password": "a-Strong-pass-9731",
        }
        data.update(overrides)
        return data

    def test_register_success(self):
        response = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["email"], "ada@example.com")
        self.assertNotIn("password", response.data)

        user = User.objects.get(email="ada@example.com")
        self.assertNotEqual(user.password, "a-Strong-pass-9731")
        self.assertTrue(user.check_password("a-Strong-pass-9731"))

    def test_duplicate_email_different_case_rejected(self):
        self.client.post(self.url, self.payload(), format="json")
        response = self.client.post(
            self.url,
            self.payload(username="ada2", email="ADA@example.com"),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.assertEqual(User.objects.count(), 1)

    def test_weak_password_rejected(self):
        response = self.client.post(
            self.url, self.payload(password="12345678"), format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)
        self.assertEqual(User.objects.count(), 0)

    def test_missing_fields_rejected(self):
        response = self.client.post(self.url, {"email": "x@example.com"}, format="json")
        self.assertEqual(response.status_code, 400)


class MeAPITests(TestCase):
    url = "/api/auth/me/"

    def test_requires_authentication(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_returns_current_user_without_password(self):
        user = User.objects.create_user(
            email="ada@example.com", password="x", username="ada"
        )
        client = APIClient()
        client.force_authenticate(user=user)
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], "ada@example.com")
        self.assertNotIn("password", response.data)
