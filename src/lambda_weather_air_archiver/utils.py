from __future__ import annotations

import logging
from pathlib import Path

import boto3
import botocore
import httpx
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from lambda_weather_air_archiver.config import RETRYABLE_STATUS, S3_REGION
from lambda_weather_air_archiver.models import (
    GiosSnapshot,
    ImgwSnapshot,
    OpenMeteoSnapshot,
)

logger = logging.getLogger(__name__)

def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_STATUS
    else:
        return isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError))
    
Snapshot = ImgwSnapshot | GiosSnapshot | OpenMeteoSnapshot

def snapshot_key(data: Snapshot) -> str:
    ts = data.fetched_at
    return f"bronze/{data.source}/date={ts:%Y-%m-%d}/{ts:%H-%M-%S}.json"

def save_to_s3(data: Snapshot, bucket: str) -> None:
    key = snapshot_key(data)
    s3 = boto3.resource("s3", region_name=S3_REGION)
    try:
        s3.Bucket(bucket).put_object(Key=key, Body=data.model_dump_json(indent=2))
    except (botocore.exceptions.ClientError, botocore.exceptions.BotoCoreError) as e:
        logger.error("Uploading json to aws s3 %s failed: %r", key, e)
        raise
    logger.info("Saved s3://%s/%s", bucket, key)

def save_to_local(data: Snapshot, root: Path) -> None:
    filepath = root / snapshot_key(data)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    filepath.write_text(data.model_dump_json(indent=2), encoding="utf-8")
    logger.info("Saved %s", filepath)

@retry(
    wait=wait_exponential_jitter(initial=1, max=10), 
    stop=stop_after_attempt(5), 
    retry=retry_if_exception(_is_retryable), 
    reraise=True,
    before_sleep=before_sleep_log(logger, logging.WARNING)) # type: ignore[arg-type]
def get_with_retry(client: httpx.Client, url:str, params=None) -> httpx.Response:
    response = client.get(url, params=params)
    response.raise_for_status()
    return response

def get_with_error_handling(client: httpx.Client, url:str, params=None) -> httpx.Response | None:
    try:
        response = get_with_retry(client=client, url=url, params=params)
    except httpx.HTTPStatusError as e:
        logger.error("HTTP %s for %s: %s", e.response.status_code, url, e.response.text[:100])
        return None
    except httpx.RequestError as e:
        logger.error("Request to %s failed: %r", url, e)
        return None
    
    return response 