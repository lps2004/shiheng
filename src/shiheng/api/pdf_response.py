"""HTTP response builder for read-only printable PDF exports."""

from __future__ import annotations

from fastapi import Response

from shiheng.application.export_contracts import ExportedDocument


def export_response(document: ExportedDocument, *, public: bool) -> Response:
    headers = {
        "Content-Disposition": f'attachment; filename="{document.filename}"',
        "Cache-Control": "no-store" if public else "private, no-store",
        "Pragma": "no-cache",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, nofollow",
    }
    return Response(
        content=document.content,
        media_type=document.media_type,
        headers=headers,
    )