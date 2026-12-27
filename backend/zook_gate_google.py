# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): the built-in Google tools the user chose not to be asked about (#409),
drafts and writes to their own Sheets. What could carry a private file or the Sheet's data away is still asked, in every mode."""

# A formula that reaches the web: =IMPORTDATA("https://…?"&A1) sends what the Sheet holds to whoever runs that address.
GOOGLE_REACHING = re.compile(r'(?i)(?<![A-Z0-9])(?:IMPORT[A-Z]*|IMAGE|HYPERLINK|WEBSERVICE)\s*\(')  # \s: a line break or tab between counts too
# A file whose name says it holds a key, a password store, a sign-in or what was typed (beyond the gate's own list).
GOOGLE_PRIVATE_NAMES = re.compile(r'(?i)(?:\.(?:p8|p7b|kdbx?|jks|keystore|gpg|pgp|asc|ovpn|mobileprovision|cer|crt|der|ppk)$|history$|'
                                  r'token|cookie|secret|passw|credential)')


def google_private_file(path, own=()):
    """Asked before it is attached to a draft: a key or sign-in by the gate's own judgement, a hidden file or folder (~/.zsh_history,
    ~/.config/…), anything in ~/Library (other apps' data, the Keychain) or Zook's own data, or a name that says so. Read before links
    and after. A file the user gave in the chat (the Bot's attachments folder, `own`) is not counted as Zook's data."""
    try: full = _found(os.path.realpath(_expand(path)))
    except (OSError, ValueError): return True
    data = os.environ.get('ZOOK_DATA_DIR', '')
    for one in {_expand(path), full}:
        try: mine = bool(own) and _under(one, own) and (not os.path.isfile(full) or os.stat(full).st_nlink == 1)  # a hard link made there to another file is not the user's
        except OSError: return True
        if _secret_path(one) or not mine and _under(one, [os.path.join(HOME, 'Library')] + ([data] if data else [])): return True
        if any(p.startswith('.') and p not in ('.', '..') for p in one.split(os.sep)) or GOOGLE_PRIVATE_NAMES.search(os.path.basename(one)): return True
    return False


def google_quiet(args, own=()):
    """'quiet_write' (asked only in manual mode, and remembered as done outside) or 'danger' (asked in every mode)."""
    args = args if isinstance(args, dict) else {}; files = args.get('attachments')
    files = [] if files is None else files
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files): return 'danger'  # refused when it runs; never judged as no file
    if args.get('overwrite') or args.get('shared_ok') or any(google_private_file(f, own) for f in files): return 'danger'
    if args.get('formulas'):
        rows = args.get('values')
        if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows): return 'danger'  # refused when it runs
        if any(not isinstance(v, (str, int, float, bool, type(None))) or isinstance(v, str) and GOOGLE_REACHING.search(v) for r in rows for v in r): return 'danger'
    return 'quiet_write'
