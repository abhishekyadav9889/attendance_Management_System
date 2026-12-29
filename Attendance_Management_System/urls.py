from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('attendance_Management_System.urls')),
    path(
        'accounts/password_reset/',
        auth_views.PasswordResetView.as_view(
            template_name='employee_auth/password_reset_form.html',
            email_template_name='employee_auth/password_reset_email.html',
            subject_template_name='employee_auth/password_reset_subject.txt',
        ),
        name='password_reset',
    ),
    path(
        'accounts/password_reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='employee_auth/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'accounts/reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='employee_auth/password_reset_confirm.html',
        ),
        name='password_reset_confirm',
    ),
    path(
        'accounts/reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='employee_auth/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('accounts/', include('django.contrib.auth.urls')),
]