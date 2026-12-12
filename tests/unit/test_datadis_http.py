"""Offline tests for sanitized Datadis HTTP response handling."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from aiohttp import ClientError

from custom_components.energy_data.api.datadis.client import (
    CONTRACT_URL,
    TOKEN_URL,
    DatadisClient,
    _body_kind,
    _content_type_kind,
    oldest_supported_month,
)
from custom_components.energy_data.api.datadis.exceptions import (
    DatadisAuthenticationError,
    DatadisConnectionError,
    DatadisError,
    DatadisInvalidResponse,
    DatadisRateLimitError,
)
from custom_components.energy_data.api.provider import (
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderConnectionError,
    EnergyDataProviderError,
    EnergyDataProviderInvalidResponseError,
    EnergyDataProviderRateLimitError,
    create_energy_data_provider,
)
from custom_components.energy_data.models import Supply


class _Response:
    def __init__(
        self,
        body: bytes,
        content_type: str,
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._body = body
        self.content_type = content_type
        self.status = status
        self.headers = headers or {}

    async def __aenter__(self) -> _Response:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def read(self) -> bytes:
        return self._body

    async def text(self) -> str:
        return self._body.decode()


class _Session:
    def __init__(
        self,
        response: _Response,
        *,
        responses: list[_Response] | None = None,
        post_response: _Response | None = None,
        get_error: Exception | None = None,
        post_error: Exception | None = None,
    ) -> None:
        self._response = response
        self._responses = list(responses or [response])
        self._post_response = post_response or response
        self._get_error = get_error
        self._post_error = post_error
        self.get_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.post_args: tuple[tuple[object, ...], dict[str, object]] | None = None

    def get(self, *args: object, **kwargs: object) -> _Response:
        self.get_calls.append((args, kwargs))
        if self._get_error is not None:
            raise self._get_error
        if self._responses:
            return self._responses.pop(0)
        return self._response

    def post(self, *args: object, **kwargs: object) -> _Response:
        self.post_args = (args, kwargs)
        if self._post_error is not None:
            raise self._post_error
        return self._post_response


@pytest.mark.parametrize(
    ("datadis_error", "provider_error"),
    [
        (DatadisError, EnergyDataProviderError),
        (DatadisAuthenticationError, EnergyDataProviderAuthenticationError),
        (DatadisConnectionError, EnergyDataProviderConnectionError),
        (DatadisRateLimitError, EnergyDataProviderRateLimitError),
        (DatadisInvalidResponse, EnergyDataProviderInvalidResponseError),
    ],
)
def test_datadis_errors_implement_provider_error_categories(
    datadis_error: type[Exception], provider_error: type[Exception]
) -> None:
    """Adapter-specific failures remain catchable through the provider contract."""
    assert isinstance(datadis_error(), provider_error)


def test_provider_factory_creates_datadis_adapter() -> None:
    """The provider factory owns the current adapter selection."""
    session = object()
    timezone = ZoneInfo("Europe/Madrid")
    with patch(
        "custom_components.energy_data.api.datadis.client.DatadisClient"
    ) as datadis_client:
        result = create_energy_data_provider(
            session, "test-user", "test-password", timezone
        )

    datadis_client.assert_called_once_with(
        session, "test-user", "test-password", timezone
    )
    assert result is datadis_client.return_value


@pytest.mark.parametrize("content_type", ["text/html", "text/plain"])
async def test_valid_json_is_accepted_with_non_json_content_type(
    content_type: str,
) -> None:
    client = DatadisClient(
        _Session(_Response(b'{"supplies": []}', content_type)),  # type: ignore[arg-type]
        "user",
        "password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "token"

    assert await client.async_get_supplies() == []


async def test_request_without_cached_token_authenticates_before_get() -> None:
    session = _Session(
        _Response(b'{"supplies": []}', "application/json"),
        post_response=_Response(b"fresh-token", "text/plain"),
    )
    client = DatadisClient(
        session,  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )

    assert await client.async_get_supplies() == []
    assert client._token == "fresh-token"
    assert session.post_args is not None
    assert len(session.get_calls) == 1


async def test_invalid_json_reports_sanitized_endpoint_diagnostics() -> None:
    body = b"<html>private payload ES0000000000000000AA</html>"
    client = DatadisClient(
        _Session(_Response(body, "text/html")),  # type: ignore[arg-type]
        "user",
        "password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "token"

    with pytest.raises(DatadisInvalidResponse) as error:
        await client.async_get_supplies()

    message = str(error.value)
    assert "get-supplies-v2" in message
    assert "HTTP 200" in message
    assert "content_type=html" in message
    assert "body_kind=markup" in message
    assert "private payload" not in message
    assert "ES0000000000000000AA" not in message


async def test_rate_limit_error_does_not_infer_retry_delay() -> None:
    client = DatadisClient(
        _Session(
            _Response(
                b"",
                "text/plain",
                status=429,
            )
        ),  # type: ignore[arg-type]
        "user",
        "password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "token"

    with pytest.raises(DatadisRateLimitError) as error:
        await client.async_get_supplies()

    assert str(error.value) == "Datadis rate limit reached; wait before retrying."
    assert not hasattr(error.value, "retry_after")


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("application/json", "json"),
        ("text/json", "json"),
        ("application/problem+json", "json"),
        ("text/html", "html"),
        ("text/plain", "text"),
        ("application/octet-stream", "other"),
    ],
)
def test_response_content_type_classification_is_bounded(
    content_type: str, expected: str
) -> None:
    assert _content_type_kind(content_type) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b" \t", "empty"),
        (b'{"safe": true}', "json_like"),
        (b"[1]", "json_like"),
        (b"<html>private</html>", "markup"),
        (b"\x00binary", "text_or_binary"),
    ],
)
def test_response_body_classification_does_not_expose_contents(
    body: bytes, expected: str
) -> None:
    assert _body_kind(body) == expected


async def test_authentication_stores_token_and_posts_credentials() -> None:
    session = _Session(
        _Response(b"", "text/plain"),
        post_response=_Response(b"token-value", "text/plain"),
    )
    client = DatadisClient(
        session,  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )

    await client.async_authenticate()

    assert client._token == "token-value"
    assert session.post_args is not None
    args, kwargs = session.post_args
    assert args == (TOKEN_URL,)
    assert kwargs["data"] == {
        "username": "test-user",
        "password": "test-password",
    }


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, b"", DatadisAuthenticationError),
        (403, b"", DatadisAuthenticationError),
        (200, b"Bad credentials", DatadisAuthenticationError),
        (200, b"   ", DatadisConnectionError),
        (503, b"unavailable", DatadisConnectionError),
    ],
)
async def test_authentication_errors_are_mapped_without_body_leaks(
    status: int, body: bytes, error: type[Exception]
) -> None:
    client = DatadisClient(
        _Session(
            _Response(b"", "text/plain"),
            post_response=_Response(body, "text/plain", status=status),
        ),  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )

    with pytest.raises(error):
        await client.async_authenticate()


@pytest.mark.parametrize(
    "error", [TimeoutError(), ClientError("synthetic transport failure")]
)
async def test_authentication_transport_failures_are_normalized(
    error: Exception,
) -> None:
    client = DatadisClient(
        _Session(_Response(b"", "text/plain"), post_error=error),  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )

    with pytest.raises(DatadisConnectionError, match="authentication request failed"):
        await client.async_authenticate()


async def test_get_reauthenticates_once_after_unauthorized_response() -> None:
    session = _Session(
        _Response(b'{"supplies": []}', "application/json"),
        responses=[
            _Response(b"", "text/plain", status=401),
            _Response(b'{"supplies": []}', "application/json"),
        ],
        post_response=_Response(b"fresh-token", "text/plain"),
    )
    client = DatadisClient(
        session,  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "expired-token"

    assert await client.async_get_supplies() == []
    assert len(session.get_calls) == 2
    assert session.get_calls[0][1]["headers"] == {
        "Authorization": "Bearer expired-token"
    }
    assert session.get_calls[1][1]["headers"] == {"Authorization": "Bearer fresh-token"}


async def test_get_reports_unauthorized_after_single_reauthentication() -> None:
    session = _Session(
        _Response(b"", "text/plain"),
        responses=[
            _Response(b"", "text/plain", status=401),
            _Response(b"", "text/plain", status=401),
        ],
        post_response=_Response(b"fresh-token", "text/plain"),
    )
    client = DatadisClient(
        session,  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "expired-token"

    with pytest.raises(
        DatadisAuthenticationError, match="rejected the authenticated request"
    ):
        await client.async_get_supplies()

    assert len(session.get_calls) == 2


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (_Response(b"", "text/plain", status=503), DatadisConnectionError),
        (_Response(b"\xff", "application/json"), DatadisInvalidResponse),
        (_Response(b"[]", "application/json"), DatadisInvalidResponse),
    ],
)
async def test_get_rejects_transport_status_encoding_and_non_object_json(
    response: _Response, error: type[Exception]
) -> None:
    client = DatadisClient(
        _Session(response),  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "token"

    with pytest.raises(error) as raised:
        await client.async_get_supplies()
    if response.status == 503:
        assert str(raised.value) == "Datadis returned HTTP 503"


@pytest.mark.parametrize("error", [TimeoutError(), ClientError("synthetic failure")])
async def test_get_transport_failures_are_normalized(error: Exception) -> None:
    client = DatadisClient(
        _Session(_Response(b"", "text/plain"), get_error=error),  # type: ignore[arg-type]
        "test-user",
        "test-password",
        ZoneInfo("Europe/Madrid"),
    )
    client._token = "token"

    with pytest.raises(DatadisConnectionError, match="Datadis request failed"):
        await client.async_get_supplies()


async def test_consumption_and_demand_requests_clamp_to_supported_window() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    client = DatadisClient(
        _Session(_Response(b"", "text/plain")),  # type: ignore[arg-type]
        "test-user",
        "test-password",
        timezone,
    )
    supply = Supply("CUPS", "1234", 1)
    today = datetime.now(timezone).date()
    earliest = oldest_supported_month(today)
    get_json = AsyncMock(side_effect=[{"timeCurve": []}, {"maxPower": []}])
    with patch.object(client, "_async_get_json", get_json):
        assert (
            await client.async_get_consumption(
                supply, earliest - timedelta(days=1), earliest - timedelta(days=1)
            )
            == []
        )
        assert (
            await client.async_get_consumption(
                supply, earliest - timedelta(days=1), earliest
            )
            == []
        )
        assert (
            await client.async_get_maximum_demand(
                supply, earliest - timedelta(days=1), earliest
            )
            == []
        )
        assert (
            await client.async_get_maximum_demand(
                supply, earliest - timedelta(days=2), earliest - timedelta(days=1)
            )
            == []
        )

    assert get_json.await_count == 2
    assert get_json.await_args_list[0].args[1]["startDate"] == earliest.strftime(
        "%Y/%m"
    )
    assert get_json.await_args_list[1].args[1]["startDate"] == earliest.strftime(
        "%Y/%m"
    )


async def test_contract_request_uses_supply_identity_and_normalizes_response() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    client = DatadisClient(
        _Session(_Response(b"", "text/plain")),  # type: ignore[arg-type]
        "test-user",
        "test-password",
        timezone,
    )
    supply = Supply("synthetic-cups", "1234", 1)
    get_json = AsyncMock(
        return_value={
            "contract": [
                {
                    "startDate": "2026/01/01",
                    "endDate": "",
                    "marketer": "Synthetic marketer",
                    "contractedPowerkW": [4.6, 4.6],
                }
            ]
        }
    )

    with patch.object(client, "_async_get_json", get_json):
        contracts = await client.async_get_contracts(supply)

    assert contracts[0].marketer == "Synthetic marketer"
    get_json.assert_awaited_once_with(
        CONTRACT_URL,
        {"cups": "synthetic-cups", "distributorCode": "1234"},
    )
