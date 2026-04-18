from celery import Celery
import os

def make_celery(app_name):
    redis_url = os.environ.get('REDIS_URL', 'redis://redis:6379/0')
    celery = Celery(
        app_name,
        broker=redis_url,
        backend=redis_url
    )
    
    celery.conf.update(
        task_serializer='json',
        accept_content=['json'],
        result_serializer='json',
        timezone='UTC',
        enable_utc=True,
    )
    
    return celery

celery_app = make_celery('rentec_ami')
