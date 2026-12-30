from django.contrib import admin
from .models import Attendance, Employee, EmployeeAttendance, Student


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        'employee_id',
        'user',
        'department',
        'job_title',
        'shift_start',
        'shift_end',
        'is_approved',
    )
    list_filter = ('is_approved', 'department')
    search_fields = (
        'employee_id',
        'user__username',
        'user__first_name',
        'user__last_name',
        'department',
        'job_title',
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        should_be_active = obj.is_approved or obj.user.is_staff or obj.user.is_superuser
        if obj.user.is_active != should_be_active:
            obj.user.is_active = should_be_active
            obj.user.save(update_fields=['is_active'])


@admin.register(EmployeeAttendance)
class EmployeeAttendanceAdmin(admin.ModelAdmin):
    list_display = ('employee', 'work_date', 'check_in', 'check_out')
    list_filter = ('work_date', 'employee__department')
    search_fields = ('employee__employee_id', 'employee__user__username')
    readonly_fields = ('employee', 'work_date', 'check_in', 'check_out')


admin.site.register(Student)
admin.site.register(Attendance)






