"""AI 도우미의 모델 어댑터 (F13, 결정 83): OpenAI 호환 chat/completions 하나로 Ollama(이 PC) · vLLM(교내망) · LM Studio를 다 감싼다.

쓰는 것은 표준 라이브러리(urllib)뿐 — 새 패키지 없음. 주소는 core/config.check_local_url이 이 PC · 사설망으로 막아 두었다.
status()는 화면 · 요청이 보는 상태(패키지가 아니라 서버 · 모델이 있는가). 생성은 한 번에 하나만(working() 잠금 — CPU만 있는 상담실 PC가 멈추지 않게,
겹치면 바로 '기다렸다가'). 긴 축어록을 구간으로 나눠 여러 번 부르는 일(F13-b)은 working() 하나 안에서 complete()를 거듭 부른다.
시험은 ADAPTER를 가짜로 바꾸고 status를 바꿔 끼운다. 모델이 생각 과정(<think>)을 섞어 보내면 떼어 내고, 생각만 쓰다 끝났으면(하이브리드 qwen3:4b) 까닭을 알린다."""
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

from ..core.config import LLM_API_KEY, LLM_MODEL, LLM_TIMEOUT, LLM_URL

_THINK = re.compile(r"<think>.*?</think>\s*", re.S)
_lock = threading.Lock()   # 생성은 한 번에 하나


class LLMError(Exception):
    """화면에 그대로 보여 줄 한국어 문장 — 음성 · 글 조각은 싣지 않는다"""


class OpenAICompatible:
    """POST {url}/chat/completions · GET {url}/models"""

    def __init__(self, url: str, model: str, api_key: str = "", timeout: int = 300) -> None:
        self.url, self.model, self.api_key, self.timeout = url, model, api_key, timeout

    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.url + path, data=body, headers=headers, method="POST" if payload is not None else "GET")
        with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def models(self) -> list[str]:
        """서버가 아는 모델 이름들 — 연결 확인(5초)"""
        data = self._request("/models", timeout=5)
        return [str(row.get("id", "")) for row in data.get("data", [])]

    def complete(self, system: str, user: str, *, max_tokens: int = 900, temperature: float = 0.3) -> str:
        payload = {"model": self.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                   "max_tokens": max_tokens, "temperature": temperature, "stream": False}
        data = self._request("/chat/completions", payload)
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("AI 도우미가 빈 답을 보냈습니다. 다시 시도해 주세요.")
        message = choices[0].get("message") or {}
        text = _THINK.sub("", message.get("content") or "").strip()
        if not text and (message.get("reasoning") or message.get("reasoning_content")):
            # 생각 모드 모델(qwen3:4b 같은 하이브리드)이 답 대신 생각만 쓰다 길이 상한에 닿았다 — Ollama의 OpenAI 호환 주소론 생각을 끌 수 없다(2026-11-05 실측)
            raise LLMError(f"모델 {self.model}이(가) 답 대신 생각만 쓰다 끝났습니다. 생각 모드가 없는 모델(qwen3:4b-instruct)을 받아 .env의 LLM_MODEL에 적어 주세요.")
        return text


ADAPTER = OpenAICompatible(LLM_URL, LLM_MODEL, LLM_API_KEY, LLM_TIMEOUT)   # 시험은 이것을 가짜로 바꾼다


def model_listed(name: str, names: list[str]) -> bool:
    """qwen3:4b-instruct는 그대로, 태그 없는 qwen3는 qwen3:latest와 같다"""
    if name in names:
        return True
    return ":" not in name and f"{name}:latest" in names


def status() -> dict:
    """화면 · 요청이 보는 상태 — available이 거짓이면 reason에 할 일 한 줄(서버 켜기 · 모델 받기)"""
    try:
        names = ADAPTER.models()
    except Exception:
        return {"available": False, "model": LLM_MODEL,
                "reason": "AI 도우미 서버(Ollama)에 연결할 수 없습니다. 이 PC에 Ollama를 설치해 켜 두세요. 설치하면 PC를 켤 때 저절로 켜집니다."}
    if names and not model_listed(LLM_MODEL, names):
        return {"available": False, "model": LLM_MODEL,
                "reason": f"모델 {LLM_MODEL}이(가) 아직 없습니다. 명령 프롬프트에서 ollama pull {LLM_MODEL} 을 한 번 실행하세요(인터넷 필요, 몇 분)."}
    return {"available": True, "model": LLM_MODEL, "reason": None}


@contextmanager
def working():
    """한 작업(초안 하나 · 요약 하나 — 구간이 여럿이어도) 동안 잠근다. 겹치면 바로 LLMError — 줄을 세우지 않는다(요청이 묶이면 화면이 멈춘 듯 보인다)."""
    if not _lock.acquire(blocking=False):
        raise LLMError("다른 AI 작업이 진행 중입니다. 끝난 뒤 다시 눌러 주세요.")
    try:
        yield
    finally:
        _lock.release()


def complete(system: str, user: str, *, max_tokens: int = 900) -> str:
    """한 번 부른다 — working() 안에서. 오류는 상담사가 할 일이 보이는 한 줄로."""
    try:
        text = ADAPTER.complete(system, user, max_tokens=max_tokens)
    except LLMError:
        raise
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise LLMError(f"모델 {LLM_MODEL}이(가) 없습니다. ollama pull {LLM_MODEL} 을 실행한 뒤 다시 눌러 주세요.") from None
        raise LLMError("AI 도우미 서버가 요청을 거절했습니다. 서버 기록을 확인해 주세요.") from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError):
        raise LLMError("AI 도우미 서버가 응답하지 않습니다. Ollama가 켜져 있는지 확인하고 다시 눌러 주세요.") from None
    except Exception:
        raise LLMError("AI 초안을 만들지 못했습니다. 잠시 뒤 다시 시도해 주세요.") from None
    if not text:
        raise LLMError("AI 도우미가 빈 답을 보냈습니다. 다시 시도해 주세요.")
    return text


def generate(system: str, user: str, *, max_tokens: int = 900) -> tuple[str, float]:
    """단독 한 번(잠금 포함) → (글, 걸린 초) — 시험 · 스크립트용"""
    with working():
        started = time.monotonic()
        text = complete(system, user, max_tokens=max_tokens)
        return text, round(time.monotonic() - started, 1)
