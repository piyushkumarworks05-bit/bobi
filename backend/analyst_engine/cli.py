import argparse
import json
import sys
from pathlib import Path

from .errors import EngineError
from .ingestion import ImportOptions
from .review import ReviewEngine as Engine


def _accounts(args):
    import getpass
    import os

    from .accounts import AccountStore

    store = AccountStore(args.data_dir)
    try:
        if args.command == "list-users":
            print(json.dumps(store.list_users(), indent=2))
        elif args.command == "delete-user":
            store.delete_user(args.username, purge=args.purge)
            print("Deleted account" + (" and its data." if args.purge else "; its data was kept."))
        else:
            password = os.getenv("ANALYST_NEW_PASSWORD") or getpass.getpass("Password: ")
            if args.command == "create-user":
                print(json.dumps(store.create_user(args.username, password), indent=2))
            else:
                store.set_password(args.username, password)
                print("Password updated; existing sessions ended.")
    except EngineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        store.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review-first analyst engine, modules 1–3")
    parser.add_argument("--data-dir", default="data", help="Persistent local data directory")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Start the local review UI and API")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument(
        "--host",
        default="127.0.0.1",
        help="Loopback only unless --require-login is set (then any interface; use HTTPS in front)",
    )
    serve.add_argument(
        "--require-login",
        action="store_true",
        help="Require an account; each user gets a private data directory under users/",
    )
    for name, helptext in (
        ("create-user", "Create an account (password from ANALYST_NEW_PASSWORD or a prompt)"),
        ("set-password", "Replace an account's password and end its sessions"),
        ("delete-user", "Delete an account; add --purge to erase its data"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("username")
        if name == "delete-user":
            p.add_argument("--purge", action="store_true")
    sub.add_parser("list-users", help="List accounts")
    sub.add_parser("run-watches", help="Refresh every watched link that is due (run from cron, e.g. hourly)")
    p = sub.add_parser("backup", help="Write a verified backup of the data folder (server stopped)")
    p.add_argument("--out", required=True, help="Backup file to write, e.g. backup.tar.gz")
    p = sub.add_parser("restore-backup", help="Restore a backup into the data folder")
    p.add_argument("archive")
    p.add_argument("--force", action="store_true", help="Move a non-empty data folder aside first")
    serve.add_argument("--strictPort", action="store_true", help=argparse.SUPPRESS)
    imp = sub.add_parser("ingest")
    imp.add_argument("path")
    imp.add_argument("--header", choices=["yes", "no"])
    imp.add_argument("--header-row", type=int, default=1)
    imp.add_argument("--encoding")
    imp.add_argument("--delimiter")
    imp.add_argument("--record-path", default="")
    sub.add_parser("list")
    for cmd in ("profile", "rows", "audit"):
        p = sub.add_parser(cmd)
        p.add_argument("dataset")
        if cmd in ("profile", "rows"):
            p.add_argument("--version")
    p = sub.add_parser("preview")
    p.add_argument("dataset")
    p.add_argument("--base-version", required=True)
    p.add_argument("--steps", required=True, help="Path to a JSON array of transformation steps")
    p = sub.add_parser("decide")
    p.add_argument("proposal")
    p.add_argument("--decision", required=True, choices=["apply", "reject", "pending_senior"])
    p.add_argument("--actor", required=True)
    p.add_argument("--confirm", action="store_true")
    p = sub.add_parser("restore")
    p.add_argument("dataset")
    p.add_argument("--target-version", required=True)
    p.add_argument("--base-version", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    if args.command in ("create-user", "set-password", "delete-user", "list-users"):
        return _accounts(args)
    if args.command == "run-watches":
        from . import watch
        from .api import _open_engine

        engine = _open_engine(args.data_dir)
        print(json.dumps(watch.run_due(engine), indent=2))
        return
    if args.command in ("backup", "restore-backup"):
        from . import ops

        try:
            if args.command == "backup":
                print(json.dumps(ops.backup(args.data_dir, args.out), indent=2))
            else:
                print(json.dumps(ops.restore_backup(args.archive, args.data_dir, args.force), indent=2))
        except EngineError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        return
    if args.command == "serve":
        import uvicorn
        from .api import create_app

        loopback = args.host in ("127.0.0.1", "localhost", "::1")
        if not loopback and not args.require_login:
            parser.error("--host other than loopback requires --require-login")
        if not loopback:
            print(
                "WARNING: serving beyond this machine. Put an HTTPS reverse proxy in front, "
                "set ANALYST_ALLOWED_HOSTS and ANALYST_COOKIE_SECURE=1.",
                file=sys.stderr,
            )
        uvicorn.run(
            create_app(args.data_dir, require_login=args.require_login or None),
            host=args.host,
            port=args.port,
        )
        return
    engine = Engine(args.data_dir)
    try:
        if args.command == "ingest":
            path = Path(args.path)
            result = engine.ingest(
                path.read_bytes(),
                path.name,
                ImportOptions(
                    header=None if args.header is None else args.header == "yes",
                    header_row=args.header_row,
                    encoding=args.encoding,
                    delimiter=args.delimiter,
                    record_path=args.record_path,
                ),
            )
        elif args.command == "list":
            result = engine.list_datasets()
        elif args.command == "profile":
            result = engine.report(args.dataset, args.version)
        elif args.command == "rows":
            result = engine.rows(args.dataset, args.version)
        elif args.command == "audit":
            result = engine.history(args.dataset)
        elif args.command == "preview":
            result = engine.propose(
                args.dataset, args.base_version, json.loads(Path(args.steps).read_text())
            )
        elif args.command == "decide":
            result = engine.decide(args.proposal, args.decision, args.actor, confirmed=args.confirm)
        else:
            result = engine.restore(
                args.dataset,
                args.target_version,
                args.base_version,
                args.actor,
                args.reason,
                confirmed=args.confirm,
            )
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except EngineError as exc:
        print(json.dumps({"error": str(exc), "details": exc.details}), file=sys.stderr)
        return 2
    finally:
        engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
