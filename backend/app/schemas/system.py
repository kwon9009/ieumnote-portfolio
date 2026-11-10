"""이 PC의 이음노트 (F16-b): 학교 바꾸기 · 새 학교 · 가져오기 · 복구 코드 · 교내망 · 받기(음성 인식 모델 · AI 도우미) — routers/system"""
from pydantic import BaseModel, Field


class SchoolRow(BaseModel):
    slug: str
    name: str
    created_at: str
    current: bool


class SchoolIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class SwitchIn(BaseModel):
    slug: str = Field(min_length=1, max_length=60)


class SwitchOut(BaseModel):
    restarting: bool
    slug: str
    name: str


class ImportOut(BaseModel):
    slug: str
    name: str
    verified: bool


class RecoveryIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class RecoveryOut(BaseModel):
    code: str


class LanIn(BaseModel):
    on: bool


class LanOut(BaseModel):
    on: bool
    restarting: bool


class SttIn(BaseModel):
    model: str | None = Field(default=None, max_length=30)


class JobOut(BaseModel):
    running: bool
    progress: int | None
    message: str
    error: str
    done: bool
    target: str = ""         # 받는 모델의 키 · 이름


class ModelRow(BaseModel):
    key: str
    label: str
    desc: str
    size: int
    ram: int
    ready: bool
    selected: bool
    file: str | None = None


class SttState(BaseModel):
    model: str               # 쓰는 모델 이름
    ready: bool
    selected: str
    models: list[ModelRow]
    job: JobOut


class AiState(BaseModel):   # 내장 엔진(F16-d) + 연결 상태
    bundled: bool            # 묶음에 llama-server가 있는가(설치형) — 아니면 LLM_URL의 바깥 서버
    running: bool
    loading: bool
    error: str
    selected: str | None
    engine_on: bool
    models: list[ModelRow]
    ready: bool
    model: str
    reason: str | None
    job: JobOut


class KeyIn(BaseModel):
    key: str = Field(min_length=1, max_length=20)


class ModelIn(BaseModel):
    model: str = Field(min_length=1, max_length=30)


class EngineIn(BaseModel):
    on: bool


class SchoolInfo(BaseModel):
    slug: str
    name: str
    lan: bool
    port: int


class SystemState(BaseModel):
    installed: bool          # 설치형(부팅 파일이 켠 서버)인가 — 아니면 학교 칸은 없다
    school: SchoolInfo | None
    lan_url: str | None      # 교내망에서 열기가 켜져 있으면 학생 기기가 칠 주소
    ram_gb: float | None     # 이음노트가 도는 PC의 램(GB) — 모델을 PC 사양에 맞게 고르게 (F20-c, 결정 97). 알 수 없으면 None
    stt: SttState
    ai: AiState


class StartedOut(BaseModel):
    started: bool            # 거짓이면 이미 돌고 있다


# 백업 (F16-c, 결정 86)
class DriveRow(BaseModel):
    drive: str
    label: str


class BackupFileRow(BaseModel):
    name: str
    at: str
    kind: str
    size: int


class BackupsOut(BaseModel):
    folder: str
    default: bool            # 학교 폴더 아래 기본 자리인가(아니면 USB)
    drives: list[DriveRow]   # 꽂힌 USB
    files: list[BackupFileRow]


class BackupFolderIn(BaseModel):
    drive: str | None = Field(default=None, max_length=3)   # 'E:' 또는 None(기본 폴더)


class BackupFolderOut(BaseModel):
    folder: str
    restarting: bool


class RestoreOut(BaseModel):
    slug: str
    name: str
    restarting: bool         # 설치 직후(상담사 없음)면 바로 그 학교로 다시 켠다
