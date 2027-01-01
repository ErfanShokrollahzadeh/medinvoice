from config.celery import app
from .extraction.service import execute


@app.task(ignore_result=True, acks_late=True, reject_on_worker_lost=True, time_limit=60)
def extract_invoice(invoice_id, job_id):
    execute(invoice_id, job_id)
