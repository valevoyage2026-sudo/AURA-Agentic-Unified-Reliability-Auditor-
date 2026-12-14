"""Upload safety (file types, content sniffing, size) and batched ingestion of files that arrive together."""
import io
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.upload_guard import UploadRejected, validate_upload
from app.main import app
from tests.helpers import auth_headers

client = TestClient(app)
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
EXE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64
ELF = b"\x7fELF\x02\x01\x01" + b"\x00" * 64


def _zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.txt", "hello")
    return buf.getvalue()


def _org(prefix="org-up"):
    return f"{prefix}{int(time.time() * 1000)}"


# --- validate_upload ----------------------------------------------------------

@pytest.mark.parametrize("name,data", [
    ("notes.txt", b"Library fines are $5 per day."),
    ("policy.md", b"# Policy\n\nFines are $5."),
    ("table.csv", b"a,b\n1,2\n"),
    ("data.json", b'{"a": 1}'),
    ("policy.PDF", PDF),
    ("café.txt", "café policy".encode("utf-8")),
])
def test_allowed_files_pass(name, data):
    assert validate_upload(name, data).startswith(".")


@pytest.mark.parametrize("name", [
    "setup.exe", "lib.dll", "run.bat", "run.cmd", "run.sh", "run.ps1", "run.msi", "run.scr", "run.com",
    "app.jar", "app.apk", "x.js", "x.vbs", "x.py", "x.php", "page.html", "image.svg", "x.lnk",
    "bundle.zip", "bundle.rar", "bundle.7z", "bundle.tar", "bundle.gz", "bundle.tgz", "disk.iso",
    "doc.docx", "doc.xlsm", "doc.doc", "noextension", "",
])
def test_disallowed_extensions_rejected(name):
    with pytest.raises(UploadRejected) as e:
        validate_upload(name, b"harmless text")
    assert e.value.status_code == 415


@pytest.mark.parametrize("name,data", [
    ("policy.txt", EXE),                      # exe renamed to .txt
    ("policy.pdf", EXE),                      # exe renamed to .pdf
    ("policy.md", ELF),                       # linux binary renamed
    ("policy.txt", _zip_bytes()),             # zip renamed to .txt
    ("policy.pdf", _zip_bytes()),             # zip renamed to .pdf
    ("policy.csv", b"\x1f\x8b\x08\x00" + b"\x00" * 20),   # gzip renamed
    ("policy.txt", b"#!/bin/sh\nrm -rf /\n"),  # shell script renamed
    ("policy.txt", b"plain start\x00\x01\x02 then binary"),  # NUL bytes
    ("policy.json", b"\xff\xfe\xfa\xfb binary junk " * 10),  # not UTF-8
    ("policy.pdf", b"just text, not a pdf"),   # pdf extension, no pdf header
    ("policy.pdf.exe", PDF),                   # double extension: last one counts
    ("policy.exe.txt", EXE),                   # allowed ext, executable content
])
def test_disguised_or_dangerous_content_rejected(name, data):
    with pytest.raises(UploadRejected) as e:
        validate_upload(name, data)
    assert e.value.status_code == 415


def test_empty_and_oversize_rejected(monkeypatch):
    with pytest.raises(UploadRejected) as e:
        validate_upload("a.txt", b"")
    assert e.value.status_code == 400
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 100)
    with pytest.raises(UploadRejected) as e:
        validate_upload("a.txt", b"x" * 101)
    assert e.value.status_code == 413


# --- HTTP endpoints -----------------------------------------------------------

def _upload(headers, name, data, path="/v1/documents/ground_truth/upload", c=None):
    return (c or client).post(path, headers=headers, data={"domain": "academic"},
                              files={"file": (name, data, "application/octet-stream")})


@pytest.fixture
def shared_loop_client():
    """One event loop for every request, like a real server (a bare TestClient starts one loop per request)."""
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("path,role", [
    ("/v1/documents/ground_truth/upload", "reviewer"),
    ("/v1/documents/verify_upload", "user"),
    ("/v1/documents/verify_upload/stream", "user"),
])
@pytest.mark.parametrize("name,data", [("virus.exe", EXE), ("bundle.zip", _zip_bytes()), ("renamed.txt", EXE), ("renamed.pdf", _zip_bytes())])
def test_every_upload_endpoint_rejects_harmful_files(path, role, name, data):
    r = _upload(auth_headers(role, _org()), name, data, path)
    assert r.status_code == 415, (path, name, r.text)
    assert "detail" in r.json()


def test_oversize_upload_rejected_with_413(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 1000)
    r = _upload(auth_headers("reviewer", _org()), "big.txt", b"a" * 5000)
    assert r.status_code == 413


