"""Windows stand-in for the Unix-only `pwd` module.

SearXNG's searx/valkeydb.py imports `pwd` only to log the user name when a Valkey connection
fails. Friday's SearXNG runs without Valkey, so this never matters; it just lets the import
succeed on Windows without patching SearXNG itself.
"""

import getpass
from collections import namedtuple

struct_passwd = namedtuple(
    "struct_passwd", "pw_name pw_passwd pw_uid pw_gid pw_gecos pw_dir pw_shell")


def getpwuid(uid: int) -> struct_passwd:
    return struct_passwd(getpass.getuser(), "x", uid, 0, "", "", "")
