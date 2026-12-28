"""Ready-to-run upload commands, so clients never write their own script.

Each command is silent, resumes from the stored offset and prints one line.
It needs curl only. Sandboxed Windows clients may have no working Python.
"""

import os

UPLOAD_PREFIX = "/upload/"
_INTERRUPTED = "INTERRUPTED: run the same command again"
_SILENT = (
    "ERROR: no answer from Kraken to this command. If get_capabilities still works, "
    "use prepare_image_transfer"
)
_CHANGED = "ERROR: file missing or size differs from byte_count"

# -q ignores user curl settings and -g keeps brackets in file names literal.
# A finished upload sends no body, which returns its result again. A lost
# connection is retried here, so an interruption costs the client no tokens.
# Only the offset query may use curl's own retry: a transfer needs a new offset.
_RETRY = "--retry 2 --retry-delay 1 --retry-all-errors"
_POWERSHELL = (
    "$f='<FILE>';$u='{url}';$c='-q','-gs','--noproxy','*','-H',"
    "'Authorization: Bearer {token}';$i=0;"
    "if((gi -LiteralPath $f -ea 0).Length -ne {size}){{'{changed}'}}else{{do{{$o='';"
    "if(\"$(curl.exe @c -I {retry} $u)\" -match 'upload-offset: (\\d+)'){{$o=$Matches[1]}};"
    "$d=if($o -and $o -ne {size}){{'-C',$o,'-T',$f}};"
    '$r="$(curl.exe @c -X PATCH @d -H "Upload-Offset: $o" $u)"}}'
    "while($o -and $r -notmatch '^[OEP]' -and ++$i -lt 5);"
    "if($r){{$r}}elseif($o){{'{interrupted}'}}else{{'{silent}'}}}}"
)
_POSIX = (
    "f='<FILE>';u='{url}';c(){{ curl -q -gs --noproxy '*' "
    "-H 'Authorization: Bearer {token}' \"$@\"; }};"
    'if [ "$(wc -c <"$f"|tr -d " ")" != {size} ];then echo \'{changed}\';else '
    "for i in 1 2 3 4 5;do "
    'o=$(c -I {retry} "$u"|tr -d "\\r"|sed -n "s/^upload-offset: //p");set --;'
    '[ -n "$o" ]&&[ "$o" != {size} ]&&set -- -C "$o" -T "$f";'
    'r=$(c -X PATCH "$@" -H "Upload-Offset: $o" "$u");'
    '[ -n "$o" ]||break;case "$r" in [OEP]*)break;;esac;done;'
    "[ -n \"$o\" ]&&m='{interrupted}'||m='{silent}';echo \"${{r:-$m}}\";fi"
)


def upload_command(
    port: int, key: str, token: str, size: int, *, windows: bool = os.name == "nt"
) -> dict[str, str]:
    """Kraken and its clients share a computer, so its shell is known here."""
    template = _POWERSHELL if windows else _POSIX
    return dict(
        shell="powershell" if windows else "sh",
        command=template.format(
            url=f"http://127.0.0.1:{port}{UPLOAD_PREFIX}{key}",
            token=token,
            size=size,
            retry=_RETRY,
            changed=_CHANGED,
            interrupted=_INTERRUPTED,
            silent=_SILENT,
        ),
    )
