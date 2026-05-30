from django.db import models


class AdminAuditLog(models.Model):

    class ActionType(models.TextChoices):
        USER_CREATED    = 'USER_CREATED',    'User Created'
        USER_UPDATED    = 'USER_UPDATED',    'User Updated'
        USER_DEACTIVATED = 'USER_DEACTIVATED', 'User Deactivated'
        USER_ACTIVATED  = 'USER_ACTIVATED',  'User Activated'
        PASSWORD_RESET  = 'PASSWORD_RESET',  'Password Reset'
        FACE_REGISTERED = 'FACE_REGISTERED', 'Face Registered'
        BRANCH_CREATED  = 'BRANCH_CREATED',  'Branch Created'
        BRANCH_UPDATED  = 'BRANCH_UPDATED',  'Branch Updated'
        BRANCH_TOGGLED  = 'BRANCH_TOGGLED',  'Branch Toggled'
        LOGIN           = 'LOGIN',           'Login'
        LOGOUT          = 'LOGOUT',          'Logout'

    performed_by  = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL,
        null=True, related_name='audit_actions'
    )
    action_type   = models.CharField(max_length=30, choices=ActionType.choices)
    target_user   = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='audit_events'
    )
    target_branch = models.ForeignKey(
        'accounts.Branch', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='audit_events'
    )
    description   = models.CharField(max_length=255)
    metadata      = models.JSONField(default=dict, blank=True)
    ip_address    = models.GenericIPAddressField(null=True, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes  = [
            models.Index(fields=['-created_at']),
            models.Index(fields=['action_type']),
            models.Index(fields=['performed_by']),
        ]

    def __str__(self):
        return f"{self.action_type} by {self.performed_by} at {self.created_at}"