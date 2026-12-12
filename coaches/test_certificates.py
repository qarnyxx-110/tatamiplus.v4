from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .certificates import CoachCertificate
from .models import CoachPortfolio


class CoachCertificateFlowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.coach_user = User.objects.create_user(
            phone="09120000141",
            role=User.Role.COACH,
            is_profile_complete=True,
        )
        self.profile = CoachPortfolio.objects.create(
            user=self.coach_user,
            display_name="مربی آزمایشی",
            status=CoachPortfolio.Status.APPROVED,
            is_published=False,
        )

    def tearDown(self):
        # TestCase rolls back the database after tearDown; remove stored files
        # explicitly while the test rows are still visible.
        for certificate in self.profile.certificates.all():
            if certificate.document and certificate.document.name:
                certificate.document.delete(save=False)
        super().tearDown()

    @staticmethod
    def pdf(name="certificate.pdf", body=b"%PDF-1.7\nValid test PDF"):
        return SimpleUploadedFile(name, body, content_type="application/pdf")

    def test_owner_can_open_manager_before_publication(self):
        self.client.force_login(self.coach_user)
        response = self.client.get(reverse("coaches:certificate_manager"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "مدارک تا زمان تأیید و انتشار")

    def test_coach_can_upload_multiple_certificates_in_one_request(self):
        self.client.force_login(self.coach_user)
        response = self.client.post(
            reverse("coaches:certificate_manager"),
            {
                "documents": [
                    self.pdf("coaching-level-1.pdf"),
                    self.pdf("coaching-level-2.pdf"),
                ]
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.profile.certificates.count(), 2)
        self.assertEqual(
            set(self.profile.certificates.values_list("title", flat=True)),
            {"coaching-level-1", "coaching-level-2"},
        )

    def test_published_profile_renders_all_certificate_cards(self):
        self.profile.status = CoachPortfolio.Status.APPROVED
        self.profile.is_published = True
        self.profile.save(update_fields=["status", "is_published"])
        CoachCertificate.objects.create(
            coach=self.profile,
            title="مدرک درجه یک",
            document=self.pdf("grade-one.pdf"),
        )
        CoachCertificate.objects.create(
            coach=self.profile,
            title="مدرک درجه دو",
            document=self.pdf("grade-two.pdf"),
            sort_order=1,
        )

        response = self.client.get(
            reverse("coaches:profile_detail", args=[self.profile.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "مدرک درجه یک")
        self.assertContains(response, "مدرک درجه دو")
        for certificate in self.profile.certificates.all():
            self.assertContains(
                response,
                reverse("coaches:certificate_public", args=[certificate.pk]),
                html=False,
            )

    def test_public_document_is_hidden_until_profile_is_published(self):
        certificate = CoachCertificate.objects.create(
            coach=self.profile,
            title="مدرک آزمایشی",
            document=self.pdf(),
        )
        url = reverse("coaches:certificate_public", args=[certificate.pk])

        self.assertEqual(self.client.get(url).status_code, 404)

        self.profile.status = CoachPortfolio.Status.PUBLISHED
        self.profile.is_published = True
        self.profile.save(update_fields=["status", "is_published"])

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.assertIn("inline", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.7\nValid test PDF")

        self.profile.is_published = False
        self.profile.save(update_fields=["is_published"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_unpublished_profile_stays_private_even_for_known_certificate_id(self):
        certificate = CoachCertificate.objects.create(
            coach=self.profile,
            title="مدرک خصوصی",
            document=self.pdf(),
        )
        response = self.client.get(
            reverse("coaches:certificate_public", args=[certificate.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_only_owning_coach_can_open_manager(self):
        User = get_user_model()
        another_coach = User.objects.create_user(
            phone="09120000142",
            role=User.Role.COACH,
            is_profile_complete=True,
        )
        self.client.force_login(another_coach)
        response = self.client.get(reverse("coaches:certificate_manager"))
        self.assertIn(response.status_code, (302, 403))

    def test_owner_can_delete_added_certificate_and_file_is_removed(self):
        certificate = CoachCertificate.objects.create(
            coach=self.profile,
            title="مدرک تازه",
            document=self.pdf("new-certificate.pdf"),
        )
        stored_name = certificate.document.name
        storage = certificate.document.storage
        self.client.force_login(self.coach_user)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("coaches:certificate_delete", args=[certificate.pk])
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CoachCertificate.objects.filter(pk=certificate.pk).exists())
        self.assertFalse(storage.exists(stored_name))

    def test_another_coach_cannot_delete_a_certificate(self):
        certificate = CoachCertificate.objects.create(
            coach=self.profile,
            title="مدرک متعلق به مربی اول",
            document=self.pdf(),
        )
        User = get_user_model()
        another_coach = User.objects.create_user(
            phone="09120000143",
            role=User.Role.COACH,
            is_profile_complete=True,
        )
        other_profile = CoachPortfolio.objects.create(
            user=another_coach,
            display_name="مربی دوم",
            status=CoachPortfolio.Status.APPROVED,
            is_published=False,
        )
        self.client.force_login(another_coach)
        response = self.client.post(
            reverse("coaches:certificate_delete", args=[certificate.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(CoachCertificate.objects.filter(pk=certificate.pk, coach=self.profile).exists())

    def test_legacy_single_file_is_mirrored_and_removed_when_cleared(self):
        self.profile.certificate_document = self.pdf("legacy-coach-certificate.pdf")
        self.profile.save(update_fields=["certificate_document"])

        mirrored = self.profile.certificates.get()
        stored_name = mirrored.document.name
        self.assertEqual(stored_name, self.profile.certificate_document.name)
        self.assertTrue(mirrored.document.storage.exists(stored_name))

        with self.captureOnCommitCallbacks(execute=True):
            self.profile.certificate_document = ""
            self.profile.save(update_fields=["certificate_document"])
        self.assertFalse(self.profile.certificates.filter(document=stored_name).exists())
        self.assertFalse(mirrored.document.storage.exists(stored_name))

    def test_deleting_migrated_legacy_certificate_clears_legacy_slot(self):
        self.profile.certificate_document = self.pdf("legacy-delete.pdf")
        self.profile.save(update_fields=["certificate_document"])
        certificate = self.profile.certificates.get()
        stored_name = certificate.document.name

        self.client.force_login(self.coach_user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("coaches:certificate_delete", args=[certificate.pk])
            )

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.certificate_document)
        self.assertFalse(self.profile.certificates.filter(document=stored_name).exists())
        self.assertFalse(certificate.document.storage.exists(stored_name))

    def test_invalid_file_signature_is_rejected(self):
        self.client.force_login(self.coach_user)
        fake_pdf = SimpleUploadedFile(
            "not-a-real-pdf.pdf",
            b"<html>not a PDF</html>",
            content_type="application/pdf",
        )
        response = self.client.post(
            reverse("coaches:certificate_manager"),
            {"documents": [fake_pdf]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.profile.certificates.count(), 0)
        self.assertContains(response, "محتوای فایل با پسوند آن مطابقت ندارد")
