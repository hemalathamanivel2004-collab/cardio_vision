"""SQLAlchemy instance and models."""
import json
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc)


class Patient(db.Model):
    __tablename__ = "patients"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    analyses = db.relationship(
        "AnalysisHistory", back_populates="patient",
        cascade="all, delete-orphan", order_by="AnalysisHistory.analysis_date.desc()",
    )

    def to_dict(self, with_counts=False):
        d = {
            "id": self.id, "patient_id": self.patient_id, "name": self.name,
            "age": self.age, "gender": self.gender,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if with_counts:
            d["analysis_count"] = len(self.analyses)
        return d


class AnalysisHistory(db.Model):
    __tablename__ = "analysis_history"

    id = db.Column(db.Integer, primary_key=True)
    # Consistent reference to patients.patient_id (the public patient code)
    patient_id = db.Column(
        db.String(32), db.ForeignKey("patients.patient_id", onupdate="CASCADE", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    analysis_date = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="processing")  # processing | completed | failed
    threshold = db.Column(db.Float, nullable=False, default=0.5)
    output_file = db.Column(db.String(255))
    error_message = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    # Supporting fields (measured from real input/output only)
    image_info = db.Column(db.Text)          # JSON: size, spacing, slices, intensity range
    result_stats = db.Column(db.Text)        # JSON: voxel counts computed from the model mask
    preview_file = db.Column(db.String(255))
    model_name = db.Column(db.String(120))

    patient = db.relationship("Patient", back_populates="analyses")

    @staticmethod
    def _load(s):
        try:
            return json.loads(s) if s else None
        except ValueError:
            return None

    def to_dict(self):
        return {
            "analysis_id": self.id, "patient_id": self.patient_id,
            "patient_name": self.patient.name if self.patient else None,
            "analysis_date": self.analysis_date.isoformat() if self.analysis_date else None,
            "status": self.status, "threshold": self.threshold,
            "output_file": self.output_file, "error_message": self.error_message,
            "image_info": self._load(self.image_info), "result_stats": self._load(self.result_stats),
            "has_preview": bool(self.preview_file), "model_name": self.model_name,
        }
