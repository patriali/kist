from dataclasses import asdict

from ..context import Context
from ..errors import Exit, UsageError
from ..lock import single_instance
from ..proton import Proton
from ..restic import Restic
from ..sync import check_same_repository
from ..sync_run import open_manifest
from ..verify import verify_remote


def verify(context: Context) -> Exit:
    config = context.load_config()
    console = context.console
    text = context.options.get("sample", "0")
    if not text.isdigit():
        raise UsageError("--sample needs a number of files")
    with single_instance(context.state_dir):
        restic = Restic(config, context.env, console)
        console.note("checking the local repository")
        restic.stream(["check"])
        manifest = open_manifest(context, config)
        try:
            check_same_repository(restic.repository, manifest)
            found = verify_remote(
                Proton(config, context.env),
                restic.repository,
                manifest,
                console,
                int(text),
                repair=not context.dry_run,
            )
        finally:
            manifest.close()

    if console.json:
        console.data(asdict(found))
    else:
        for label, paths in (
            ("missing", found.missing),
            ("damaged", found.unrepaired),
            ("repaired", found.repaired),
        ):
            for path in paths:
                console.result(f"{label}: {path}")
        if not console.quiet:
            console.result(
                f"checked {found.checked} files, downloaded {found.sampled}: "
                f"{len(found.missing)} missing, {len(found.unrepaired)} damaged, "
                f"{len(found.repaired)} repaired"
            )
    if found.unrepaired:
        return Exit.FAILURE
    if found.missing:
        console.error("some files are not on Proton Drive; run 'sync'")
        return Exit.UPLOAD_INCOMPLETE
    return Exit.OK