def test_rejected_file_is_never_ingested():
    org = _org()
    h = auth_headers("reviewer", org)
    assert _upload(h, "evil.exe", EXE).status_code == 415
    assert client.get("/v1/documents/ground_truth/list", headers=h).json()["documents"] == []


def test_valid_upload_still_works():
    org = _org()
    h = auth_headers("reviewer", org)
    r = _upload(h, "fees.txt", b"Library fines are $5 per day.")
    assert r.status_code == 200 and r.json()["title"] == "fees.txt"


# --- batching -------------------------------------------------------------------

def test_files_arriving_together_are_ingested_as_one_batch(monkeypatch, shared_loop_client):
    monkeypatch.setattr(settings, "UPLOAD_BATCH_WINDOW_SECONDS", 0.5)
    org = _org()
    h = auth_headers("reviewer", org)
    from app.core.compliance_service import compliance_service
    calls = []
    real = compliance_service.ingest_documents

    def spy(requests, org_id="default"):
        calls.append((org_id, [r.title for r in requests]))
        return real(requests, org_id=org_id)

    names = [f"policy_{i}.txt" for i in range(4)]
    with patch.object(compliance_service, "ingest_documents", side_effect=spy):
        # the batcher captured the bound method at import; point it at the spy for this test
        from app.main import policy_upload_batcher
        monkeypatch.setattr(policy_upload_batcher, "_ingest_batch", compliance_service.ingest_documents)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda n: _upload(h, n, f"Rule number {n}: fines are $5 per day.".encode(), c=shared_loop_client), names))

    assert all(r.status_code == 200 for r in results)
    assert sorted(r.json()["title"] for r in results) == names  # each caller got its own file's result
    assert len(calls) == 1 and sorted(calls[0][1]) == names and calls[0][0] == org
    listed = [d["title"] for d in shared_loop_client.get("/v1/documents/ground_truth/list", headers=h).json()["documents"]]
    assert sorted(listed) == names


def test_batches_are_per_organization(monkeypatch, shared_loop_client):
    monkeypatch.setattr(settings, "UPLOAD_BATCH_WINDOW_SECONDS", 0.4)
    a, b = _org("org-ba"), _org("org-bb")
    from app.core.compliance_service import compliance_service
    from app.main import policy_upload_batcher
    calls = []
    real = compliance_service.ingest_documents

    def spy(requests, org_id="default"):
        calls.append((org_id, len(requests)))
        return real(requests, org_id=org_id)

    monkeypatch.setattr(policy_upload_batcher, "_ingest_batch", spy)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_upload, auth_headers("reviewer", o), f"p{i}.txt", f"Policy {o} {i} says fines are $5.".encode(), c=shared_loop_client)
                for o in (a, b) for i in range(2)]
        assert all(f.result().status_code == 200 for f in futs)
    assert sorted(calls) == sorted([(a, 2), (b, 2)])


def test_one_bad_file_does_not_block_the_rest_of_the_batch(monkeypatch, shared_loop_client):
    monkeypatch.setattr(settings, "UPLOAD_BATCH_WINDOW_SECONDS", 0.4)
    h = auth_headers("reviewer", _org())
    with ThreadPoolExecutor(max_workers=3) as pool:
        good1 = pool.submit(_upload, h, "one.txt", b"First policy: fines are $5 per day.", c=shared_loop_client)
        bad = pool.submit(_upload, h, "two.exe", EXE, c=shared_loop_client)
        good2 = pool.submit(_upload, h, "three.txt", b"Third policy: deposits are $20.", c=shared_loop_client)
    assert good1.result().status_code == 200 and good2.result().status_code == 200
    assert bad.result().status_code == 415


def test_batch_closes_after_max_wait(monkeypatch):
    """A steady trickle of files cannot keep a batch open forever."""
    from app.core.upload_batcher import UploadBatcher
    import asyncio
    monkeypatch.setattr(settings, "UPLOAD_BATCH_WINDOW_SECONDS", 0.3)
    monkeypatch.setattr(settings, "UPLOAD_BATCH_MAX_WAIT_SECONDS", 0.5)
    sizes = []
    batcher = UploadBatcher(lambda reqs, org: (sizes.append(len(reqs)), list(reqs))[1])

    async def trickle():
        tasks = []
        for i in range(5):
            tasks.append(asyncio.ensure_future(batcher.submit("o", i)))
            await asyncio.sleep(0.2)  # always inside the 0.3 s window
        await asyncio.gather(*tasks)

    asyncio.run(trickle())
    assert len(sizes) >= 2 and sum(sizes) == 5
