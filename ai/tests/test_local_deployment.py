"""Offline deployment contract checks; the optional demo is never real bank data."""

import importlib.util
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from credit_intent.catalog import CatalogProduct
from credit_intent.profile import fetch_profile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "demo_api", ROOT / "deployment/demo_api.py"
)
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


@pytest.fixture
def demo_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), demo.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_demo_catalog_uses_real_schema_and_filters_over_http(demo_server):
    client = build_opener(ProxyHandler({}))
    with client.open(
        demo_server + "/credits/products?purpose=working_capital&amount=1500000"
    ) as response:
        assert response.headers["X-Demo-Data"] == "synthetic-not-bank-tariffs"
        records = json.load(response)
    assert records
    for record in records:
        product = CatalogProduct.model_validate(record)
        assert "Учебный" in product.name
        assert "Синтетическая" in product.description
        assert "working_capital" in product.purposes
        assert product.min_amount <= 1500000 <= product.max_amount
    with client.open(demo_server + "/credits/products?amount=999999999") as response:
        assert json.load(response) == []


def test_demo_profile_is_explicitly_authorized_and_read_only(demo_server, monkeypatch):
    company_id = demo.FIXTURES["company"]["id"]
    client = build_opener(ProxyHandler({}))
    with pytest.raises(HTTPError) as denied:
        client.open(demo_server + "/companies/" + company_id)
    assert denied.value.code == 401
    monkeypatch.setenv("CREDIT_BACKEND_URL", demo_server)
    monkeypatch.setenv("CREDIT_BACKEND_TOKEN", "demo-profile-token-not-production")
    result = fetch_profile(company_id)
    assert result["status"] == "ok"
    assert result["company"]["id"] == company_id
    assert "синтетические" in result["company"]["name"]
    assert result["company"]["annual_revenue"] == 24000000
    before = json.dumps(demo.FIXTURES, sort_keys=True)
    with pytest.raises(HTTPError) as mutation:
        client.open(
            Request(demo_server + "/credits/products", data=b"{}", method="POST")
        )
    assert mutation.value.code == 501
    assert json.dumps(demo.FIXTURES, sort_keys=True) == before


def test_compose_local_mode_limits_and_persistence():
    yaml = pytest.importorskip("yaml")
    compose = yaml.safe_load((ROOT / "compose.ai.yaml").read_text())
    ai = compose["services"]["ai"]
    assert ai["environment"]["CREDIT_DIALOGUE_BACKEND"] == "local"
    assert ai["environment"]["CREDIT_INTENT_DEVICE"] == "cpu"
    assert ai["environment"]["CREDIT_INTENT_THREADS"] == "2"
    assert ai["cpus"] == "2.0" and ai["mem_limit"] == "1536m"
    assert "exchange:/data" in ai["volumes"]
    assert "ports" not in ai  # the classifier must have no external network route
    assert compose["services"]["gateway"]["ports"][0].startswith("127.0.0.1:")
    assert compose["networks"]["local-ai"]["internal"] is True
    assert ai["networks"] == ["local-ai"]
    assert "catalog-demo" not in compose["services"]
    override = yaml.safe_load((ROOT / "deployment/compose.demo.yaml").read_text())
    assert override["services"]["catalog-demo"]["mem_limit"] == "96m"


def test_image_includes_local_weights_and_cpu_only_pins():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "COPY . ." not in dockerfile
    assert '--workers", "1' in dockerfile
    assert "HF_HUB_OFFLINE=1" in dockerfile
    assert "torch.version.cuda is None" in dockerfile
    assert "models/rubert-tiny2-v2/" in dockerfile
    lock = (ROOT / "requirements-runtime.lock").read_text()
    assert "torch-2.14.1%2Bcpu-cp313-cp313-manylinux_2_28_x86_64.whl#sha256=" in lock
    assert "torch-2.14.1%2Bcpu-cp313-cp313-manylinux_2_28_aarch64.whl#sha256=" in lock
    assert "nvidia-" not in lock
    assert "license: mit" in (ROOT / "LICENSES/rubert-tiny2-MODEL-CARD.txt").read_text()


def test_artifact_manifest_detects_corrupted_weights(tmp_path):
    artifact_spec = importlib.util.spec_from_file_location(
        "verify_artifacts", ROOT / "deployment/verify_artifacts.py"
    )
    module = importlib.util.module_from_spec(artifact_spec)
    artifact_spec.loader.exec_module(module)
    assert module.verify() >= 3
    path = tmp_path / "weights.bin"
    path.write_bytes(b"verified weights")
    import hashlib

    manifest = {
        "weights.bin": {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    }
    assert module.verify(tmp_path, manifest) == 1
    path.write_bytes(b"tampered weights")
    with pytest.raises(ValueError, match="digest"):
        module.verify(tmp_path, manifest)
