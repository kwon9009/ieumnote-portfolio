"""모델 받기 · 고르기 명령 (F17 — 시연 서버 · 개발 PC용. 설치형 상담사 PC는 학교 설정 화면에서 한다):

    python -m app.model_cli llm light|balanced|strong [--select]      AI 모델(GGUF, services/engine.LLM_MODELS)을 STT_MODEL_DIR/llm 에
    python -m app.model_cli stt small|turbo|large-v3 [--select]      음성 인식 모델을 STT_MODEL_DIR/<이름> 에
    python -m app.model_cli show                                     받은 것 · 고른 것

--select 는 받은 뒤 그 모델을 고른다(STT_MODEL_DIR/selected.json). 엔진은 켜지 않는다 — 서버가 켜질 때(main.lifespan) 고른 모델로 켠다.
deploy/install.sh · update.sh 가 서비스 계정으로 부른다. 받는 동안 10%마다 한 줄. 인터넷이 필요하다."""
import sys
import threading
import time

from .services import engine, installer


def _watch(job: installer.Job, stop: threading.Event) -> None:
    shown = -1
    while not stop.wait(1.0):
        step = (job.progress or 0) // 10 * 10
        if step != shown and job.message:
            shown = step
            print(f"  {job.message}", flush=True)


def _run(target, job: installer.Job, *args) -> None:
    stop = threading.Event()
    watcher = threading.Thread(target=_watch, args=(job, stop), daemon=True)
    watcher.start()
    try:
        target(job, *args)
    finally:
        stop.set()


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "show":
        chosen = engine.selected()
        print("AI 모델:", ", ".join(f"{row['key']}({'있음' if row['ready'] else '없음'})" for row in engine.llm_models()), "· 고른 것:", chosen["llm"] or "없음", "· 엔진 켜 두기:", chosen["engine_on"])
        print("음성 인식:", ", ".join(f"{row['key']}({'있음' if row['ready'] else '없음'})" for row in engine.stt_models()), "· 고른 것:", chosen["stt"])
        return 0
    if len(argv) < 3 or argv[1] not in ("llm", "stt"):
        print(__doc__)
        return 2
    kind, key, select = argv[1], argv[2], "--select" in argv[3:]
    job = installer.Job("cli")
    started = time.monotonic()
    try:
        if kind == "llm":
            if key not in engine.LLM_MODELS:
                print("받을 수 있는 AI 모델:", ", ".join(engine.LLM_MODELS))
                return 2
            if engine.model_ready(key):
                print("이미 있습니다:", engine.model_file(key))
            else:
                print(f"{engine.LLM_MODELS[key]['label']} 모델을 받습니다 → {engine.model_file(key)} ({engine.LLM_MODELS[key]['size'] / 2**30:.1f}GB)")
                _run(installer.llm_download, job, key, False)
            if select:
                engine.save_selected(llm=key)
        else:
            if key not in engine.STT_MODELS:
                print("받을 수 있는 음성 인식 모델:", ", ".join(engine.STT_MODELS))
                return 2
            if engine.stt_ready(key):
                print("이미 있습니다:", installer.STT_MODEL_DIR / key)
            else:
                print(f"{engine.STT_MODELS[key]['label']} 모델을 받습니다 → {installer.STT_MODEL_DIR / key} ({engine.STT_MODELS[key]['size'] / 2**30:.1f}GB)")
                _run(installer.stt_download, job, key)
            if select:
                engine.save_selected(stt=key)
    except Exception as error:   # 까닭 한 줄 — 키 · 값 없음
        print("받지 못했습니다:", str(error)[:300])
        return 1
    print(f"끝 ({time.monotonic() - started:.0f}초)" + (" — 골랐습니다." if select else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
