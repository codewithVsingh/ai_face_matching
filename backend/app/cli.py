"""`afm` command line: model management and the Phase 1 index/search workflow.

    afm models download | verify
    afm detect  <image> [--save annotated.jpg]
    afm index   <folder> --out data/index/demo
    afm search  <selfie> --index data/index/demo [--threshold 0.363]
    afm storage cleanup --provider P [--apply] [--grace-hours 24] [--legacy-report]
    afm storage adopt-orphans --provider P [--org ID] [--event ID] [--apply]   (after a database restore)
    afm storage regenerate [--org ID] [--stale-recipe] [--apply]
    afm storage purge-trash --days N [--apply]
    afm storage migrate plan|run|status|cutover|rollback ...
    afm usage reconcile [--org ID]
    afm usage physical [--org ID]       what is stored, by category (live / trashed / exports / staging)
    afm queue stats
    afm register status|verify|reconcile|backfill|ack-missing   deletion/revocation register (D8)

The selfie is read, embedded in memory and never written anywhere.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
import time
from pathlib import Path

import cv2

from app.faces import registry
from app.faces.embedder import SFACE_ZOO_COSINE_THRESHOLD
from app.faces.engine import FaceEngine, SelfieRejected
from app.faces.imaging import ImageRejected, load_bgr
from app.faces.index import FaceIndex

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _cmd_models(args: argparse.Namespace) -> int:
    specs = [registry.DEFAULT_DETECTOR, registry.DEFAULT_EMBEDDER]
    if args.which == "download":
        specs = list(registry.ALL_MODELS.values()) if args.all else specs
        for spec in specs:
            path = registry.download(spec, force=args.force)
            print(
                f"ok  {spec.key:<15} {path.name}  sha256={spec.sha256[:12]}…  license={spec.license}"
            )
        return 0
    bad = 0
    for spec in registry.ALL_MODELS.values():
        try:
            registry.ensure_model(spec)
            print(f"ok       {spec.key}")
        except FileNotFoundError:
            print(f"missing  {spec.key}")
            bad += spec in specs
        except registry.ModelIntegrityError as exc:
            print(f"CORRUPT  {spec.key}: {exc}")
            bad += 1
    return 1 if bad else 0


def _cmd_detect(args: argparse.Namespace) -> int:
    engine = FaceEngine()
    img = load_bgr(args.image)
    t0 = time.perf_counter()
    results = engine.analyze(img, embed_low_quality=True)
    ms = (time.perf_counter() - t0) * 1000
    print(f"{args.image}: {img.shape[1]}x{img.shape[0]}  {len(results)} face(s)  {ms:.0f} ms")
    for i, r in enumerate(results):
        f, q = r.face, r.quality
        m = q.metrics
        print(
            f"  #{i} box=({f.x},{f.y},{f.w},{f.h}) score={f.score:.2f} "
            f"yaw={m['yaw_ratio']:.2f} sharp={m.get('sharpness', 0):.0f} "
            f"{'OK' if q.ok else 'REJECT: ' + ','.join(q.reasons)}"
        )
        if args.save:
            color = (0, 200, 0) if q.ok else (0, 0, 255)
            cv2.rectangle(
                img, (f.x, f.y), (f.x + f.w, f.y + f.h), color, max(2, img.shape[1] // 500)
            )
    if args.save:
        cv2.imwrite(args.save, img)
        print(f"annotated image -> {args.save}")
    return 0


def _cmd_index(args: argparse.Namespace) -> int:
    engine = FaceEngine()
    folder = Path(args.folder)
    photos = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
    index = FaceIndex(engine.model_keys, engine.embedder.spec.dim)
    stats = {"photos": 0, "faces_indexed": 0, "faces_skipped": 0, "no_face": 0, "rejected": 0}
    t0 = time.perf_counter()
    for p in photos:
        try:
            results = engine.analyze_path(p)
        except ImageRejected as exc:
            stats["rejected"] += 1
            print(f"  skip {p.name}: {exc}", file=sys.stderr)
            continue
        stats["photos"] += 1
        if not results:
            stats["no_face"] += 1
        for r in results:
            if r.embedding is None:
                stats["faces_skipped"] += 1
                continue
            f = r.face
            index.add(str(p.relative_to(folder)), (f.x, f.y, f.w, f.h), r.embedding)
            stats["faces_indexed"] += 1
    index.save(Path(args.out))
    secs = time.perf_counter() - t0
    rate = stats["photos"] / secs if secs else 0.0
    print(f"indexed {stats} in {secs:.1f}s ({rate:.2f} photos/s) -> {args.out}.npz/.json")
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    engine = FaceEngine()
    index = FaceIndex.load(Path(args.index))
    try:
        query = engine.embed_selfie(load_bgr(args.selfie))
    except SelfieRejected as exc:
        print(f"selfie rejected [{exc.reason}]: {exc}")
        return 2
    hits = index.search(query, engine.model_keys, args.threshold, args.top)
    print(f"{len(hits)} matching photo(s) at cosine >= {args.threshold}")
    for h in hits:
        print(f"  {h.score:.3f}  {h.photo}  face={h.face_box}")
    return 0


def _json(data: object) -> None:
    import json

    print(json.dumps(data, indent=2, default=str, sort_keys=True))


def _cmd_storage(args: argparse.Namespace) -> int:
    """Operator tools. Dry-run unless --apply; never prints signed URLs or credentials."""
    import uuid
    from datetime import timedelta

    from app import storageops
    from app.db import SessionLocal
    from app.storage import get_storage

    registry = get_storage()
    with SessionLocal() as db:
        if args.action == "cleanup":
            report = storageops.cleanup(
                db,
                registry,
                provider=args.provider,
                grace=timedelta(hours=args.grace_hours),
                apply=args.apply,
                legacy_report=args.legacy_report,
                org_id=uuid.UUID(args.org) if args.org else None,
            )
            _json(report.as_dict())
            return 0
        if args.action == "adopt-orphans":
            report = storageops.adopt_orphans(
                db,
                registry,
                provider=args.provider,
                grace=timedelta(hours=args.grace_hours),
                apply=args.apply,
                org_id=uuid.UUID(args.org) if args.org else None,
                event_id=uuid.UUID(args.event) if args.event else None,
            )
            _json(report.as_dict())
            return 0
        if args.action == "regenerate":
            _json(
                storageops.regenerate_derivatives(
                    db,
                    org_id=uuid.UUID(args.org) if args.org else None,
                    event_id=uuid.UUID(args.event) if args.event else None,
                    stale_recipe=args.stale_recipe,
                    apply=args.apply,
                )
            )
            return 0
        if args.action == "purge-trash":
            report = storageops.purge_trashed(
                db,
                registry,
                older_than=timedelta(days=args.days),
                apply=args.apply,
                org_id=uuid.UUID(args.org) if args.org else None,
            )
            _json(report)
            return 0
        if args.action == "manifest":
            manifest = storageops.export_manifest(
                db,
                org_id=uuid.UUID(args.org),
                event_id=uuid.UUID(args.event) if args.event else None,
                provider=args.provider,
                include_trashed=not args.exclude_trashed,
            )
            if args.out:
                Path(args.out).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
                _json(
                    {k: v for k, v in manifest.items() if k != "entries"} | {"written_to": args.out}
                )
            else:
                _json(manifest)
            return 0
        sub = args.migrate_action
        if sub == "plan":
            mig = storageops.plan_migration(
                db,
                registry,
                org_id=uuid.UUID(args.org),
                source=args.source,
                dest=args.dest,
                event_id=uuid.UUID(args.event) if args.event else None,
            )
            _json({"migration": str(mig.id), "objects": mig.object_count, "bytes": mig.byte_count})
            return 0
        mid = uuid.UUID(args.migration)
        if sub == "run":
            _json(storageops.run_migration(db, registry, mid, batch=args.batch))
        elif sub == "status":
            from sqlalchemy import func, select

            from app.models import StorageMigration, StorageMigrationItem

            mig = db.get(StorageMigration, mid)
            counts = dict(
                db.execute(
                    select(StorageMigrationItem.state, func.count())
                    .where(StorageMigrationItem.migration_id == mid)
                    .group_by(StorageMigrationItem.state)
                ).all()
            )
            _json({"state": mig.state if mig else None, "items": counts})
        elif sub == "cutover":
            _json({"switched": storageops.cutover(db, registry, mid)})
        elif sub == "rollback":
            _json({"restored": storageops.rollback(db, registry, mid)})
    return 0


def _cmd_usage(args: argparse.Namespace) -> int:
    import uuid

    from app import usage
    from app.db import SessionLocal

    with SessionLocal() as db:
        org = uuid.UUID(args.org) if args.org else None
        if args.action == "physical":
            _json(usage.physical(db, org))
            return 0
        findings = usage.reconcile(db, org)
        _json({"findings": findings, "ok": not findings})
        return 0 if not findings else 3


def _cmd_register(args: argparse.Namespace) -> int:
    """D8: the deletion/revocation register. `reconcile` is what to run after ANY restore."""
    from app import reconcile, register
    from app.db import SessionLocal
    from app.storage import get_storage

    with SessionLocal() as db:
        if args.action == "status":
            st = register.gate_state(db, fresh=True)
            _json(
                {
                    "guests_may_enter": st.open,
                    "reason": st.reason,
                    "pending": len(st.pending),
                    "invalid_files": st.invalid,
                    "missing_from_register": st.missing,
                }
            )
            return 0 if st.open else 3
        if args.action == "verify":
            valid, invalid = register.load()
            _json({"valid": len(valid), "invalid_files": invalid})
            return 0 if not invalid else 3
        if args.action == "reconcile":
            res = reconcile.reconcile(db, get_storage())
            res["guests_may_enter"] = register.gate_state(db, fresh=True).open
            _json(res)
            return 0 if res["failed"] == 0 and res["invalid"] == 0 else 3
        if args.action == "backfill":
            _json({"added": reconcile.backfill(db)})
            return 0
        if args.action == "ack-missing":
            if not args.yes:
                print(
                    "refusing: pass --yes to forget records the register has lost", file=sys.stderr
                )
                return 2
            _json({"forgotten": reconcile.acknowledge_missing(db)})
            return 0
    return 0


def _read_new_password(from_stdin: bool) -> str:
    """Never an argument: arguments stay in shell history and process lists. '' = not usable."""
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("New administrator password: ")
    return first if getpass.getpass("Type it again: ") == first else ""


def _cmd_messaging(args: argparse.Namespace) -> int:
    """22.3: make a web-push key, or take an address off the do-not-send list."""
    from app.messaging import push, suppression

    if args.action == "vapid":
        print("Put this line in .env.local and keep it secret; changing it ends every push subscription:")
        print(f"AFM_VAPID_PRIVATE_KEY={push.new_private_key()}")
        return 0
    if not args.channel or not args.address:
        print("unsuppress needs --channel and --address", file=sys.stderr)
        return 2
    from app.db import SessionLocal
    from app.messaging import addresses

    address = args.address if args.channel == "email" else addresses.normalize_phone(args.address)
    with SessionLocal() as db:
        removed = suppression.remove(db, args.channel, address or "")
        db.commit()
    print(f"removed {removed}")
    return 0


def _cmd_admin(args: argparse.Namespace) -> int:
    """Phase 22: who is a platform administrator. This is the ONLY way to grant or revoke the flag; it
    is never reachable through the API or the portal. An administrator sees counts and business facts
    about workspaces, never photos, faces or guests."""
    import uuid
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app import mailer
    from app.audit import audit
    from app.config import get_settings
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_password

    with SessionLocal() as db:
        if args.action == "list":
            rows = db.scalars(select(User).where(User.is_platform_admin.is_(True)).order_by(User.email))
            _json({"admins": [u.email for u in rows]})
            return 0
        if args.action == "create":
            email = mailer.valid_address(args.email)
            if not email:
                print("error: pass a valid --email address", file=sys.stderr)
                return 1
            password = _read_new_password(args.password_stdin)
            min_len = get_settings().min_password_length
            if len(password) < min_len:
                print(f"error: the password must be at least {min_len} characters and typed the same twice", file=sys.stderr)
                return 1
            if db.scalar(select(User).where(User.email == email)) is not None:
                print("error: an account with that e-mail address already exists", file=sys.stderr)
                return 1
            name = (args.name or "Platform Admin").strip() or "Platform Admin"
            user = User(
                id=uuid.uuid4(),
                email=email,
                password_hash=hash_password(password),
                display_name=name,
                is_active=True,
                account_type=None,
                email_verified_at=datetime.now(UTC),
                is_platform_admin=True,
            )
            db.add(user)
            db.flush()
            audit(
                db, "admin.created", actor=None,
                object_type="user", object_id=user.id, via="command_line",
            )
            db.commit()
            _json({"email": user.email, "display_name": user.display_name, "is_platform_admin": True})
            return 0
        email = (args.email or "").strip().lower()
        user = db.scalar(select(User).where(User.email == email)) if email else None
        if user is None:
            print("error: no account with that e-mail address", file=sys.stderr)
            return 1
        if args.action == "totp-reset":  # the phone and every recovery code were lost
            user.totp_secret_enc = user.totp_enabled_at = user.totp_last_step = None
            user.recovery_codes = []
            audit(db, "admin.totp_reset", actor=None, object_type="user", object_id=user.id, via="command_line")
            db.commit()
            _json({"email": user.email, "one_time_codes": False})
            return 0
        want = args.action == "grant"
        if user.is_platform_admin != want:
            user.is_platform_admin = want
            audit(
                db, "admin.granted" if want else "admin.revoked", actor=None,
                object_type="user", object_id=user.id, via="command_line",
            )
            db.commit()
        _json({"email": user.email, "is_platform_admin": user.is_platform_admin})
    return 0


def _cmd_queue(args: argparse.Namespace) -> int:
    from app import storageops
    from app.db import SessionLocal

    with SessionLocal() as db:
        _json(storageops.queue_stats(db))
    return 0


def _cmd_ops(args: argparse.Namespace) -> int:
    import logging

    from app import opscheck
    from app.db import SessionLocal

    if args.action == "watch":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
        return opscheck.watch(every_seconds=args.every, once=args.once)
    try:
        with SessionLocal() as db:
            rep = opscheck.report(opscheck.run(db))
    except Exception as exc:  # noqa: BLE001
        print(f"error: the check could not run ({type(exc).__name__})", file=sys.stderr)
        return 2
    _json(rep)
    return 1 if rep["state"] == "fail" else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="afm", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("models", help="download or verify pinned face models")
    m.add_argument("which", choices=["download", "verify"])
    m.add_argument("--all", action="store_true", help="also fetch alternative models")
    m.add_argument("--force", action="store_true")
    m.set_defaults(fn=_cmd_models)

    d = sub.add_parser("detect", help="show detected faces and quality for one image")
    d.add_argument("image")
    d.add_argument("--save", help="write an annotated copy here")
    d.set_defaults(fn=_cmd_detect)

    i = sub.add_parser("index", help="detect+embed every photo in a folder")
    i.add_argument("folder")
    i.add_argument("--out", required=True, help="index path prefix (writes .npz and .json)")
    i.set_defaults(fn=_cmd_index)

    s = sub.add_parser("search", help="find photos containing the person in a selfie")
    s.add_argument("selfie")
    s.add_argument("--index", required=True)
    s.add_argument("--threshold", type=float, default=SFACE_ZOO_COSINE_THRESHOLD)
    s.add_argument("--top", type=int, default=None)
    s.set_defaults(fn=_cmd_search)

    st = sub.add_parser("storage", help="storage operations: orphan cleanup and provider migration")
    st_sub = st.add_subparsers(dest="action", required=True)
    cl = st_sub.add_parser("cleanup", help="find (and with --apply remove) unreferenced objects")
    cl.add_argument("--provider", required=True)
    cl.add_argument("--apply", action="store_true", help="delete; without it nothing changes")
    cl.add_argument("--grace-hours", type=float, default=24.0)
    cl.add_argument("--org", help="limit the sweep to one workspace id")
    cl.add_argument(
        "--legacy-report",
        action="store_true",
        help="also report unreferenced legacy local files (never deleted)",
    )
    ad = st_sub.add_parser(
        "adopt-orphans",
        help="after a database restore: bring stored originals the database lost back (into the trash, hidden)",
    )
    ad.add_argument("--provider", required=True)
    ad.add_argument(
        "--apply", action="store_true", help="register them; without it nothing changes"
    )
    ad.add_argument("--grace-hours", type=float, default=24.0)
    ad.add_argument("--org", help="limit to one workspace id")
    ad.add_argument("--event", help="limit to one event id (needs --org)")
    rg = st_sub.add_parser(
        "regenerate",
        help="rebuild missing (or outdated) thumbnails and previews from the originals",
    )
    rg.add_argument("--org")
    rg.add_argument("--event")
    rg.add_argument(
        "--stale-recipe",
        action="store_true",
        help="also rebuild derivatives made with an older recipe",
    )
    rg.add_argument(
        "--apply", action="store_true", help="queue the work; without it nothing changes"
    )
    pt = st_sub.add_parser(
        "purge-trash", help="permanently delete photos trashed longer than --days (manual only)"
    )
    pt.add_argument("--days", type=float, required=True)
    pt.add_argument("--org")
    pt.add_argument("--apply", action="store_true", help="delete; without it nothing changes")
    mf = st_sub.add_parser(
        "manifest",
        help="export a private inventory (provider, key, bytes, SHA-256) for a workspace",
    )
    mf.add_argument("--org", required=True)
    mf.add_argument("--event")
    mf.add_argument("--provider")
    mf.add_argument("--exclude-trashed", action="store_true")
    mf.add_argument("--out", help="write the JSON here instead of printing it")
    mg = st_sub.add_parser("migrate", help="copy objects to another provider with verification")
    mg_sub = mg.add_subparsers(dest="migrate_action", required=True)
    mp = mg_sub.add_parser("plan")
    mp.add_argument("--org", required=True)
    mp.add_argument("--source", required=True)
    mp.add_argument("--dest", required=True)
    mp.add_argument("--event")
    for name in ("run", "status", "cutover", "rollback"):
        mx = mg_sub.add_parser(name)
        mx.add_argument("--migration", required=True)
        if name == "run":
            mx.add_argument("--batch", type=int, default=100)
    st.set_defaults(fn=_cmd_storage)

    us = sub.add_parser("usage", help="storage usage checks")
    us.add_argument("action", choices=["reconcile", "physical"])
    us.add_argument("--org")
    us.set_defaults(fn=_cmd_usage)

    rg_ = sub.add_parser("register", help="deletion/revocation register (backup reconciliation)")
    rg_.add_argument("action", choices=["status", "verify", "reconcile", "backfill", "ack-missing"])
    rg_.add_argument("--yes", action="store_true")
    rg_.set_defaults(fn=_cmd_register)

    ad_ = sub.add_parser("admin", help="platform administrators (command line only)")
    ad_.add_argument("action", choices=["grant", "revoke", "list", "create", "totp-reset"])
    ad_.add_argument("--email")
    ad_.add_argument("--name")
    ad_.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    ad_.set_defaults(fn=_cmd_admin)

    ms = sub.add_parser("messaging", help="push key and the do-not-send list")
    ms.add_argument("action", choices=["vapid", "unsuppress"])
    ms.add_argument("--channel", choices=["email", "sms", "whatsapp"])
    ms.add_argument("--address")
    ms.set_defaults(fn=_cmd_messaging)

    q = sub.add_parser("queue", help="processing queue statistics")
    q.add_argument("action", choices=["stats"])
    q.set_defaults(fn=_cmd_queue)

    o = sub.add_parser("ops", help="health check (check) and alerting loop (watch)")
    o.add_argument("action", choices=["check", "watch"])
    o.add_argument("--every", type=int, default=300, help="watch: seconds between checks")
    o.add_argument("--once", action="store_true", help="watch: run once and exit")
    o.set_defaults(fn=_cmd_ops)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except (FileNotFoundError, ImageRejected, registry.ModelIntegrityError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
