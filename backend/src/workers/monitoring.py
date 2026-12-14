"""Dedicated APScheduler worker for validated weather, PM2.5 and warning checks."""

import argparse
import logging
import os
from datetime import UTC, datetime
from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import text

from backend.src.db.engine import create_worker_engine
from backend.src.services.environment.current_pm25 import create_pm25_reader
from backend.src.services.environment.current_weather import create_weather_reader
from backend.src.services.forecasting.pollution import forecast_pollution

from backend.src.services.monitoring.checks import LOG, run_monitoring_checks

LOCK_ID = 42101716


def main():
    from backend.src.services.notifications.mail import deliver_account_mail
    from backend.src.config.accounts import account_mail_transport, validate_configuration
    from backend.src.config.settings import load_runtime_environment
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--check-config", action="store_true", help="Check settings without starting jobs.")
    args = parser.parse_args()
    if args.check_config:
        from scripts.check_config import main as check_config
        return check_config([])
    load_runtime_environment()
    validate_configuration()
    if not os.getenv("DATABASE_URL"):
        parser.exit(1, "Set DATABASE_URL or POSTGRES_PASSWORD before starting monitoring.\n")
    logging.basicConfig(level=logging.INFO)
    engine = create_worker_engine(os.environ["DATABASE_URL"])
    forecast_on = os.getenv("ENABLE_LOCAL_PM25_SAMPLE") == "1"
    read_pm25 = create_pm25_reader(os.getenv("OPENAQ_API_KEY", "") if forecast_on else "", verify_period=True)
    read_weather = create_weather_reader()
    with engine.connect() as lock:
        if not lock.execute(text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": LOCK_ID}).scalar_one():
            parser.exit(1, "The Chandigarh monitoring worker is already running.\n")
        if os.getenv("ACCOUNT_CRYPTO_KEY"):
            LOG.info("account_mail transport=%s", account_mail_transport())
        def run():
            return run_monitoring_checks(engine, read_pm25, read_weather, forecast_pollution if forecast_on else None)
        def account_mail():
            counts = deliver_account_mail(engine)
            if any(counts.values()):
                LOG.info("account_mail sent=%s retry=%s failed=%s", counts["sent"], counts["retry"], counts["failed"])
        try:
            if args.once:
                if os.getenv("ACCOUNT_CRYPTO_KEY"):
                    account_mail()
                if run():
                    parser.exit(1, "One or more monitoring checks failed.\n")
            else:
                scheduler = BlockingScheduler(timezone=UTC)
                scheduler.add_job(run, "interval", minutes=15, coalesce=True, max_instances=1,
                                  next_run_time=datetime.now(UTC), id="chandigarh-monitoring")
                if os.getenv("ACCOUNT_CRYPTO_KEY"):
                    scheduler.add_job(account_mail, "interval", seconds=30, coalesce=True,
                                      max_instances=1, next_run_time=datetime.now(UTC), id="account-mail")
                scheduler.start()
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": LOCK_ID})


if __name__ == "__main__":
    raise SystemExit(main())
