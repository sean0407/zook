# -*- coding: utf-8 -*-
"""The words zook_gate.py reads a command by: which programs, options and paths are at a safety boundary. Plain data, loaded by
zook_gate.py from the file next to it (so the gate itself stays readable); kept apart only for size."""
import os, pwd, re

HOME = os.path.expanduser('~')
# #418: an extra Antigravity account runs agy, and so this check, with HOME set to the account's folder (agyhome.py). The user's own
# home folder, from the system's list of users, holds the keys too: both are checked, never only the one HOME names.
HOMES = sorted({HOME, pwd.getpwuid(os.getuid()).pw_dir})  # no entry for this user: the check does not load, and every hook's command refuses (exit 2)
# ---- what counts as a boundary
DELETE_COMMANDS = {'rm', 'rmdir', 'unlink', 'trash', 'srm', 'shred', 'grm', 'grmdir', 'gunlink', 'gshred', 'rimraf', 'del-cli'}
MAIL_COMMANDS = {'mail', 'mailx', 'sendmail', 'msmtp', 'mutt', 'neomutt', 'swaks'}
COPY_OUT = {'scp', 'sftp', 'rsync', 'ftp'}
CONNECT = {'ssh', 'nc', 'ncat', 'netcat', 'socat', 'telnet', 'mosh', 'lftp', 'smbclient', 'ssh-copy-id'}
SYSTEM_COMMANDS = {'sudo', 'su', 'doas', 'launchctl', 'systemsetup', 'networksetup', 'pmset', 'nvram', 'csrutil', 'spctl', 'softwareupdate',
                   'installer', 'kextload', 'kextunload', 'scutil', 'dscl', 'chsh', 'crontab', 'diskutil', 'tmutil', 'fdesetup', 'profiles'}
INSTALLERS = {'brew': {'install', 'uninstall', 'remove', 'rm', 'reinstall', 'upgrade', 'tap', 'untap', 'link', 'unlink', 'services', 'autoremove', 'cleanup', 'update', 'pin', 'unpin'},
              'port': {'install', 'uninstall', 'upgrade', 'selfupdate'}, 'mas': {'install', 'uninstall', 'upgrade'},
              'gem': {'install', 'uninstall', 'update'}, 'cargo': {'install', 'uninstall'}, 'pipx': {'install', 'uninstall', 'upgrade', 'reinstall', 'inject'},
              'pip': {'install', 'uninstall', 'download'}, 'pip3': {'install', 'uninstall', 'download'}, 'conda': {'install', 'remove', 'update', 'create'},
              'go': {'install'}}
NODE_INSTALLERS = {'npm', 'pnpm', 'yarn', 'bun'}
SECRET_DIRS = [os.path.join(h, p) for h in HOMES for p in ('.ssh', '.aws', '.config/gh', '.gnupg', 'Library/Keychains', '.docker', '.kube', '.netrc', '.config/gcloud', '.git-credentials', '.npmrc', '.pypirc')] + ['/Library/Keychains']
# The sign-ins of the CLIs Zook runs (providers.py) and Zook's own extra accounts: reading them is reading a password.
CREDENTIALS = [os.path.join(h, p) for h in HOMES for p in ('.codex/auth.json', '.gemini/oauth_creds.json', '.gemini/google_accounts.json', '.claude/.credentials.json',
                                               '.grok', '.config/cursor', '.cursor/cli-config.json', '.cursor/auth.json', '.config/anthropic', '.antigravity/auth', 'Library/Cookies')]
CREDENTIAL_NAMES = re.compile(r'(?i)^(?:\.env(?:\..*)?|\.netrc|\.pgpass|\.npmrc|\.pypirc|\.git-credentials|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|.*\.(?:pem|p12|pfx|key|keychain|keychain-db)|'
                              r'credentials(?:\.json|\.toml)?|rclone\.conf|cookies\.binarycookies|login data(?: for account)?|\.credentials\.json|oauth_creds\.json|auth\.json|client_secret.*\.json|service[-_]account.*\.json)$')
