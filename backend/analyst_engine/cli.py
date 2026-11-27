import argparse
import json
import sys
from pathlib import Path

from .errors import EngineError
from .ingestion import ImportOptions
from .review import ReviewEngine as Engine


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review-first analyst engine, modules 1–3")
    parser.add_argument("--data-dir", default="data", help="Persistent local data directory")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Start the local review UI and API")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--host", choices=["127.0.0.1", "localhost", "::1"], default="127.0.0.1")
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
    if args.command == "serve":
        import uvicorn
        from .api import create_app

        uvicorn.run(create_app(args.data_dir), host=args.host, port=args.port)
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
