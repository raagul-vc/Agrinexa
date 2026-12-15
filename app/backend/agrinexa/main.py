"""App factory. Run (from the project root):
    C:/AgriNexaData/venv/Scripts/python.exe -I -m uvicorn --app-dir app/backend agrinexa.main:app --port 8600
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from .config import Settings
from .db import Base, make_engine, make_sessionmaker, migrate
from . import models_census  # noqa: F401  (registers census tables before create_all)
from . import models_f2  # noqa: F401  (registers feature2 tables before create_all)
from . import models_f3  # noqa: F401  (registers feature3 tables before create_all)
from . import models_f4  # noqa: F401  (registers feature4 tables before create_all)
from . import models_f5  # noqa: F401  (registers feature5 tables before create_all)
from .models import ModelVersion
from .retrain import JobManager, subprocess_runner
from .routers import census, conditions, core, executive, feature1, feature2, feature3, feature4, feature5, models_api, reports, roles, yield_prediction

log = logging.getLogger("agrinexa")


def register_model(sm, info, run_dir=None):
    """Record the loaded model. The first model ever registered becomes the active one."""
    with sm() as db:
        mv = db.scalar(select(ModelVersion).where(ModelVersion.name == info.name))
        if mv is None:
            has_active = db.scalar(select(ModelVersion.id).where(ModelVersion.lifecycle == "active")) is not None
            mv = ModelVersion(feature="feature1", name=info.name, status=info.status, checkpoint_sha256=info.checkpoint_sha256,
                              settings=info.settings, metrics=info.metrics, run_dir=str(run_dir) if run_dir else None,
                              lifecycle="candidate" if has_active else "active")
            db.add(mv); db.commit()
        elif mv.checkpoint_sha256 != info.checkpoint_sha256:
            raise RuntimeError(f"model {info.name} changed on disk (sha256 mismatch) - register it under a new name")
        else:
            changed = False
            if run_dir and not mv.run_dir:
                mv.run_dir = str(run_dir); changed = True
            if mv.metrics != info.metrics:  # keep the stored metrics in sync with the evaluation files
                mv.metrics = info.metrics; mv.settings = info.settings; changed = True
            if changed:
                db.commit()
        return mv.id


def active_run_dir(sm, settings):
    """The model to load: the active version in the registry, else the configured default run."""
    from pathlib import Path
    with sm() as db:
        mv = db.scalar(select(ModelVersion).where(ModelVersion.lifecycle == "active", ModelVersion.feature == "feature1")
                       .order_by(ModelVersion.activated_at.desc().nulls_last(), ModelVersion.id.desc()))
        if mv and mv.run_dir and (Path(mv.run_dir) / "best.pt").exists():
            return Path(mv.run_dir)
    return settings.model_run


def create_app(settings: Settings | None = None, detector=None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        settings.media_dir.mkdir(parents=True, exist_ok=True); settings.crop_dir.mkdir(parents=True, exist_ok=True)
        engine = make_engine(settings.db_url); Base.metadata.create_all(engine); migrate(engine)
        app.state.sessionmaker = make_sessionmaker(engine)
        if not hasattr(app.state, "detector_factory"):
            def factory(run_dir):
                from .inference import TorchFlowerDetector
                return TorchFlowerDetector(run_dir, settings.ml_dir)
            app.state.detector_factory = factory
        app.state.jobs = JobManager(app.state.sessionmaker, settings, getattr(app.state, "retrain_runner", subprocess_runner))
        det, run_dir = detector, None
        if det is None and settings.load_model:
            run_dir = active_run_dir(app.state.sessionmaker, settings)
            try:
                det = app.state.detector_factory(run_dir)
            except Exception:
                log.exception("model could not be loaded - analysis endpoints will return 503")
        app.state.detector = det; app.state.worker = None
        if not hasattr(app.state, "sex_classifier"):
            app.state.sex_classifier = None
            if settings.load_model and (settings.sex_model_run / "best_sex.pt").exists():
                try:
                    from .inference import SexClassifier
                    app.state.sex_classifier = SexClassifier(settings.sex_model_run, settings.ml_dir)
                except Exception:
                    log.exception("male/female classifier could not be loaded - sex endpoints will return 503")
        if det is not None:
            from .worker import Worker
            app.state.worker = Worker(app.state.sessionmaker, settings, det,
                                      register_model(app.state.sessionmaker, det.info, run_dir or getattr(det, "run_dir", None)))
            app.state.worker.sex_classifier_getter = lambda: getattr(app.state, "sex_classifier", None)
            if not getattr(app.state, "manual_worker", False):
                app.state.worker.start()
        yield
        if app.state.worker and app.state.worker.thread.is_alive():
            app.state.worker.stop()
        engine.dispose()

    app = FastAPI(title="Oil Palm Plantation Intelligence API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(core.router); app.include_router(feature1.router); app.include_router(census.router)
    app.include_router(models_api.router); app.include_router(conditions.router); app.include_router(reports.router)
    app.include_router(feature2.router); app.include_router(feature3.router); app.include_router(feature4.router)
    if settings.enable_module_5:
        app.include_router(feature5.router)
    app.include_router(executive.router); app.include_router(roles.router)
    app.include_router(yield_prediction.router)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "internal error - see server log"})

    if (settings.frontend_dir / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=settings.frontend_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            # client-side routes (e.g. /pollination/observations/12) all load the single-page app
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "not found"})
            return FileResponse(settings.frontend_dir / "index.html", headers={"Cache-Control": "no-cache"})
    else:
        log.warning("frontend build not found at %s - run `npm run build` in app/web", settings.frontend_dir)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