SYSTEM_DIRS = ('/System', '/Library', '/usr', '/bin', '/sbin', '/etc', '/private', '/Applications', '/opt', '/var') + tuple(os.path.join(h, 'Library/LaunchAgents') for h in HOMES)
TEMP_DIRS = ['/tmp', '/private/tmp', '/var/folders', '/private/var/folders']
# The folders a CLI loads hooks, settings, Skills and plugins from, wherever they are (the home folder or a Bot's workspace).
CLI_FOLDERS = {'.claude', '.cursor', '.codex', '.grok', '.gemini', '.antigravity', 'cursor-config', '.agents', '.agent', '_agents', '_agent'}  # the last four: Antigravity's (#390)
WRAPPERS = {'env', 'nohup', 'time', 'command', 'builtin', 'exec', 'nice', 'caffeinate', 'timeout', 'xargs', 'stdbuf', 'arch', 'noglob', 'nocorrect', 'busybox', 'parallel'}
WRAPPER_VALUED = {'env': {'-u', '-P', '-C'}, 'nice': {'-n'}, 'timeout': {'-s', '-k', '--signal', '--kill-after'}, 'caffeinate': {'-t', '-w'},
                  'xargs': {'-I', '-J', '-L', '-n', '-P', '-R', '-S', '-s', '-E', '-d', '-a', '--arg-file', '--delimiter', '--max-args', '--max-procs'},  # --eof, --replace: a value only with =
                  'stdbuf': {'-i', '-o', '-e'}, 'time': {'-o', '-f'}, 'exec': {'-a'},
                  'parallel': {'-j', '--jobs', '-S', '--sshlogin', '-a', '--arg-file', '--colsep', '-d', '--delimiter', '-n', '-N', '--timeout'}}
MORE_WRAPPERS = WRAPPERS | {'setsid', 'gtimeout', 'gtime', 'gnice', 'gnohup', 'genv', 'gstdbuf', 'unbuffer', 'ionice', 'chronic'}  # read past as well, besides main's reading (_start)
MORE_VALUED = dict(WRAPPER_VALUED, env={'-u', '-P', '-C', '--unset', '--chdir'}, genv={'-u', '-C', '--unset', '--chdir'}, gtimeout=WRAPPER_VALUED['timeout'], gnice={'-n'}, gstdbuf=WRAPPER_VALUED['stdbuf'],
                   ionice={'-c', '-n', '-p'})
SHELL_WORDS = {'if', 'then', 'else', 'elif', 'fi', 'do', 'done', 'while', 'until', '!', '{', '}', 'coproc'}  # what runs after them is a command too
SHELLS = {'sh', 'bash', 'zsh', 'dash', 'ksh', 'fish'}
INTERPRETERS = {'python', 'python3', 'python2', 'node', 'nodejs', 'perl', 'ruby', 'php', 'deno', 'bun', 'osascript', 'lua', 'Rscript', 'rscript', 'swift'}
INLINE_FLAGS = {'-c', '-e', '-E', '--eval', '-p', '--print', '-r'}
CURL_SEND = {'-d', '--data', '--data-raw', '--data-binary', '--data-urlencode', '--data-ascii', '-F', '--form', '--form-string', '-T', '--upload-file', '--json',
             '-K', '--config', '--mail-rcpt', '--mail-from'}
WGET_SEND = ('--post-data', '--post-file', '--method', '--body-data', '--body-file')
GH_ACTIONS = {'create', 'merge', 'comment', 'review', 'close', 'reopen', 'delete', 'edit', 'upload', 'publish', 'fork', 'transfer', 'archive', 'lock', 'ready', 'set', 'sync', 'deploy', 'run', 'cancel', 'rerun'}
GH_VALUED = {'-R', '--repo', '--hostname', '-b', '--body', '-t', '--title', '-F', '--body-file', '-B', '--base', '-H', '--head', '-a', '--assignee', '-l', '--label',
             '-m', '--milestone', '-p', '--project', '-r', '--reviewer', '-X', '--method', '-f', '--raw-field', '--field', '--input', '-q', '--jq', '--template',
             '--json', '-L', '--limit', '-s', '--state', '-A', '--author', '-S', '--search', '-o', '--output', '-e', '--env', '-n', '--notes', '-c'}
