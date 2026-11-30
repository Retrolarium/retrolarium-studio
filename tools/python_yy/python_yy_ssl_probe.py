from pathlib import Path
import ssl
import _hashlib
import hashlib
import json
import sys
import urllib.request
import traceback

out = Path(sys.argv[1])
base = Path(__file__).resolve().parent
result = {
    "status": "RUNNING",
    "python": sys.version,
    "windows": list(sys.getwindowsversion()),
    "checks": {},
    "security_tests_run": False,
}


def save():
    out.write_text(json.dumps(result, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


save()
try:
    result["openssl"] = ssl.OPENSSL_VERSION
    result["checks"]["ssl_import"] = True
    save()
    result["checks"]["openssl_sha256"] = (
        _hashlib.openssl_sha256(b"retrolarium-yy").hexdigest()
        == "3065c6fc0fbd9fe7ecc6a336bede45a62cdb3b708e4684f5ee25ef75847c67d5"
    )
    assert result["checks"]["openssl_sha256"]
    save()
    assert len(ssl.RAND_bytes(32)) == 32
    result["checks"]["random_bytes"] = True
    save()
    context = ssl.create_default_context(cafile=str(base / "cacert.pem"))
    result["ca_store"] = context.cert_store_stats()
    assert result["ca_store"]["x509_ca"] > 0
    result["checks"]["context"] = True
    save()
    default_context = ssl.create_default_context()
    result["default_ca_store"] = default_context.cert_store_stats()
    result["checks"]["default_context"] = True
    save()
    url = "https://codeload.github.com/RetrolariumLab/smb1_src/zip/eb8faad337056e074e78ec5f3b496be24e7de761"
    req = urllib.request.Request(url, headers={"User-Agent": "Retrolarium-local-functional-check"})
    with urllib.request.urlopen(req, context=context, timeout=30) as response:
        payload = response.read(4 * 1024 * 1024)
        assert response.status == 200 and payload.startswith(b"PK")
        result["https"] = {
            "url": url,
            "status": response.status,
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    result["checks"]["verified_https_download"] = True
    result["status"] = "PASS"
except BaseException:
    result["status"] = "FAIL"
    result["error"] = traceback.format_exc()
save()
print(json.dumps(result, ensure_ascii=True), flush=True)
raise SystemExit(0 if result["status"] == "PASS" else 1)
