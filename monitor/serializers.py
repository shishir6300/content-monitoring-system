from rest_framework import serializers
from .models import Keyword, ContentItem, Flag


class KeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = Keyword
        fields = ["id", "name", "created_at"]
        read_only_fields = ["id", "created_at"]


class ContentItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContentItem
        fields = ["id", "title", "source", "body", "last_updated", "created_at"]
        read_only_fields = ["id", "created_at"]


class FlagSerializer(serializers.ModelSerializer):
    keyword_name = serializers.CharField(source="keyword.name", read_only=True)
    content_title = serializers.CharField(source="content_item.title", read_only=True)
    content_source = serializers.CharField(source="content_item.source", read_only=True)

    class Meta:
        model = Flag
        fields = [
            "id",
            "keyword",
            "keyword_name",
            "content_item",
            "content_title",
            "content_source",
            "score",
            "status",
            "suppressed_at_content_version",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "keyword",
            "keyword_name",
            "content_item",
            "content_title",
            "content_source",
            "score",
            "suppressed_at_content_version",
            "created_at",
            "updated_at",
        ]


class FlagStatusUpdateSerializer(serializers.ModelSerializer):
    """Used for PATCH /flags/{id}/ – only status is writable."""

    class Meta:
        model = Flag
        fields = ["status"]

    def validate_status(self, value):
        allowed = {Flag.STATUS_PENDING, Flag.STATUS_RELEVANT, Flag.STATUS_IRRELEVANT}
        if value not in allowed:
            raise serializers.ValidationError(f"Status must be one of: {', '.join(allowed)}")
        return value

    def update(self, instance, validated_data):
        new_status = validated_data.get("status", instance.status)

        if new_status == Flag.STATUS_IRRELEVANT and instance.status != Flag.STATUS_IRRELEVANT:
            # Record the current content version so suppression logic can compare later
            instance.suppressed_at_content_version = instance.content_item.last_updated

        elif new_status != Flag.STATUS_IRRELEVANT:
            # Clearing irrelevant status resets the suppression anchor
            instance.suppressed_at_content_version = None

        instance.status = new_status
        instance.save(update_fields=["status", "suppressed_at_content_version", "updated_at"])
        return instance