GIT_VALUED = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--super-prefix', '--config-env', '--exec-path', '--list-cmds', '--attr-source'}
GIT_FLAGS = {'-p', '--paginate', '-P', '--no-pager', '--bare', '--no-replace-objects', '--literal-pathspecs', '--glob-pathspecs', '--noglob-pathspecs',
             '--icase-pathspecs', '--no-optional-locks', '--html-path', '--man-path', '--info-path', '--version', '--help', '-v', '-h', '--no-lazy-fetch', '--no-advice'}
GREP_VALUED = {'-e', '-f', '-m', '-A', '-B', '-C', '--regexp', '--file', '--max-count', '--include', '--exclude', '--exclude-dir', '--context', '--after-context',
               '--before-context', '--label', '-g', '--glob', '-t', '--type', '-T', '--type-not', '-M', '--max-columns', '--max-depth', '-j', '--threads', '--iglob'}
# grep's own options that take a value (-d recurse searches the folder below): only for grep, where tree -d or tar -d mean something else.
GREP_ONLY_VALUED = GREP_VALUED | {'-d', '--directories', '-D', '--devices', '--exclude-from', '--binary-files'}
UGREP_VALUED = GREP_ONLY_VALUED | {'--include-from'}  # ugrep takes grep's options, and a file of globs to include
# ripgrep's own options that take a value: without them its value (rg --pre /bin/cat -e KEY) was read as the folder searched,
# so the current folder went unchecked. Not for grep, where -E, -r and -d mean something else.
RG_VALUED = GREP_VALUED | {'--pre', '--pre-glob', '--sort', '--sortr', '-d', '-E', '--encoding', '--ignore-file', '--type-add', '--type-clear',
                           '--path-separator', '-r', '--replace', '--max-filesize', '--dfa-size-limit', '--regex-size-limit', '--colors', '--color',
                           '--context-separator', '--field-context-separator', '--field-match-separator', '--engine', '--hostname-bin',
                           '--hyperlink-format', '--generate', '--maxdepth', '--max-depth', '-G', '--glob-not', '--max-bytes', '--in', '--in0'}
# Inline code (python -c, node -e, a here-document) that may delete, send, run commands or touch keys: it cannot be read reliably.
CODE_HINTS = re.compile(r'\b(?:os\.(?:remove|unlink|rmdir|removedirs|system|popen|exec\w*|spawn\w*|rename|replace)|shutil\.(?:rmtree|move)|subprocess|send2trash|'
                        r'unlink(?:Sync)?|rmSync|rename\w*\s*\(|File::Copy|fs\.promises|renameSync|moveItem|removeItem|File\.rename|FileUtils|rmdirSync|rm_rf|child_process|execSync|spawnSync|requests\.|httpx|urlopen|urllib|http\.client|smtplib|ftplib|'
                        r'paramiko|socket|fetch\s*\(|XMLHttpRequest|keyring|Keychain|system\s*\(|exec\s*\(|eval\s*\(|IO\.popen|File\.delete|Net::|LWP|'
                        r'do shell script|delete\b|trash\b|rm(?:dir)?(?:Sync)?\s*\(|remove_(?:file|dir)\w*|Remove-Item|FileManager|Deno\.(?:remove|run|Command)|Bun\.(?:spawn|\$)|truncate\w*\s*\()|\.ssh\b|\.aws\b|\.env\b|id_rsa|id_ed25519|password|passwd|`', re.I)
_LOSES = r'(?:remove|unlink|rmdir|removedirs|renames?|replace|move|rmtree|system|popen|exec\w*|spawn\w*)'
CODE_MORE = re.compile(r'\b(?:rmtree|from\s+(?:os|posix|shutil)\s+import\b[^\n;]*(?:\b%s\b|\*)|(?:os|posix|shutil)\s+as\s+(?P<short>\w+)\b(?=[\s\S]*(?:\b(?P=short)\.%s\b|getattr\s*\(\s*(?P=short)\b))|import\s+posix\b|__import__|'  # the same, brought in under its own name
                       r'io\.popen|passthru\s*\(|proc_open|popen\s*\(|system\s*[\'"]|qx\s*[{(/])|%%x[{(\[]' % (_LOSES, _LOSES), re.I)
