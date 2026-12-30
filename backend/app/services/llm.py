"""AI 모델 호출. OpenAI 호환 API(chat/completions)를 쓰는 서버면 Ollama, vLLM, llama-server 모두 연결할 수 있다.

주소는 이 PC나 사설망만 허용한다(config.check_local_url).
상담실 PC가 느려지지 않도록 생성은 한 번에 하나만 하고, 겹치면 바로 거절한다.
"""

import json
import re
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager

from ..core.config import LLM_API_KEY, LLM_MODEL, LLM_TIMEOUT, LLM_URL, TRIAL

# 생각 과정(<think>)을 떼어 낸다. 닫는 태그만 남기는 모델도 있다
_THINK = re.compile(r"<think>.*?</think>\s*|^\s*</think>\s*", re.S)
_lock = threading.Lock()


class LLMError(Exception):
    """화면에 그대로 보여 줄 오류 문구."""


class OpenAICompatible:
    """OpenAI 호환 API 클라이언트."""

    def __init__(self, url: str, model: str, api_key: str = "", timeout: int = 300) -> None:
        self.url, self.model, self.api_key, self.timeout = url, model, api_key, timeout

    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            self.url + path, data=body, headers=headers, method="POST" if payload is not None else "GET"
        )
        with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def models(self) -> list[str]:
        """서버에 있는 모델 이름."""
        data = self._request("/models", timeout=5)
        return [str(row.get("id", "")) for row in data.get("data", [])]

    def complete(self, system: str, user: str, *, max_tokens: int = 900, temperature: float = 0.3) -> str:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        data = self._request("/chat/completions", payload)
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("AI 도우미가 빈 답을 보냈습니다. 다시 시도해 주세요.")
        message = choices[0].get("message") or {}
        text = _THINK.sub("", message.get("content") or "").strip()
        if not text and (message.get("reasoning") or message.get("reasoning_content")):
            # 생각 모드 모델은 답을 쓰기 전에 길이 제한에 걸린다. Ollama의 OpenAI 호환 API로는 생각 모드를 끌 수 없다
            raise LLMError(
                f"모델 {self.model}이(가) 답 대신 생각만 쓰다 끝났습니다. 생각 모드가 없는 모델(qwen3:4b-instruct)을 다운로드해 .env의 LLM_MODEL에 적어 주세요."
            )
        return text


ADAPTER = OpenAICompatible(LLM_URL, LLM_MODEL, LLM_API_KEY, LLM_TIMEOUT)  # 테스트에서 가짜로 바꾼다


def use(url: str, model: str) -> None:
    """내장 엔진을 쓰도록 바꾼다."""
    global ADAPTER
    ADAPTER = OpenAICompatible(url, model, "", LLM_TIMEOUT)


def use_default() -> None:
    """원래 설정(LLM_URL, LLM_MODEL)으로 되돌린다."""
    global ADAPTER
    ADAPTER = OpenAICompatible(LLM_URL, LLM_MODEL, LLM_API_KEY, LLM_TIMEOUT)


def model_listed(name: str, names: list[str]) -> bool:
    """서버에 있는 모델인지. 태그가 없으면 :latest로 본다."""
    if name in names:
        return True
    return ":" not in name and f"{name}:latest" in names


def tier_label(model: str) -> str | None:
    """내장 모델의 이름을 화면에 보일 이름(경량, 균형, 고성능)으로 바꾼다. 내장 모델이 아니면 None."""
    from . import engine

    for key, spec in engine.LLM_MODELS.items():
        if model == engine.alias(key):
            return spec["label"]
    return None


def status() -> dict:
    """모델의 상태와 화면에 보일 이름."""
    found = _status()
    return {**found, "label": tier_label(found["model"])}


def _status() -> dict:
    """모델의 상태. 쓸 수 없으면 reason에 해야 할 일을 적는다."""
    if TRIAL:  # 가장 작은 모델도 1GB라 체험판에는 넣지 않았다
        return {
            "available": False,
            "model": "",
            "reason": "체험판에는 AI 모델을 넣지 않았습니다. 설치해서 쓰는 판에서는 그 PC 안의 모델이 일지 초안을 만듭니다.",
        }
    from . import engine

    if engine.bundled():
        chosen = engine.selected()["llm"]
        if chosen is None or not (engine.model_ready(chosen) or engine.fake() is not None):
            return {
                "available": False,
                "model": "",
                "reason": "AI 모델을 아직 다운로드하지 않았습니다. 설정의 AI 도우미에서 모델을 다운로드하세요(인터넷 필요, 1GB에서 5GB).",
            }
        if engine.loading():
            return {
                "available": False,
                "model": engine.alias(chosen),
                "reason": "AI 엔진을 켜는 중입니다(모델을 불러오는 데 10~30초). 잠시 뒤 다시 눌러 주세요.",
            }
        if not engine.running():
            return {
                "available": False,
                "model": engine.alias(chosen),
                "reason": engine.last_error()
                or "AI 엔진이 꺼져 있습니다. 설정의 AI 도우미에서 'AI 엔진 켜 두기'를 켜세요.",
            }
    model = model_name()
    try:
        names = ADAPTER.models()
    except Exception:
        return {
            "available": False,
            "model": model,
            "reason": "AI 도우미 서버에 연결할 수 없습니다. 설치형이면 설정의 AI 도우미에서 모델을 다운로드하고, 개발 서버나 시연 서버면 LLM_URL의 서버(Ollama 등)를 켜 두세요.",
        }
    if names and not model_listed(model, names):
        return {
            "available": False,
            "model": model,
            "reason": f"모델 {model}이(가) 아직 없습니다. LLM_URL의 서버에 그 모델을 다운로드해 두세요(Ollama면 ollama pull {model}).",
        }
    return {"available": True, "model": model, "reason": None}


def model_name() -> str:
    """지금 쓰는 모델의 이름."""
    return getattr(ADAPTER, "model", LLM_MODEL)


@contextmanager
def working():
    """작업 하나가 끝날 때까지 잠근다. 다른 작업이 있으면 기다리지 않고 LLMError."""
    if not _lock.acquire(blocking=False):
        raise LLMError("다른 AI 작업이 진행 중입니다. 끝난 뒤 다시 눌러 주세요.")
    try:
        yield
    finally:
        _lock.release()


def complete(system: str, user: str, *, max_tokens: int = 900) -> str:
    """모델을 한 번 호출한다. working() 안에서 부른다."""
    try:
        text = ADAPTER.complete(system, user, max_tokens=max_tokens)
    except LLMError:
        raise
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise LLMError(
                f"모델 {model_name()}이(가) 없습니다. 설정의 AI 도우미에서 모델을 다운로드한 뒤 다시 눌러 주세요."
            ) from None
        raise LLMError("AI 도우미 서버가 요청을 거절했습니다. 서버 기록을 확인해 주세요.") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        raise LLMError(
            "AI 도우미 서버가 응답하지 않습니다. 설정의 AI 도우미에서 상태를 확인하고 다시 눌러 주세요."
        ) from None
    except Exception:
        raise LLMError("AI 초안을 만들지 못했습니다. 잠시 뒤 다시 시도해 주세요.") from None
    if not text:
        raise LLMError("AI 도우미가 빈 답을 보냈습니다. 다시 시도해 주세요.")
    return text
