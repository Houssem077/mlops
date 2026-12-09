from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import update
from orm_models import Model, ModelVersion, Metric, Alert


class MonitorRepository:

    # ── Models ────────────────────────────────────────────────

    def create_model(self, db: Session, name: str, description: Optional[str]) -> Model:
        model = Model(name=name, description=description)
        db.add(model)
        db.commit()
        db.refresh(model)
        return model

    def get_model_by_id(self, db: Session, model_id: int) -> Optional[Model]:
        return db.query(Model).filter(Model.id == model_id).first()

    def get_all_models(self, db: Session) -> List[Model]:
        return db.query(Model).all()

    # ── Model Versions ────────────────────────────────────────

    def create_version(self, db: Session, model_id: int, version: str,
                       is_active: bool) -> ModelVersion:
        mv = ModelVersion(model_id=model_id, version=version, is_active=is_active)
        db.add(mv)
        db.commit()
        db.refresh(mv)
        return mv

    def get_version_by_id(self, db: Session, version_id: int) -> Optional[ModelVersion]:
        return db.query(ModelVersion).filter(ModelVersion.id == version_id).first()

    def get_active_version(self, db: Session, model_id: int) -> Optional[ModelVersion]:
        return (
            db.query(ModelVersion)
            .filter(
                ModelVersion.model_id == model_id,
                ModelVersion.is_active.is_(True)        # ← is_(True) au lieu de == True
            )
            .order_by(ModelVersion.created_at.desc())
            .first()
        )

    # ── Metrics ───────────────────────────────────────────────

    def save_metric(self, db: Session, data: dict) -> Metric:
        metric = Metric(**data)
        db.add(metric)
        db.commit()
        db.refresh(metric)
        return metric

    def get_latest_metric(self, db: Session, version_id: int) -> Optional[Metric]:
        return (
            db.query(Metric)
            .filter(Metric.model_version_id == version_id)
            .order_by(Metric.recorded_at.desc())
            .first()
        )

    def get_metrics_history(self, db: Session, version_id: int,
                            limit: int = 50) -> List[Metric]:
        return (
            db.query(Metric)
            .filter(Metric.model_version_id == version_id)
            .order_by(Metric.recorded_at.desc())
            .limit(limit)
            .all()
        )

    # ── Alerts ────────────────────────────────────────────────

    def save_alert(self, db: Session, data: dict) -> Alert:
        alert = Alert(**data)
        db.add(alert)
        db.commit()
        db.refresh(alert)
        return alert

    def get_all_alerts(self, db: Session,
                       resolved: Optional[bool] = None) -> List[Alert]:
        query = db.query(Alert)
        if resolved is not None:
            query = query.filter(Alert.resolved.is_(resolved))   # ← is_(resolved)
        return query.order_by(Alert.created_at.desc()).all()

    def count_open_alerts(self, db: Session, version_id: int) -> int:
        return (
            db.query(Alert)
            .filter(
                Alert.model_version_id == version_id,
                Alert.resolved.is_(False)                        # ← is_(False)
            )
            .count()
        )

    def resolve_alert(self, db: Session, alert_id: int) -> Optional[Alert]:
        # ← update() SQL au lieu d'assigner directement sur l'objet
        db.execute(
            update(Alert)
            .where(Alert.id == alert_id)
            .values(resolved=True)
        )
        db.commit()
        return db.query(Alert).filter(Alert.id == alert_id).first()