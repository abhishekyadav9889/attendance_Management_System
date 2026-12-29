from datetime import date, time
from functools import wraps

import cv2
import numpy as np
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import (
    Attendance,
    Employee,
    EmployeeAttendance,
    Student,
)

MAX_FACE_IMAGE_SIZE = 2 * 1024 * 1024
FACE_CASCADE = cv2.CascadeClassifier(
    cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
)

if FACE_CASCADE.empty():
    raise RuntimeError('OpenCV face detection model could not be loaded.')


class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ['name', 'roll_number', 'class_name']


class EmployeeSignupForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    employee_id = forms.CharField(max_length=30)
    department = forms.CharField(max_length=100)
    job_title = forms.CharField(max_length=100)
    duties = forms.CharField(widget=forms.Textarea)
    shift_start = forms.TimeField(
        initial=time(9),
        widget=forms.TimeInput(attrs={'type': 'time'}),
    )
    shift_end = forms.TimeField(
        initial=time(18),
        widget=forms.TimeInput(attrs={'type': 'time'}),
    )
    password1 = forms.CharField(widget=forms.PasswordInput)
    password2 = forms.CharField(widget=forms.PasswordInput, label='Confirm password')

    def clean_username(self):
        username = self.cleaned_data['username']
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise ValidationError('This username is already in use.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email']
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise ValidationError('This email address is already in use.')
        return email

    def clean_employee_id(self):
        employee_id = self.cleaned_data['employee_id']
        if Employee.objects.filter(employee_id__iexact=employee_id).exists():
            raise ValidationError('This employee ID is already in use.')
        return employee_id

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password1')
        confirmation = cleaned_data.get('password2')

        if password and confirmation and password != confirmation:
            self.add_error('password2', 'The passwords do not match.')

        if password:
            user = get_user_model()(
                username=cleaned_data.get('username', ''),
                email=cleaned_data.get('email', ''),
                first_name=cleaned_data.get('first_name', ''),
                last_name=cleaned_data.get('last_name', ''),
            )
            try:
                validate_password(password, user=user)
            except ValidationError as error:
                self.add_error('password1', error)

        shift_start = cleaned_data.get('shift_start')
        shift_end = cleaned_data.get('shift_end')
        if shift_start and shift_end and shift_end <= shift_start:
            self.add_error('shift_end', 'Shift end must be later than shift start.')

        return cleaned_data


