from django.db import models


class Keyword(models.Model):
    name = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class ContentItem(models.Model):
    title = models.CharField(max_length=500)
    source = models.CharField(max_length=100)
    body = models.TextField()
    last_updated = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("title", "source")

    def __str__(self):
        return f"{self.title} [{self.source}]"


class Flag(models.Model):
    STATUS_PENDING = "pending"
    STATUS_RELEVANT = "relevant"
    STATUS_IRRELEVANT = "irrelevant"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_RELEVANT, "Relevant"),
        (STATUS_IRRELEVANT, "Irrelevant"),
    ]

    keyword = models.ForeignKey(Keyword, on_delete=models.CASCADE, related_name="flags")
    content_item = models.ForeignKey(ContentItem, on_delete=models.CASCADE, related_name="flags")
    score = models.IntegerField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    # Stores the content version (last_updated) at the time the flag was marked irrelevant.
    # If content_item.last_updated advances past this, the flag resurfaces.
    suppressed_at_content_version = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("keyword", "content_item")

    def __str__(self):
        return f"Flag({self.keyword.name!r} -> {self.content_item.title!r}, {self.status})"