CODE_NET = re.compile(r'\b(?:https?(?:[\'\"]\s*\)+)?\.(?:request|get)\s*\(|axios|nodemailer|net(?:[\'\"]\s*\))?\.(?:connect|createConnection|Socket)|tls(?:[\'\"]\s*\))?\.connect|dgram|WebSocket|sendBeacon|aiohttp|boto3?|pycurl|open_connection|create_connection|HTTPS?Connection|imaplib|poplib|telnetlib|xmlrpc|asyncssh|pysftp|'
                      r'googleapiclient|google\.cloud|open-uri|URI\.open|HTTP::Tiny|IO::Socket|TCPSocket|Faraday|HTTParty|RestClient|mail\s*\(\s*[\'"$]|curl_(?:exec|init)|fsockopen|stream_socket_client|file_get_contents\s*\(\s*[\'"](?:https?|ftp))|\.request\s*\(', re.I)  # network and mail
CODE_LOCAL = re.compile(r'(?:\bhttps?(?:[\'"]\s*\)+)?\.(?:get|request)|\baxios(?:\.\w+)?|\bWebSocket|\bHTTPConnection|\bcreate_connection|\bURI\.open|\bfile_get_contents)\s*\(\s*\(?\s*([\'"`])(?:(?:https?|wss?)://)?(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:/[^\'"`$\n]*)?\1\s*[,)]', re.I)  # a page on this Mac


GET_ONLY = re.compile(r'\bmethod[\'"]?\s*:\s*([\'"`])(?:GET|HEAD)\1', re.I)
NODE_REST = re.compile(r'\s*(?:(?:async\s+)?(?:function\b|\([^()]*\)\s*=>|\w+\s*=>)|\{(?:[^{}\[]|\{[^{}\[]*\})*\})')  # after the address: what is done with the answer, or settings in full
NODE_WRITES = re.compile(r'(?<!process\.stdout)(?<!process\.stderr)\.write\s*\(|\.end\s*\(\s*[^)\s]|\.pipe\s*\((?!\s*(?:process\.std|fs\.createWriteStream))|\bpipeline\s*\(|[\'"](?:write|end|pipe)[\'"]')


def _only_reads(found, code):
    """A call to a page on this Mac that CODE_LOCAL found is no sending: for Node's http and axios, only when it surely just reads
    (GET or HEAD, with nothing written to it); one that cannot be told is asked."""
    call = re.match(r'(axios|https?)(?:([\'"])\s*\)+)?(?:\.(\w+))?\s*\(', found.group(), re.I)
    if not call: return True  # Python, Ruby, PHP
    kind, brought, verb = call.group(1).lower(), call.group(2), (call.group(3) or '').lower()
    rest = code[found.end():]
    if found.group().endswith(',') and (not NODE_REST.match(rest) or '...' in NODE_REST.match(rest).group()): return False
    if re.search(r'\bmethod\b', GET_ONLY.sub(' ', code), re.I): return False
    if kind == 'axios': return verb in ('', 'get', 'head') and not re.search(r'\bdata[\'"]?\s*:', rest)
    return verb == 'get' or not brought and not NODE_WRITES.search(code)


def code_hints(code):
    """The program's text may delete, send out or reach keys: main's words for it, and more ways to write the same (a page on this Mac is no sending)."""
    if CODE_HINTS.search(code) or CODE_MORE.search(code): return True
    if not CODE_NET.search(code): return False
    left = CODE_LOCAL.sub(lambda m: ' ' if _only_reads(m, code) else m.group(), code); here = left != code
    return bool(CODE_NET.search(re.sub(r'\baxios\s*=\s*require\(\s*[\'"]axios[\'"]\s*\)|\bimport\s+(?:axios\s+from\s+[\'"]axios[\'"]|WebSocket\s+from\s+[\'"]ws[\'"])', ' ', left) if here else left))


