"""Copy the newest backup to a separate S3-compatible bucket and apply the same retention there.

Uses its own bucket and its own key (BACKUP_S3_*), never the photo bucket's credentials: a leaked photo key
must not be able to touch the backups, and a leaked backup key must not be able to read photos. The key
should be allowed to write and list but, with bucket versioning or object lock, not to destroy history.
Prints what it did; never prints a key."""

import os
import sys
import time
from pathlib import Path

import boto3
from botocore.config import Config

KEEP_DAYS = int(os.environ.get("BACKUP_RETENTION_DAYS", "30"))
MIN_KEEP = 7


def client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["BACKUP_S3_ENDPOINT"],
        aws_access_key_id=os.environ["BACKUP_S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["BACKUP_S3_SECRET_ACCESS_KEY"],
        config=Config(retries={"max_attempts": 5}, signature_version="s3v4"),
    )


def main(dump: str) -> int:
    bucket = os.environ["BACKUP_S3_BUCKET"]
    prefix = os.environ.get("BACKUP_S3_PREFIX", "eventlens-backups/")
    s3 = client()
    path = Path(dump)
    stamp = path.name.removeprefix("afm_").removesuffix(".dump")
    parts = [path, Path(f"{dump}.sha256"), path.parent / f"register_{stamp}.tar.gz"]
    for p in parts:
        if p.exists():
            s3.upload_file(str(p), bucket, prefix + p.name)
            print(f"uploaded {p.name} ({p.stat().st_size} bytes)")
    # the copy must be there and the right size
    head = s3.head_object(Bucket=bucket, Key=prefix + path.name)
    if head["ContentLength"] != path.stat().st_size:
        print("off-site copy has the wrong size", file=sys.stderr)
        return 1
    # retention on the far side
    objs = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        objs += page.get("Contents", [])
    dumps = sorted((o for o in objs if o["Key"].endswith(".dump")), key=lambda o: o["LastModified"], reverse=True)
    cutoff = time.time() - KEEP_DAYS * 86400
    for o in dumps[MIN_KEEP:]:
        if o["LastModified"].timestamp() < cutoff:
            base = o["Key"].removesuffix(".dump")
            s = base.rsplit("afm_", 1)[1]
            for k in (o["Key"], o["Key"] + ".sha256", f"{prefix}register_{s}.tar.gz"):
                s3.delete_object(Bucket=bucket, Key=k)
            print(f"pruned {o['Key']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
