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
    target: str = ""  # 받는 모델의 이름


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
    model: str
    ready: bool
    selected: str
    models: list[ModelRow]
    job: JobOut


class AiState(BaseModel):
    bundled: bool  # 설치 파일에 llama-server가 들어 있는지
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
    installed: bool  # 설치형인지
    school: SchoolInfo | None
    lan_url: str | None  # 교내망에 공개했을 때 학생 기기가 접속할 주소
    ram_gb: float | None  # GB
    stt: SttState
    ai: AiState


class StartedOut(BaseModel):
    started: bool  # False면 이미 실행 중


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
    default: bool  # 학교 폴더 안의 기본 위치인지
    drives: list[DriveRow]
    files: list[BackupFileRow]


class BackupFolderIn(BaseModel):
    drive: str | None = Field(default=None, max_length=3)  # 예: "E:". null이면 기본 폴더


class BackupFolderOut(BaseModel):
    folder: str
    restarting: bool


class RestoreOut(BaseModel):
    slug: str
    name: str
    restarting: bool  # 설치 직후면 복원한 학교로 바로 다시 켠다
