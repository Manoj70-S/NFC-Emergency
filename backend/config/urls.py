import os
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from django.http import FileResponse, Http404, HttpResponse

def serve_research_paper_pdf(request):
    pdf_path = os.path.join(settings.BASE_DIR.parent, "HealthTag_Research_Paper.pdf")
    if not os.path.exists(pdf_path):
        pdf_path = os.path.join(settings.BASE_DIR, "HealthTag_Research_Paper.pdf")
    if os.path.exists(pdf_path):
        resp = FileResponse(open(pdf_path, "rb"), content_type="application/pdf")
        resp["Content-Disposition"] = 'inline; filename="HealthTag_Research_Paper.pdf"'
        return resp
    raise Http404("Research paper PDF not found.")

def root_redirect(request):
    return HttpResponse(
        '<!DOCTYPE html><html><head>'
        '<meta http-equiv="refresh" content="0; url=http://localhost:5173/">'
        '<title>HealthTag Medical System</title>'
        '<style>body{font-family:system-ui,-apple-system,sans-serif;text-align:center;padding:60px 20px;background:#f8fafc;color:#1e293b;}'
        '.card{max-width:500px;margin:0 auto;background:#fff;padding:32px;border-radius:12px;box-shadow:0 4px 12px rgba(0,0,0,0.08);}'
        'h2{margin-top:0;color:#0f172a;}'
        'a.btn{display:inline-block;margin-top:16px;padding:12px 24px;background:#0284c7;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;}'
        'a.btn:hover{background:#0369a1;}'
        '</style></head><body>'
        '<div class="card">'
        '<h2>🏥 HealthTag Backend API is Running</h2>'
        '<p style="color:#64748b;line-height:1.5;">You are currently viewing the Django backend on Port 8000.<br/>The visual application runs on the frontend dev server.</p>'
        '<a class="btn" href="http://localhost:5173/">👉 Open HealthTag App (Port 5173)</a>'
        '<p style="margin-top:16px;"><a href="/HealthTag_Research_Paper.pdf" style="color:#0284c7;font-weight:bold;">📄 Download Research Paper PDF</a></p>'
        '<p style="margin-top:24px;font-size:13px;color:#94a3b8;">'
        'Direct API: <a href="/api/" style="color:#0284c7;">/api/</a> &nbsp;|&nbsp; '
        'Django Admin: <a href="/admin/" style="color:#0284c7;">/admin/</a>'
        '</p>'
        '</div></body></html>'
    )

urlpatterns = [
    path("", root_redirect, name="root-redirect"),
    path("HealthTag_Research_Paper.pdf", serve_research_paper_pdf, name="research-paper-pdf"),
    path("paper.pdf", serve_research_paper_pdf, name="research-paper-pdf-short"),
    path("admin/", admin.site.urls),
    path("api/", include("api.urls")),
]

# Patient photos are strictly protected and served only through authenticated
# endpoints (/api/records/<tag_token>/photo/ and /api/me/photo/).
# Direct unrestricted static serving of MEDIA_URL is disabled for HIPAA/privacy compliance.
