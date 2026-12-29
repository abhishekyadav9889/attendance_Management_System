
from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Student(models.Model):
    name = models.CharField(max_length=100)
    roll_number = models.CharField(
        max_length=20,
        unique=True
    )
    class_name = models.CharField(max_length=50)

    def __str__(self):
        return self.name


class Attendance(models.Model):

    STATUS_CHOICES = [
        ('Present', 'Present'),
        ('Absent', 'Absent'),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE
    )

    date = models.DateField()

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'date'],
                name='unique_student_attendance_per_day'
            )
        ]

    def __str__(self):
        return f"{self.student.name} - {self.date}"


class Employee(models.Model):
    user = models.OneToOneField(
        get_user_model(),
        on_delete=models.CASCADE,
        related_name='employee_profile',
    )
    employee_id = models.CharField(max_length=30, unique=True)
    department = models.CharField(max_length=100)
    job_title = models.CharField(max_length=100)
    duties = models.TextField()
    shift_start = models.TimeField(default=time(9, 0))
    shift_end = models.TimeField(default=time(18, 0))
    is_approved = models.BooleanField(default=False)

    class Meta:
        ordering = ['employee_id']
        constraints = [
            models.CheckConstraint(
                condition=Q(shift_end__gt=F('shift_start')),
                name='employee_shift_end_after_start',
            ),
        ]

    def clean(self):
        if self.shift_start and self.shift_end and self.shift_end <= self.shift_start:
            raise ValidationError({
                'shift_end': 'Shift end must be later than shift start.'
            })

    def __str__(self):
        return f"{self.employee_id} - {self.user.get_full_name() or self.user.username}"


class EmployeeAttendance(models.Model):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='attendance_records',
    )
    work_date = models.DateField()
    check_in = models.DateTimeField()
    check_out = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-work_date', '-check_in']
        constraints = [
            models.UniqueConstraint(
                fields=['employee', 'work_date'],
                name='unique_employee_attendance_per_day',
            ),
            models.CheckConstraint(
                condition=Q(check_out__isnull=True) | Q(check_out__gte=F('check_in')),
                name='employee_checkout_after_checkin',
            ),
        ]

    @property
    def hours_worked(self):
        end_time = self.check_out or timezone.now()
        elapsed = max(end_time - self.check_in, timedelta())
        total_minutes = int(elapsed.total_seconds() // 60)
        hours, minutes = divmod(total_minutes, 60)
        return f'{hours:02d}h {minutes:02d}m'

    def __str__(self):
        return f'{self.employee} - {self.work_date}'
