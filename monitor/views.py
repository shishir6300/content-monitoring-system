from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Keyword, Flag
from .serializers import (
    KeywordSerializer,
    FlagSerializer,
    FlagStatusUpdateSerializer,
)
from .services import run_scan


class KeywordListCreateView(generics.ListCreateAPIView):
    """
    GET  /keywords/  – list all keywords
    POST /keywords/  – create a new keyword
    """
    queryset = Keyword.objects.all().order_by("name")
    serializer_class = KeywordSerializer


class ScanView(APIView):
    """
    POST /scan/  – trigger a scan against the configured source.
    Optional JSON body: {"source": "mock"}  (default: "mock")
    """

    def post(self, request):
        source = request.data.get("source", "mock")
        try:
            stats = run_scan(source=source)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        if "error" in stats:
            return Response(stats, status=status.HTTP_400_BAD_REQUEST)

        return Response({"source": source, "results": stats}, status=status.HTTP_200_OK)


class FlagListView(generics.ListAPIView):
    """
    GET /flags/           – list all flags
    GET /flags/?status=pending  – filter by status
    """
    serializer_class = FlagSerializer

    def get_queryset(self):
        qs = Flag.objects.select_related("keyword", "content_item").order_by("-score", "-created_at")
        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs


class FlagDetailView(generics.UpdateAPIView):
    """
    PATCH /flags/{id}/  – update the review status of a flag
    """
    queryset = Flag.objects.select_related("content_item")
    serializer_class = FlagStatusUpdateSerializer
    http_method_names = ["patch", "head", "options"]

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        return Response(FlagSerializer(updated).data)
