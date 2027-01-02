"""The AI service of OrgMe (``rbe/orgme-ai``), as ``argos`` asks it.

The service holds the model, its address, and its key. ``argos`` holds none of
them: it reads who answers from ``GET /status`` and sends each question to
``POST /v1/chat/completions``. The service writes one folder for each app, with
the token of the app and the certificate of the service, and
``ORGME_AI_CLIENT_DIR`` names it.

This opener uses no proxy of the environment and follows no redirect, and the
service must be at an address of this machine. So the text of a unit goes to the
service and nowhere else. Whether the *model* is on this machine is what
``external`` of ``GET /status`` answers, and ``factory.create_provider`` decides
on it.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import ssl
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .transport import is_loopback_host

CLIENT_DIR_VARIABLE = "ORGME_AI_CLIENT_DIR"
URL_VARIABLE = "ORGME_AI_URL"
#: The port of the service inside the pod.
DEFAULT_URL = "https://127.0.0.1:4175"
#: Says that a person started this request. The service refuses a cloud AI without it.
OWNER_ACTION_HEADER = "X-Orgme-Owner-Action"

#: Seconds for a request that waits for no model.
_SHORT_TIMEOUT = 10
_UNLOAD_TIMEOUT = 70
#: Far above the longest answer of a model. A longer one is no answer.
_MAX_ANSWER_BYTES = 32 * 1024 * 1024

_TOKEN = re.compile(r"[!-~]+")

HOW_TO_START = (
    "make run and make argos start it with argos. Inside OrgMe, make run of OrgMe does."
)


class AiServiceError(RuntimeError):
    """The service could not be asked, or it refused."""


class AiServiceUnreachable(AiServiceError):
    """No answer came back, and the same request can work a moment later."""


class AiServiceTimeout(AiServiceError):
    """The answer took longer than the request allowed. Never asked again."""


class AiServiceRefusal(AiServiceError):
    """The service answered with an error of its own or of the model server.

    ``provider_status`` is the HTTP status with which the model server refused,
    or None when it did not answer with one.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: str = "",
        provider_status: int | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.provider_status = provider_status

    @property
    def is_transient(self) -> bool:
        """Whether the same question can work a moment later."""
        if self.code == "unreachable":
            return True
        if self.code == "provider-error":
            return self.provider_status is None or self.provider_status >= 500
        return not self.code and self.status >= 500