CURL_PROXIES = {'-x', '--proxy', '--preproxy', '--socks4', '--socks4a', '--socks5', '--socks5-hostname'}  # what follows is a computer it goes through
CURL_VALUED = CURL_SEND | CURL_PROXIES | {'--url-query', '--aws-sigv4', '--proxy-header', '-H', '--header', '-o', '--output', '-u', '--user', '-A', '--user-agent', '-e', '--referer', '-X', '--request', '-b', '--cookie',
                           '-c', '--cookie-jar', '-w', '--write-out', '-m', '--max-time', '--connect-timeout', '-r', '--range', '-E', '--cert',
                           '--key', '--cacert', '-U', '--proxy-user', '--retry', '--limit-rate', '-z', '--time-cond', '--resolve', '--connect-to', '-D',
                           '--dump-header', '-C', '--continue-at', '-Y', '-y', '--speed-limit', '--speed-time', '--max-redirs', '--interface', '--oauth2-bearer'}

CURL_LETTERS = set('dFTKXHouAebcwxmrEUzDCYyPQt')  # curl's short options that take a value: the rest of the word, or the next one
# Programs that only start another one: their own options taking a value, and how many words (a file, a folder) come before the command;
# -1: the command is what follows a bare --. LAUNCH_SUBS: those that do it as a subcommand, and the options that may stand before it.
_ENVS = {'-e', '--env', '-p', '--python', '--with', '--from', '--extra', '--group', '--env-file', '--directory', '--project', '--package'}
LAUNCHERS = {'script': ({'-t', '-F'}, 1), 'xcrun': ({'--sdk', '-sdk', '--toolchain', '-toolchain'}, 0), 'lockf': ({'-t'}, 1), 'flock': ({'-w', '--timeout', '-E'}, 1),
             'sandbox-exec': ({'-f', '-n', '-p', '-D'}, 0), 'watch': ({'-n', '--interval'}, 0), 'gwatch': ({'-n', '--interval'}, 0), 'entr': (set(), 0),
             'npx': ({'-p', '--package', '-w', '--workspace', '--registry'}, 0), 'pnpx': ({'--package'}, 0), 'bunx': (set(), 0), 'uvx': (_ENVS, 0),
             'npm exec': ({'-p', '--package', '-w', '--workspace'}, 0), 'npm x': ({'-p', '--package', '-w', '--workspace'}, 0), 'pnpm exec': (set(), 0), 'pnpm dlx': ({'--package'}, 0),
             'yarn exec': (set(), 0), 'yarn dlx': ({'-p', '--package'}, 0), 'bun x': (set(), 0), 'uv run': (_ENVS, 0), 'pipx run': ({'--spec', '--python'}, 0),
             'poetry run': (set(), 0), 'pipenv run': (set(), 0), 'pdm run': ({'-p', '--project'}, 0), 'rye run': (set(), 0), 'hatch run': (set(), 0),
             'conda run': ({'-n', '-p', '--name', '--prefix', '--cwd'}, 0), 'mamba run': ({'-n', '-p', '--name', '--prefix', '--cwd'}, 0), 'bundle exec': ({'--gemfile'}, 0),
             'rbenv exec': (set(), 0), 'pyenv exec': (set(), 0), 'direnv exec': (set(), 1), 'mise exec': (set(), -1), 'mise x': (set(), -1), 'doppler run': (set(), -1),
             'op run': (set(), -1), 'zargs': (set(), -2), 'screen': ({'-S', '-c', '-t', '-s', '-h', '-p'}, 0)}
LAUNCH_SUBS = {'npm': {'--prefix', '-w', '--workspace', '-C'}, 'pnpm': {'-C', '--dir', '--filter', '-F'}, 'yarn': {'--cwd'}, 'bun': {'--cwd'}, 'uv': {'--directory', '--project', '--python', '-p'},
               'pipx': set(), 'poetry': {'-C', '-P', '--directory', '--project'}, 'pipenv': set(), 'pdm': {'-c', '--config'}, 'rye': set(), 'hatch': {'-e', '--env', '-p', '--project'},
               'conda': set(), 'mamba': set(), 'bundle': set(), 'rbenv': set(), 'pyenv': set(), 'direnv': set(), 'mise': {'-C', '--cd'}, 'doppler': {'-t', '--token'}, 'op': {'--account'}}
