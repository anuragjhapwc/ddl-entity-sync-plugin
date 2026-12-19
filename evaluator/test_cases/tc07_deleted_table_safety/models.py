from django.db import models

class DeprecatedToken(models.Model):
    token = models.CharField(max_length=255)
    class Meta:
        db_table = 'deprecated_tokens'
