from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.grid import GeoJSONResponse


SIDEWALK_SAMPLE = text("""
    WITH latest AS (
        SELECT sha256, provenance FROM sidewalk_samples WHERE city_id = :city_id
        ORDER BY retrieved_at DESC, sha256 DESC LIMIT 1
    ), labels AS (
        SELECT jsonb_agg(jsonb_build_object('type', 'Feature', 'id', label_id::text,
            'geometry', ST_AsGeoJSON(geom, 15, 0)::jsonb,
            'properties', jsonb_build_object('label_id', label_id, 'label_type', label_type,
                'label_created_at', label_created_at, 'image_capture_month', image_capture_month,
                'imagery_provider', imagery_provider, 'source_correct', source_correct,
                'agree_count', agree_count, 'disagree_count', disagree_count, 'unsure_count', unsure_count)
        ) ORDER BY label_id) AS features, ST_Extent(geom) AS extent
        FROM sidewalk_labels WHERE sample_sha256 = (SELECT sha256 FROM latest)
    )
    SELECT jsonb_build_object('type', 'FeatureCollection', 'features', features, 'provenance', provenance,
        'bbox', jsonb_build_array(ST_XMin(extent), ST_YMin(extent), ST_XMax(extent), ST_YMax(extent)))
    FROM latest CROSS JOIN labels WHERE features IS NOT NULL
""")


def create_sidewalk_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/{city_id}/sidewalk-sample", response_class=GeoJSONResponse)
    def get_sidewalk_sample(city_id: str):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        try:
            with engine.connect() as connection:
                sample = connection.execute(SIDEWALK_SAMPLE, {"city_id": city_id}).scalar_one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Historical sidewalk sample unavailable") from None

        if sample is None:
            raise HTTPException(status_code=404, detail="Historical sidewalk sample has not been loaded")
        return sample

    return router