def staff_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapped_view(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapped_view


def _face_is_present(uploaded_image):
    if uploaded_image.size > MAX_FACE_IMAGE_SIZE:
        raise ValueError('Camera image is too large. Please try again.')

    image = cv2.imdecode(
        np.frombuffer(uploaded_image.read(), dtype=np.uint8),
        cv2.IMREAD_COLOR,
    )
    if image is None:
        return False

    height, width = image.shape[:2]
    if max(height, width) > 1280:
        scale = 1280 / max(height, width)
        image = cv2.resize(
            image,
            (int(width * scale), int(height * scale)),
            interpolation=cv2.INTER_AREA,
        )

    gray_image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    faces = FACE_CASCADE.detectMultiScale(
        gray_image,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(48, 48),
    )
    return len(faces) > 0


def signup(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = EmployeeSignupForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            with transaction.atomic():
                user = get_user_model().objects.create_user(
                    username=data['username'],
                    email=data['email'],
                    first_name=data['first_name'],
                    last_name=data['last_name'],
                    password=data['password1'],
                    is_active=False,
                )
                Employee.objects.create(
                    user=user,
                    employee_id=data['employee_id'],
                    department=data['department'],
                    job_title=data['job_title'],
                    duties=data['duties'],
                    shift_start=data['shift_start'],
                    shift_end=data['shift_end'],
                )

            messages.success(
                request,
                'Signup request received. An administrator must approve your employee profile before you can sign in.',
            )
            return redirect('login')
    else:
        form = EmployeeSignupForm()

    return render(request, 'signup.html', {'form': form})


@login_required
def dashboard(request):
    today = timezone.localdate()
    month_start = today.replace(day=1)
    employee = Employee.objects.filter(user=request.user).first()
    employee_record = None
    if employee:
        employee_record = EmployeeAttendance.objects.filter(
            employee=employee,
            work_date=today,
        ).first()

    context = {
        'employee': employee,
        'employee_record': employee_record,
        'today': today,
        'check_in_closed': (
            bool(employee)
            and timezone.localtime().time() > employee.shift_end
        ),
        'worked_days': EmployeeAttendance.objects.filter(
            employee=employee,
            check_out__isnull=False,
        ).count() if employee else 0,
        'worked_days_this_month': EmployeeAttendance.objects.filter(
            employee=employee,
            work_date__gte=month_start,
            check_out__isnull=False,
        ).count() if employee else 0,
    }
    if request.user.is_staff:
        employees = list(
            Employee.objects.filter(
                is_approved=True,
                user__is_active=True,
            ).select_related('user')
        )
        today_records = EmployeeAttendance.objects.filter(
            work_date=today,
            employee__is_approved=True,
            employee__user__is_active=True,
        ).select_related('employee', 'employee__user')
        records_by_employee = {
            record.employee_id: record
            for record in today_records
        }
        current_time = timezone.localtime().time()
        for team_member in employees:
            team_member.today_record = records_by_employee.get(team_member.id)
            team_member.shift_ended = current_time > team_member.shift_end

        context.update({
            'employee_count': len(employees),
            'today_employees': employees,
            'checked_in_today': len(records_by_employee),
            'absent_today': sum(
                team_member.today_record is None and team_member.shift_ended
                for team_member in employees
            ),
            'completed_days_this_month': EmployeeAttendance.objects.filter(
                work_date__gte=month_start,
                work_date__lte=today,
                check_out__isnull=False,
                employee__is_approved=True,
            ).count(),
            'pending_approvals': Employee.objects.filter(
                is_approved=False
            ).count(),
            'total_students': Student.objects.count(),
            'present_students': Attendance.objects.filter(
                date=today,
                status='Present',
            ).count(),
            'absent_students': Attendance.objects.filter(
                date=today,
                status='Absent',
            ).count(),
        })
    return render(request, 'dashboard.html', context)


@login_required
def employee_attendance(request):
    employee = Employee.objects.filter(user=request.user).first()
    if employee is None:
        messages.error(
            request,
            'Your account does not have an employee profile yet. Ask an administrator to set it up.',
        )
        return redirect('dashboard')

    if not employee.is_approved:
        messages.info(request, 'Your employee profile is waiting for administrator approval.')
        return redirect('dashboard')

    today = timezone.localdate()
    record = EmployeeAttendance.objects.filter(
        employee=employee,
        work_date=today,
    ).first()

    if request.method == 'POST':
        action = request.POST.get('action')
        image = request.FILES.get('face_snapshot')

        if action not in ('check_in', 'check_out'):
            messages.error(request, 'Choose check-in or check-out.')
        elif (
            action == 'check_in'
            and timezone.localtime().time() > employee.shift_end
        ):
            messages.error(
                request,
                f'Check-in closed at {employee.shift_end:%H:%M}. No attendance is recorded after shift end.',
            )
        elif image is None:
            messages.error(request, 'Allow camera access and capture a face image first.')
        else:
            try:
                face_present = _face_is_present(image)
            except ValueError as error:
                messages.error(request, str(error))
            else:
                if not face_present:
                    messages.error(
                        request,
                        'No face was detected. Center your face in the camera and try again.',
                    )
                else:
                    now = timezone.now()
                    with transaction.atomic():
                        if action == 'check_in':
                            _, created = EmployeeAttendance.objects.get_or_create(
                                employee=employee,
                                work_date=today,
                                defaults={'check_in': now},
                            )
                            if created:
                                messages.success(request, 'Check-in recorded.')
                            else:
                                messages.error(
                                    request,
                                    'You have already checked in today.',
                                )
                        else:
                            record = EmployeeAttendance.objects.select_for_update().filter(
                                employee=employee,
                                work_date=today,
                            ).first()
                            if record is None:
                                messages.error(
                                    request,
                                    'Check in before you check out.',
                                )
                            elif record.check_out is not None:
                                messages.error(
                                    request,
                                    'You have already checked out today.',
                                )
                            else:
                                updated = EmployeeAttendance.objects.filter(
                                    pk=record.pk,
                                    check_out__isnull=True,
                                ).update(check_out=now)
                                if updated:
                                    messages.success(request, 'Check-out recorded.')
                                else:
                                    messages.error(
                                        request,
                                        'You have already checked out today.',
                                    )

        return redirect('employee_attendance')

    return render(request, 'employee_attendance.html', {
        'employee': employee,
        'record': record,
        'check_in_closed': timezone.localtime().time() > employee.shift_end,
        'history': EmployeeAttendance.objects.filter(
            employee=employee
        ).order_by('-work_date')[:30],
        'today': today,
    })


@staff_required
def employee_directory(request):
    today = timezone.localdate()
    employees = Employee.objects.select_related('user').all()
    records = EmployeeAttendance.objects.filter(
        work_date=today
    ).select_related('employee', 'employee__user')
    records_by_employee = {
        record.employee_id: record
        for record in records
    }
    current_time = timezone.localtime().time()
    for employee in employees:
        employee.today_record = records_by_employee.get(employee.id)
        employee.shift_ended = current_time > employee.shift_end

    return render(request, 'employee_directory.html', {
        'employees': employees,
        'today': today,
    })


@staff_required
def students(request):
    data = Student.objects.all().order_by('roll_number')
    return render(request, 'students.html', {'students': data})


@staff_required
def add_student(request):
    if request.method == 'POST':
        form = StudentForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Student added successfully.')
            return redirect('students')
    else:
        form = StudentForm()

    return render(request, 'add_student.html', {'form': form})


@staff_required
def mark_attendance(request):
    students_list = Student.objects.all().order_by('roll_number')

    if request.method == 'POST':
        try:
            selected_date = date.fromisoformat(request.POST.get('date', ''))
        except ValueError:
            messages.error(request, 'Please select a valid date.')
            return redirect('mark_attendance')

        if selected_date > timezone.localdate():
            messages.error(request, 'Future attendance is not allowed.')
            return redirect('mark_attendance')

        for student in students_list:
            status = request.POST.get(f'status_{student.id}')
            if status in ('Present', 'Absent'):
                Attendance.objects.update_or_create(
                    student=student,
                    date=selected_date,
                    defaults={'status': status},
                )

        messages.success(request, 'Attendance saved successfully.')
        return redirect('mark_attendance')

    return render(request, 'mark_attendance.html', {
        'students': students_list,
        'today': timezone.localdate(),
    })


@staff_required
def report(request):
    records = Attendance.objects.select_related(
        'student'
    ).order_by('-date')
    return render(request, 'report.html', {'records': records})