PACKAGE_RUNNERS = {'npx', 'pnpx', 'bunx', 'uvx', 'npm exec', 'npm x', 'pnpm dlx', 'yarn dlx', 'bun x', 'pipx run'}  # name@version is the program's name
# Programs that put the user's files or words out on the network: the subcommands that do (read from the first word that is no option).
UPLOADERS = {name: re.compile(r'(?:%s)(?: |$)' % words) for name, words in {
    'npm': 'publish|unpublish|deprecate|dist-tag add|owner (?:add|rm)', 'pnpm': 'publish|deploy', 'yarn': '(?:npm )?publish', 'bun': 'publish', 'cargo': 'publish|yank', 'gem': 'push|yank',
    'poetry': 'publish', 'uv': 'publish', 'hatch': 'publish', 'pdm': 'publish', 'flit': 'publish', 'twine': 'upload', 'pod': 'trunk push', 'mvn': '(?:.* )?deploy',
    'docker': '(?:image )?push|(?:compose|manifest) push', 'podman': 'push', 'docker-compose': 'push', 'skopeo': 'copy|sync', 'crane': 'push|copy', 'helm': 'push', 'vsce': 'publish', 'ovsx': 'publish',
    'aws': r's3api put-object|ses(?:v2)? send-\S+|sns publish|sqs send-\S+', 'gcloud': r'(?:.* )?deploy|builds submit|storage (?:cp|mv|rsync)', 'gsutil': '(?:cp|mv|rsync)',
    'az': r'(?:.* )?(?:upload|upload-batch|deploy|up)', 'azcopy': 'copy|sync|cp', 's3cmd': 'put|sync|cp|mv', 'mc': 'cp|mirror|mv', 'b2': r'(?:file )?(?:upload\S*|sync)', 'rclone': 'copy|copyto|sync|move|moveto|bisync|rcat',
    'vercel': r'$|deploy|promote|redeploy|rollback|\S*[./]\S*', 'netlify': 'deploy', 'ntl': 'deploy', 'wrangler': r'(?:pages )?(?:deploy|publish)|r2 object put|secret put|kv key put',
    'firebase': 'deploy|hosting:.*deploy', 'fly': 'deploy|launch', 'flyctl': 'deploy|launch', 'heroku': 'container:push|container:release', 'railway': 'up|deploy',
    'supabase': r'functions deploy|db push|secrets set|storage cp|config push', 'eas': 'submit|update|build', 'expo': 'publish', 'fastlane': r'(?:\w+ )?(?:deliver|pilot|supply|upload\S*|release|beta|deploy)', 'surge': '.*', 'gh-pages': '.*', 'cdk': 'deploy', 'sam': 'deploy', 'serverless': 'deploy', 'sls': 'deploy',
    'himalaya': r'(?:.* )?(?:send|reply|forward|write)', 'gam': r'(?:.* )?send\S*', 'croc': 'send', 'wormhole': 'send|tx', 'smtplib': '.*'}.items()}
UPLOAD_VALUED = {'--filter', '--prefix', '-w', '--workspace', '-C', '--cwd', '--dir', '--profile', '--region', '--project', '--config', '--context', '--host', '--token', '--account', '--scope', '--team', '--endpoint-url', '--registry', '-f', '--file'}
HTTP_CLIENTS = {'http', 'https', 'xh', 'xhs', 'curlie'}  # HTTPie and its kin: POST, or name=value and @file in the words
# What decides what a program's name runs, or what runs beside it, when the line sets it (NAME=value command, export NAME=value).
RUN_BY_NAME = {'BASH_ENV', 'ZDOTDIR', 'GIT_EDITOR', 'GIT_SEQUENCE_EDITOR', 'EDITOR', 'VISUAL', 'GIT_SSH', 'GIT_SSH_COMMAND', 'GIT_PAGER', 'PAGER', 'MANPAGER', 'LESSOPEN', 'GIT_EXTERNAL_DIFF',
               'GIT_ASKPASS', 'SSH_ASKPASS', 'DYLD_INSERT_LIBRARIES', 'NODE_OPTIONS', 'PERL5OPT', 'RUBYOPT', 'PROMPT_COMMAND', 'PS4'}