@dataclass(frozen=True)
class ModelInUse:
    """The model that answers ``argos`` now, as ``GET /status`` names it."""

    provider: str
    model: str
    host: str
    external: bool

    def __str__(self) -> str:
        return f"{self.model} ({self.provider} at {self.host})"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an error: the service sends none."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AiService:
    """One connection setting of the service. Holds no token and no answer."""

    def __init__(self, client_dir: str, url: str = DEFAULT_URL):
        self.client_dir = client_dir
        self.url = url.rstrip("/")

    @classmethod
    def from_environment(cls, env: Mapping[str, str] | None = None) -> "AiService":
        env = os.environ if env is None else env
        return cls(
            env.get(CLIENT_DIR_VARIABLE, "").strip(),
            env.get(URL_VARIABLE, "").strip() or DEFAULT_URL,
        )

    def model_in_use(self) -> ModelInUse:
        """Who answers a question now. Raises when no model is set up."""
        status = self._request("GET", "/status", timeout=_SHORT_TIMEOUT)
        if status.get("ready") is not True:
            raise AiServiceError(
                "The AI service has no model for argos. Open the AI settings, in OrgMe "
                "or in the AI service alone, and choose the local AI."
            )
        external = status.get("external")
        if not isinstance(external, bool):
            raise AiServiceError(
                "The AI service did not say whether its model is on this machine."
            )
        return ModelInUse(
            provider=str(status.get("provider") or ""),
            model=str(status.get("model") or ""),
            host=str(status.get("host") or ""),
            external=external,
        )

    def answer(self, question: dict, *, by_owner: bool, timeout: int) -> dict:
        """The one answer to ``question``, a body of ``POST /v1/chat/completions``."""
        headers = {OWNER_ACTION_HEADER: "true"} if by_owner else {}
        return self._request(
            "POST", "/v1/chat/completions", question, headers=headers, timeout=timeout
        )

    def unload(self) -> str:
        """Have the local model leave the memory. Answers its name."""
        answer = self._request("POST", "/model/unload", {}, timeout=_UNLOAD_TIMEOUT)
        return str(answer.get("model") or "")

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        headers: dict[str, str] | None = None,
        timeout: int,
    ) -> dict:
        token, context = self._credentials()
        request = urllib.request.Request(
            f"{self.url}{path}",
            data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                **(headers or {}),
            },
            method=method,
        )
        try:
            with _opener(context).open(request, timeout=timeout) as response:
                answer = json.loads(_bounded(response).decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise _refusal(e) from e
        except TimeoutError as e:
            # Above OSError, which it is a subclass of: a slow answer must not
            # read as a lost connection, because only that one is asked again.
            raise AiServiceTimeout(
                f"The AI service did not answer within {timeout}s."
            ) from e
        except (OSError, http.client.HTTPException) as e:
            raise AiServiceUnreachable(
                f"The AI service does not answer at {self.url}: "
                f"{getattr(e, 'reason', None) or e}\n{HOW_TO_START}"
            ) from e
        except ValueError as e:
            raise AiServiceError(f"The AI service sent no usable answer: {e}") from e
        if not isinstance(answer, dict):
            raise AiServiceError("The AI service sent an answer of the wrong shape.")
        return answer

    def _credentials(self) -> tuple[str, ssl.SSLContext]:
        """The token and the trust, read again each time: the service can write new ones."""
        if not self.client_dir:
            raise AiServiceError(
                f"argos has no access to the AI service: {CLIENT_DIR_VARIABLE} is not "
                f"set.\n{HOW_TO_START}"
            )
        if not self.url.startswith("https://") or not is_loopback_host(self.url):
            raise AiServiceError(
                f"{URL_VARIABLE} is {self.url!r}, and it must be an https address of "
                "this machine. The text of the units goes there."
            )
        folder = Path(self.client_dir)
        try:
            token = (folder / "token").read_text(encoding="utf-8").strip()
            context = ssl.create_default_context(cafile=str(folder / "cert.pem"))
        except (OSError, ValueError) as e:
            raise AiServiceError(
                f"The folder {self.client_dir} of {CLIENT_DIR_VARIABLE} has no readable "
                f"token and cert.pem of the AI service: {e}\n{HOW_TO_START}"
            ) from e
        if not _TOKEN.fullmatch(token):
            # Never quoted: a part of it can be the real token.
            raise AiServiceError(
                f"The file token in {self.client_dir} holds no token of the AI service."
            )
        return token, context


def _bounded(response) -> bytes:
    content = response.read(_MAX_ANSWER_BYTES + 1)
    if len(content) > _MAX_ANSWER_BYTES:
        raise ValueError(f"the answer is longer than {_MAX_ANSWER_BYTES} bytes")
    return content


def _opener(context: ssl.SSLContext) -> urllib.request.OpenerDirector:
    # ProxyHandler({}) replaces the handler that reads HTTPS_PROXY.
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
        _NoRedirect(),
    )


def _refusal(e: urllib.error.HTTPError) -> AiServiceRefusal:
    try:
        body = json.loads(_bounded(e).decode("utf-8", errors="replace"))
    except (OSError, ValueError, http.client.HTTPException):
        body = None
    if not isinstance(body, dict):
        body = {}
    provider_status = body.get("providerStatus")
    if not isinstance(provider_status, int):
        provider_status = None
    message = str(body.get("error") or f"The AI service answered HTTP {e.code}.")
    if provider_status is not None:
        message += f" Its HTTP status is {provider_status}."
    return AiServiceRefusal(
        message,
        status=e.code,
        code=str(body.get("code") or ""),
        provider_status=provider_status,
    )
