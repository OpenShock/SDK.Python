"""The generated package matches the committed OpenAPI document."""

import importlib
import importlib.util
import json
import pkgutil
import sys
from pathlib import Path

import openshock.rest.api

ROOT = Path(__file__).resolve().parent.parent
METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "trace"}


def load_generate():
    spec = importlib.util.spec_from_file_location("generate", ROOT / "scripts" / "generate.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["generate"] = module
    spec.loader.exec_module(module)
    return module


generate = load_generate()
RAW = json.loads((ROOT / "openapi" / "openapi.json").read_text(encoding="utf-8"))
#: The document as the generator sees it: without admin and session-only operations.
SPEC = generate.prepare(json.loads(json.dumps(RAW)))


def operation_modules():
    for tag in pkgutil.iter_modules(openshock.rest.api.__path__):
        package = importlib.import_module(f"openshock.rest.api.{tag.name}")
        for module in pkgutil.iter_modules(package.__path__):
            yield importlib.import_module(f"{package.__name__}.{module.name}")


def test_every_operation_has_a_module_with_sync_and_async_variants():
    operations = [op for item in SPEC["paths"].values() for method, op in item.items() if method in METHODS]
    modules = list(operation_modules())
    assert len(modules) == len(operations) > 50
    for module in modules:
        # Operations without a response body only get the *_detailed pair.
        for variant in ("sync_detailed", "asyncio_detailed"):
            assert callable(getattr(module, variant, None)), f"{module.__name__}.{variant}"
        assert hasattr(module, "sync") == hasattr(module, "asyncio")


def test_every_schema_has_a_model():
    import openshock.rest.models as models

    assert len(models.__all__) >= len(SPEC["components"]["schemas"])


def test_spec_preparation():
    document = {
        "openapi": "3.2.0",
        "paths": {
            "/x": {
                "parameters": [],
                "post": {
                    "requestBody": {
                        "content": {"application/json": {"a": 1}, "text/json": {}, "application/*+json": {}}
                    },
                    "responses": {
                        "200": {"content": {"application/json": {"b": 2}, "text/plain": {}}},
                        "201": {"content": {"text/plain": {"c": 3}}},
                        "204": {},
                    },
                },
            }
        },
    }
    post = generate.prepare(document)["paths"]["/x"]["post"]
    assert document["openapi"] == "3.1.0"
    assert post["requestBody"]["content"] == {"application/json": {"a": 1}}
    assert post["responses"]["200"]["content"] == {"application/json": {"b": 2}}
    assert post["responses"]["201"]["content"] == {"text/plain": {"c": 3}}


def test_admin_and_session_only_operations_are_not_generated():
    remaining = [op for item in SPEC["paths"].values() for method, op in item.items() if method in METHODS]
    assert not any("Admin" in op.get("tags", []) for op in remaining)
    assert not any(op.get("security") == [{"UserSessionCookie": []}] for op in remaining)
    assert not any(path.startswith("/1/admin") for path in SPEC["paths"])
    # Everything an API token or a hub token can call is still there.
    for path, item in RAW["paths"].items():
        for method, op in item.items():
            if method not in METHODS or "Admin" in op.get("tags", []):
                continue
            schemes = {name for requirement in op.get("security") or [] for name in requirement}
            if schemes != {"UserSessionCookie"}:
                assert method in SPEC["paths"][path], f"{method} {path}"

    import openshock.rest.api as api

    names = {module.name for module in pkgutil.iter_modules(api.__path__)}
    assert "admin" not in names and "sessions" not in names
    assert {"shockers", "hub_management", "hub_endpoints", "meta"} <= names


def test_excluding_operations_drops_their_models():
    document = {
        "paths": {
            "/keep": {
                "get": {
                    "responses": {
                        "200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/A"}}}}
                    }
                }
            },
            "/admin": {
                "get": {
                    "tags": ["Admin"],
                    "responses": {
                        "200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/C"}}}}
                    },
                }
            },
            "/mixed": {
                "get": {"security": [{"UserSessionCookie": []}], "responses": {}},
                "post": {"security": [{"ApiToken": []}, {"UserSessionCookie": []}], "responses": {}},
            },
        },
        "components": {"schemas": {"A": {"properties": {"b": {"$ref": "#/components/schemas/B"}}}, "B": {}, "C": {}}},
    }
    generate.prepare(document)
    assert set(document["paths"]) == {"/keep", "/mixed"}
    assert set(document["paths"]["/mixed"]) == {"post"}
    assert set(document["components"]["schemas"]) == {"A", "B"}
