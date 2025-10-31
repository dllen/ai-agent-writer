import argparse
import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from dotenv import load_dotenv
from .main import run_once
from .utils.logger import setup_logger


logger = setup_logger("scheduler")


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def start_scheduler(cfg_path: str):
    cfg = load_config(cfg_path)
    sch_cfg = cfg.get("scheduler", {})
    if not sch_cfg.get("enabled", False):
        logger.info("Scheduler disabled; running once.")
        run_once(cfg)
        return

    scheduler = BlockingScheduler()
    if sch_cfg.get("type") == "cron":
        cron_expr = sch_cfg.get("cron", "0 */2 * * *")
        fields = cron_expr.split()
        trigger = CronTrigger(minute=fields[0], hour=fields[1], day=fields[2], month=fields[3], day_of_week=fields[4])
    else:
        interval_minutes = int(sch_cfg.get("interval_minutes", 120))
        trigger = IntervalTrigger(minutes=interval_minutes)

    def job():
        try:
            run_once(cfg)
        except Exception as e:
            logger.error(f"Job failed: {e}")

    scheduler.add_job(job, trigger)
    logger.info("Scheduler started.")
    scheduler.start()


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config.yml")
    args = parser.parse_args()
    start_scheduler(args.config)


if __name__ == "__main__":
    main()