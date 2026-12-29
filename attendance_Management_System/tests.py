from datetime import date, datetime, time, timedelta

from django.test import TestCase
from datetime import datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .admin import EmployeeAdmin
from .models import Attendance, Employee, EmployeeAttendance, Student


class AttendanceViewsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='teacher',
            password='test-password',
            is_staff=True,
        )
        self.student = Student.objects.create(
            name='Test Student',
            roll_number='T-001',
            class_name='10A'
        )
        self.client.force_login(self.user)

    def test_attendance_pages_render(self):
        for view_name in (
            'dashboard',
            'students',
            'add_student',
            'mark_attendance',
            'report',
        ):
            with self.subTest(view=view_name):
                response = self.client.get(reverse(view_name))
                self.assertEqual(response.status_code, 200)

    def test_login_page_and_success_redirect(self):
        self.client.logout()

        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse('login'),
            {'username': 'teacher', 'password': 'test-password'}
        )
        self.assertRedirects(response, reverse('dashboard'))

    def test_mark_attendance_saves_status(self):
        response = self.client.post(
            reverse('mark_attendance'),
            {
                'date': timezone.localdate().isoformat(),
                f'status_{self.student.id}': 'Present',
            }
        )

        self.assertRedirects(response, reverse('mark_attendance'))
        self.assertTrue(
            Attendance.objects.filter(
                student=self.student,
                date=timezone.localdate(),
                status='Present',
            ).exists()
        )

    def test_future_attendance_is_not_saved(self):
        future_date = timezone.localdate() + timedelta(days=1)

        response = self.client.post(
            reverse('mark_attendance'),
            {
                'date': future_date.isoformat(),
                f'status_{self.student.id}': 'Present',
            }
        )

        self.assertRedirects(response, reverse('mark_attendance'))
        self.assertFalse(
            Attendance.objects.filter(
                student=self.student,
                date=future_date,
            ).exists()
        )


class EmployeeAttendanceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='employee',
            password='test-password'
        )
        self.employee = Employee.objects.create(
            user=self.user,
            employee_id='EMP-001',
            department='Operations',
            job_title='Coordinator',
            duties='Coordinate daily operations.',
            is_approved=True,
        )
        self.client.force_login(self.user)

    def camera_image(self):
        return SimpleUploadedFile(
            'camera-check.jpg',
            b'camera frame',
            content_type='image/jpeg',
        )

    def test_employee_pages_render(self):
        response = self.client.get(reverse('employee_attendance'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Coordinate daily operations.')
        self.assertEqual(self.client.get(reverse('students')).status_code, 403)

    def test_dashboard_counts_completed_workdays(self):
        work_date = timezone.localdate()
        EmployeeAttendance.objects.create(
            employee=self.employee,
            work_date=work_date,
            check_in=timezone.make_aware(datetime.combine(work_date, time(9))),
            check_out=timezone.make_aware(datetime.combine(work_date, time(17))),
        )

        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.context['worked_days'], 1)
        self.assertEqual(response.context['worked_days_this_month'], 1)

    def test_hours_worked_uses_check_in_and_check_out(self):
        work_date = timezone.localdate()
        check_in = timezone.make_aware(datetime.combine(work_date, time(9)))
        check_out = timezone.make_aware(
            datetime.combine(work_date, time(12, 12))
        )
        record = EmployeeAttendance.objects.create(
            employee=self.employee,
            work_date=work_date,
            check_in=check_in,
            check_out=check_out,
        )

        self.assertEqual(record.hours_worked, '03h 12m')

    @patch('attendance_Management_System.views._face_is_present', return_value=True)
    def test_employee_can_check_in_once_and_check_out_once(self, face_check):
        check_in = self.client.post(
            reverse('employee_attendance'),
            {'action': 'check_in', 'face_snapshot': self.camera_image()},
        )
        self.assertRedirects(check_in, reverse('employee_attendance'))

        duplicate_check_in = self.client.post(
            reverse('employee_attendance'),
            {'action': 'check_in', 'face_snapshot': self.camera_image()},
        )
        self.assertRedirects(duplicate_check_in, reverse('employee_attendance'))
        self.assertEqual(EmployeeAttendance.objects.count(), 1)

        check_out = self.client.post(
            reverse('employee_attendance'),
            {'action': 'check_out', 'face_snapshot': self.camera_image()},
        )
        self.assertRedirects(check_out, reverse('employee_attendance'))

        record = EmployeeAttendance.objects.get(employee=self.employee)
        self.assertIsNotNone(record.check_out)
        self.assertGreaterEqual(record.check_out, record.check_in)
        self.assertEqual(face_check.call_count, 3)

    def test_attendance_requires_a_camera_snapshot(self):
        response = self.client.post(
            reverse('employee_attendance'),
            {'action': 'check_in'},
        )

        self.assertRedirects(response, reverse('employee_attendance'))
        self.assertFalse(
            EmployeeAttendance.objects.filter(employee=self.employee).exists()
        )

    def test_attendance_rejects_an_image_without_a_face(self):
        response = self.client.post(
            reverse('employee_attendance'),
            {
                'action': 'check_in',
                'face_snapshot': self.camera_image(),
            },
        )

        self.assertRedirects(response, reverse('employee_attendance'))
        self.assertFalse(
            EmployeeAttendance.objects.filter(employee=self.employee).exists()
        )

    @patch('attendance_Management_System.views.timezone.localtime')
    def test_check_in_after_shift_end_is_rejected(self, localtime):
        after_shift = timezone.make_aware(
            datetime.combine(date(2026, 1, 1), time(18, 1))
        )
        localtime.return_value = after_shift

        response = self.client.post(
            reverse('employee_attendance'),
            {'action': 'check_in', 'face_snapshot': self.camera_image()},
        )

        self.assertRedirects(response, reverse('employee_attendance'))
        self.assertFalse(
            EmployeeAttendance.objects.filter(employee=self.employee).exists()
        )

    def test_team_directory_is_staff_only(self):
        response = self.client.get(reverse('employee_directory'))
        self.assertEqual(response.status_code, 403)

        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        response = self.client.get(reverse('employee_directory'))
        self.assertEqual(response.status_code, 200)


class EmployeeAccountTests(TestCase):
    def test_signup_creates_an_inactive_profile_until_admin_approval(self):
        response = self.client.get(reverse('signup'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'signup.html')

        response = self.client.post(reverse('signup'), {
            'username': 'new-employee',
            'email': 'new-employee@example.com',
            'first_name': 'New',
            'last_name': 'Employee',
            'employee_id': 'IT-100',
            'department': 'IT Operations',
            'job_title': 'Support Engineer',
            'duties': 'Support the internal IT team.',
            'shift_start': '09:00',
            'shift_end': '18:00',
            'password1': 'Safe-Password-928!',
            'password2': 'Safe-Password-928!',
        })

        self.assertRedirects(response, reverse('login'))
        user = get_user_model().objects.get(username='new-employee')
        employee = Employee.objects.get(user=user)
        self.assertFalse(user.is_active)
        self.assertFalse(employee.is_approved)
        self.assertFalse(
            self.client.login(username='new-employee', password='Safe-Password-928!')
        )

        employee.is_approved = True
        employee_admin = EmployeeAdmin(Employee, admin.site)
        employee_admin.save_model(
            RequestFactory().post('/admin/'),
            employee,
            form=None,
            change=True,
        )
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(
            self.client.login(username='new-employee', password='Safe-Password-928!')
        )

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'
    )
    def test_password_reset_email_link_changes_password(self):
        user = get_user_model().objects.create_user(
            username='reset-user',
            email='reset-user@example.com',
            password='Old-Password-382!',
        )

        response = self.client.get(reverse('password_reset'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            'employee_auth/password_reset_form.html',
        )

        response = self.client.post(
            reverse('password_reset'),
            {'email': user.email},
        )

        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        reset_url = next(
            line for line in mail.outbox[0].body.splitlines()
            if '/accounts/reset/' in line
        )
        reset_path = urlsplit(reset_url).path
        response = self.client.get(reset_path, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            'employee_auth/password_reset_confirm.html',
        )
        self.assertTrue(response.context['validlink'])
        confirm_path = response.request['PATH_INFO']

        response = self.client.post(confirm_path, {
            'new_password1': 'New-Safe-Password-482!',
            'new_password2': 'New-Safe-Password-482!',
        })

        self.assertRedirects(response, reverse('password_reset_complete'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('New-Safe-Password-482!'))
