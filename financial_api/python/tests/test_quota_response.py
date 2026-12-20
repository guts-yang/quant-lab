import json
import sys
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
import requests

from marketdb.providers.rest import RestApiError, RestProvider
from marketdb.quota import response_envelope

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit" / "fuyao" / "scripts"))
import fuyao_client


@pytest.mark.parametrize("toolkit", [True, False])
@pytest.mark.parametrize("status,reason,attempts", [
    (429, "daily_limited; 今日额度已达上限，请明日重试", 1),
    (200, "daily_limited", 1),
    (429, "rate_limited; 建议降低请求频率", 3),
])
def test_quota_retries(monkeypatch, toolkit, status, reason, attempts):
    response = requests.Response()
    response.status_code = status
    message = "User quota exceeded: " + reason
    response._content = json.dumps(dict(code=4001, message=message, request_id="quota", data=None)).encode()
    get = Mock(return_value=response)
    monkeypatch.setattr("time.sleep", lambda _: None)
    key = str(uuid4())
    if toolkit:
        monkeypatch.setattr(fuyao_client, "_token", lambda _: key)
        monkeypatch.setattr(fuyao_client, "_session", lambda: Mock(get=get))
        with pytest.raises(fuyao_client.FuyaoApiError) as error:
            fuyao_client._get("/quota", {})
    else:
        monkeypatch.setattr(requests, "get", get)
        provider = RestProvider(fuyao_client.BASE_URL, key)
        with pytest.raises(RestApiError) as error:
            provider._request("/quota")
    assert (error.value.code, error.value.message, error.value.request_id) == (4001, message, "quota")
    assert get.call_count == attempts


@pytest.mark.parametrize("content", [b"not json", b'{"code":0}', b'{"code":4001,"message":null}'])
def test_non_quota_429_keeps_http_error(content):
    response = requests.Response()
    response.status_code = 429
    response._content = content
    with pytest.raises(requests.HTTPError):
        response_envelope(response)