TOOL_HOMES = {'JAVA_HOME', 'GOPATH', 'GOROOT', 'GOBIN', 'NVM_DIR', 'NVM_BIN', 'ANDROID_HOME', 'ANDROID_SDK_ROOT', 'CARGO_HOME', 'PNPM_HOME', 'BUN_INSTALL', 'PYENV_ROOT', 'RBENV_ROOT', 'VOLTA_HOME', 'DENO_INSTALL',
              'FLUTTER_HOME', 'FLUTTER_ROOT', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'HOMEBREW_PREFIX', 'SDKMAN_DIR', 'ASDF_DIR', 'MAVEN_HOME', 'M2_HOME', 'GRADLE_HOME', 'HOME'}  # where a tool was installed, set outside the line
PRINTERS = {'cat', 'head', 'tail', 'less', 'more', 'bat', 'strings', 'base64', 'xxd', 'hexdump', 'od', 'nl', 'tac', 'awk', 'gawk', 'sed', 'gsed', 'jq'}
PLAIN_VIEWERS = {'cat', 'less', 'more', 'most', 'head', 'tail', 'true', ':', 'vi', 'vim', 'nvim', 'nano', 'emacs', 'code', 'cursor', 'subl', 'bat', 'delta', 'open', 'ssh', 'echo', 'false', '/dev/null'}
SYSTEM_BINS = ('/bin', '/sbin', '/usr/bin', '/usr/sbin', '/usr/libexec')
SHELL_BUILTINS = {'cd', 'echo', 'printf', 'export', 'set', 'unset', 'test', '[', '[[', 'read', 'true', 'false', ':', 'pwd', 'type', 'hash', 'exit', 'return', 'wait', 'trap', 'eval', 'source', '.', 'local', 'declare', 'typeset', 'alias', 'pushd', 'popd', 'shift', 'break', 'continue'}

# ---- the CLI's own tools
SHELL_TOOLS = {'bash', 'shell', 'terminal', 'runterminalcommand', 'run_terminal_cmd'}
READ_TOOLS = {'read', 'grep', 'glob', 'ls', 'listdir', 'list_dir', 'notebookread', 'readlints', 'filesearch', 'semanticsearch', 'codebasesearch'}
WRITE_TOOLS = {'write', 'edit', 'multiedit', 'notebookedit', 'editnotebook', 'strreplace', 'str_replace', 'applypatch', 'apply_patch'}
PATH_KEYS = ('file_path', 'path', 'notebook_path', 'target_file', 'target_directory', 'directory', 'paths', 'files', 'target_directories')

# Why a reply is held to folders (ZOOK_GATE_WHY, set by Zook for this reply) and what the user can do about it. Only explains: what
# the reply may reach is decided by Zook before the CLI starts, never here (巡檢 #86 #88: 「系統說它無法判讀」, 「不在可動資料夾範圍」).
HELD = {'probe': ('Zook 還在確認這個 Claude 帳號的安全檢查有沒有生效，確認前這一則只能用 Bot 自己的資料夾',
                  '這一則用過工具就會確認，使用者下一則再交辦一次就能存到原本要的位置'),
        'workspace': ('這個 Bot 的存取範圍是「只限 Bot 工作區」',
                      '使用者要存到別處，可以在 Mac 的 Zook 視窗打開這個 Bot 的對話，按上方的「恢復整台 Mac」（手機上不能改）；要不要放寬由使用者決定'),
        'folder': ('這個 Bot 的存取範圍是「指定資料夾」，只能動那個資料夾',
                   '使用者要存到別處，可以自己到「編輯 Bot」→「進階設定」→「存取範圍」換資料夾或改成「整台 Mac」；要不要放寬由使用者決定'),
        'plan': ('這一則是只能讀的回覆（例如查核或規劃），只能讀這次附上的檔案', '要存檔請使用者交給負責做事的回覆'),
        'careful': ('這個 Bot 的主動性是「謹慎」，內建工具只能讀這次附上的檔案', '存檔改用 zook 工具（會先問使用者）')}
