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

from ..core.config import LLM_API_KEY, LLM_MODEL, LLM_TIMEOUT, LLM_URL, TRIAL

_THINK = re.compile(r"<think>.*?</think>\s*|^\s*</think>\s*", re.S)   # 생각 블록, 그리고 생각을 끈 하이브리드 모델이 흘리는 앞머리 </think>(Qwen3-1.7B, 2026-11-09 실측)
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
            raise LLMError(f"모델 {self.model}이(가) 답 대신 생각만 쓰다 끝났습니다. 생각 모드가 없는 모델(qwen3:4b-instruct)을 다운로드해 .env의 LLM_MODEL에 적어 주세요.")
        return text


ADAPTER = OpenAICompatible(LLM_URL, LLM_MODEL, LLM_API_KEY, LLM_TIMEOUT)   # 시험은 이것을 가짜로 바꾼다


def use(url: str, model: str) -> None:
    """내장 엔진이 켜졌다(F16-d, services/engine) — 그 주소 · 모델로 바꿔 끼운다"""
    global ADAPTER
    ADAPTER = OpenAICompatible(url, model, "", LLM_TIMEOUT)


def use_default() -> None:
    """엔진이 꺼졌다 — 원래 설정(LLM_URL · LLM_MODEL: 올라마 · 교내망 서버)으로"""
    global ADAPTER
    ADAPTER = OpenAICompatible(LLM_URL, LLM_MODEL, LLM_API_KEY, LLM_TIMEOUT)


def model_listed(name: str, names: list[str]) -> bool:
    """qwen3:4b-instruct는 그대로, 태그 없는 qwen3는 qwen3:latest와 같다"""
    if name in names:
        return True
    return ":" not in name and f"{name}:latest" in names


def tier_label(model: str) -> str | None:
    """내장 엔진의 모델 이름(ieumnote-<갈래>)이면 학교 설정의 구분 이름(경량 · 균형 · 고성능), 바깥 서버(Ollama 등)의 모델이면 None (F20-a).
    화면은 'ieumnote-balanced' 대신 '균형 모델'이라고 보인다 — 상담사가 학교 설정의 모델 표와 같은 말로 읽게."""
    from . import engine
    for key, spec in engine.LLM_MODELS.items():
        if model == engine.alias(key):
            return spec["label"]
    return None


def status() -> dict:
    """화면 · 요청이 보는 상태 + 모델 구분 이름(label, F20-a)."""
    found = _status()
    return {**found, "label": tier_label(found["model"])}


def _status() -> dict:
    """화면 · 요청이 보는 상태 — available이 거짓이면 reason에 할 일 한 줄(모델 받기 · 엔진 켜기 · 서버 켜기).
    내장 엔진(F16-d)이 있으면 그 상태가 먼저 — 모델을 안 받았거나 켜는 중이거나 꺼져 있으면 바깥 서버를 묻지 않는다"""
    if TRIAL:   # 체험판에는 모델을 넣지 않았다(가장 작은 것도 1GB)
        return {"available": False, "model": "", "reason": "체험판에는 AI 모델을 넣지 않았습니다. 설치해서 쓰는 판에서는 그 PC 안의 모델이 일지 초안을 만듭니다."}
    from . import engine   # 늦게 — engine이 이 모듈을 들인다
    if engine.bundled():
        chosen = engine.selected()["llm"]
        if chosen is None or not (engine.model_ready(chosen) or engine.fake() is not None):
            return {"available": False, "model": "", "reason": "AI 모델을 아직 다운로드하지 않았습니다. 설정의 AI 도우미에서 모델을 다운로드하세요(인터넷 필요, 1GB에서 5GB)."}
        if engine.loading():
            return {"available": False, "model": engine.alias(chosen), "reason": "AI 엔진을 켜는 중입니다(모델을 불러오는 데 10~30초). 잠시 뒤 다시 눌러 주세요."}
        if not engine.running():
            return {"available": False, "model": engine.alias(chosen), "reason": engine.last_error() or "AI 엔진이 꺼져 있습니다. 설정의 AI 도우미에서 'AI 엔진 켜 두기'를 켜세요."}
    model = model_name()
    try:
        names = ADAPTER.models()
    except Exception:
        return {"available": False, "model": model,
                "reason": "AI 도우미 서버에 연결할 수 없습니다. 설치형이면 설정의 AI 도우미에서 모델을 다운로드하고, 개발 서버나 시연 서버면 LLM_URL의 서버(Ollama 등)를 켜 두세요."}
    if names and not model_listed(model, names):
        return {"available": False, "model": model,
                "reason": f"모델 {model}이(가) 아직 없습니다. LLM_URL의 서버에 그 모델을 다운로드해 두세요(Ollama면 ollama pull {model})."}
    return {"available": True, "model": model, "reason": None}


def model_name() -> str:
    """지금 어댑터의 모델 이름 — 시험의 가짜 어댑터엔 이름이 없을 수 있다"""
    return getattr(ADAPTER, "model", LLM_MODEL)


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
            raise LLMError(f"모델 {model_name()}이(가) 없습니다. 설정의 AI 도우미에서 모델을 다운로드한 뒤 다시 눌러 주세요.") from None
        raise LLMError("AI 도우미 서버가 요청을 거절했습니다. 서버 기록을 확인해 주세요.") from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError):
        raise LLMError("AI 도우미 서버가 응답하지 않습니다. 설정의 AI 도우미에서 상태를 확인하고 다시 눌러 주세요.") from None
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
