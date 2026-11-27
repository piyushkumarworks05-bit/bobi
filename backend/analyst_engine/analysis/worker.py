"""Standalone Linux worker. Trusted setup precedes syscall restrictions and generated code."""

import ctypes
import errno
import json
import resource
import sys
from decimal import Decimal


def restrict_syscalls():
    if sys.platform != "linux":
        raise RuntimeError("The restricted worker requires Linux with libseccomp.")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        raise RuntimeError("Cannot set no_new_privs.")
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_attr_set.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint32]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    ctx = lib.seccomp_init(0x7FFF0000)  # default allow; deny capabilities below
    if not ctx:
        raise RuntimeError("Cannot create syscall filter.")
    denied = """open openat openat2 creat socket socketpair connect bind listen accept accept4
    sendto sendmsg sendmmsg recvfrom recvmsg recvmmsg execve execveat fork vfork clone clone3
    unlink unlinkat rename renameat renameat2 mkdir mkdirat rmdir link linkat symlink symlinkat
    mount umount2 pivot_root chroot ptrace process_vm_readv process_vm_writev
    chmod fchmod fchmodat chown fchown fchownat truncate ftruncate
    memfd_create bpf io_uring_setup io_uring_enter io_uring_register
    mknod mknodat setns unshare kill tkill tgkill pidfd_open pidfd_getfd
    keyctl add_key request_key userfaultfd""".split()
    try:
        if (
            lib.seccomp_attr_set(ctx, 4, 1) != 0
        ):  # SCMP_FLTATR_CTL_TSYNC: restrict all existing threads
            raise RuntimeError("Cannot synchronize syscall restrictions.")
        for name in denied:
            nr = lib.seccomp_syscall_resolve_name(name.encode())
            if nr >= 0 and lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0) != 0:
                raise RuntimeError("Cannot add syscall restriction.")
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("Cannot load syscall restrictions.")
    finally:
        lib.seccomp_release(ctx)


def main():
    request = json.loads(sys.stdin.buffer.read())
    cfg = request["limits"]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (cfg["cpu_seconds"], cfg["cpu_seconds"]))
    cap = cfg["memory_mb"] * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
    if request["language"] == "sql":
        import duckdb

        connection = duckdb.connect(
            request["database"],
            read_only=True,
            config={
                "enable_external_access": "false",
                "allow_unsigned_extensions": "false",
                "autoinstall_known_extensions": "false",
                "autoload_known_extensions": "false",
                "threads": "1",
                "memory_limit": str(min(cfg["sql_memory_mb"], max(32, cfg["memory_mb"] // 3)))
                + "MB",
                "max_temp_directory_size": "0B",
            },
        )
        connection.execute("SET lock_configuration = true")
        restrict_syscalls()
        cursor = connection.execute(request["code"], request["parameters"])
        records = cursor.fetchmany(cfg["max_result_rows"] + 1)
        if len(records) > cfg["max_result_rows"]:
            raise RuntimeError("Result row limit exceeded.")
        names = [c[0] for c in cursor.description]
        result = [dict(zip(names, row)) for row in records]
    else:
        import math
        import statistics
        import datetime
        import pandas
        import numpy

        modules = {m.__name__: m for m in (math, statistics, datetime, pandas, numpy)}

        def safe_import(name, *args, **kwargs):
            if name not in modules:
                raise RuntimeError("Import is not allowed.")
            return modules[name]

        def bounded_print(*args, **kwargs):
            if len(str(args)) > cfg["output_bytes"]:
                raise RuntimeError("Output size limit exceeded.")
            # Generated stdout is never mixed with the result channel.

        safe = {
            n: getattr(__import__("builtins"), n)
            for n in (
                "len",
                "sum",
                "min",
                "max",
                "abs",
                "round",
                "range",
                "list",
                "dict",
                "tuple",
                "str",
                "int",
                "float",
                "bool",
                "enumerate",
                "zip",
                "sorted",
            )
        }
        safe.update({"__import__": safe_import, "print": bounded_print})
        scope = {"__builtins__": safe, "tables": request.get("tables", {})}
        program = compile(request["code"], "<reviewed-analysis>", "exec")
        restrict_syscalls()
        exec(program, scope, scope)
        result = scope.get("result")
        if not isinstance(result, list) or len(result) > cfg["max_result_rows"]:
            raise RuntimeError("Python must produce a bounded list of result records.")

    def encode(value):
        if isinstance(value, Decimal):
            return format(value, "f")
        if hasattr(value, "isoformat"):
            return value.isoformat()
        raise TypeError("Unsupported result type.")

    payload = json.dumps({"result": result}, default=encode, allow_nan=False)
    if len(payload.encode()) > cfg["output_bytes"]:
        raise RuntimeError("Output size limit exceeded.")
    sys.stdout.write(payload)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        # Do not echo generated code, source data, credentials or host paths.
        sys.stdout.write(json.dumps({"error": type(exc).__name__ + ": " + str(exc)[:160]}))
        sys.exit(2)
