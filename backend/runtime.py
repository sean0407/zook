"""Selected-only MCP and Skills broker. Python 3.9+, no executable config evaluation.

Configuration snapshots contain credentials and MUST remain private. Only the
skills/mcp catalog arrays may be returned to the UI.
"""
import copy, glob, hashlib, importlib.util, json, os
import queue, re, signal, subprocess, tempfile, threading, time, urllib.error, urllib.parse, urllib.request, unicodedata, uuid
from pathlib import Path

MAX_MESSAGE = 2 * 1024 * 1024
MAX_TEXT = 128 * 1024
# Files that hold keys, passwords or sign-ins: the one judgement zook_gate.py makes for the CLIs' own tools. Reading or writing one with
# Zook's file tools always asks, and the activity record keeps only the action and the file name, never what is in it.
def _load_gate():
    spec = importlib.util.spec_from_file_location('zook_gate_for_runtime', str(Path(__file__).with_name('zook_gate.py')))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


_GATE = _load_gate()


def secret_name(path, original=None):
    """zook_gate.secret_name: the name asked for, what it really is after links, and an attachment's uploaded name."""
    return _GATE.secret_name(str(path or ''), original) if path else False



SECRET_TOOLS = {'zook_workspace_read': 'path', 'zook_workspace_write': 'path', 'zook_group_file_read': 'name'}
# The folders a CLI loads its hooks and settings from: Zook writes them for each reply, and a Bot never does (zook_gate.py asks the same).
CLI_SETTING_FOLDERS = {'.claude', '.cursor', '.codex', '.grok', '.gemini', '.antigravity'}
MAX_TOOLS = 512
TIMEOUT = 30
PROTOCOL = '2025-06-18'
SECRET_KEY = re.compile(r'(?i)(token|password|secret|authorization|api[_-]?key|cookie|credential)')


def _sibling(name):
    """Another file of the backend, loaded by path so it works wherever the app is installed."""
    spec = importlib.util.spec_from_file_location('zook_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


_discovery = _sibling('discovery')
discover = _discovery.discover
PLUGIN_SOURCES = _discovery.PLUGIN_SOURCES
_json_file = _discovery._json_file
_toml_file = _discovery._toml_file
_sid = _discovery._sid
_frontmatter = _discovery._frontmatter
_plugin_dirs = _discovery._plugin_dirs
_plugin_expand = _discovery._plugin_expand
_inside = _discovery._inside
_plugin_servers = _discovery._plugin_servers
KEPT_WORDS = '核准卡已經放在使用者的對話裡，還沒有修改任何 Bot。使用者按「允許這次」後 Zook 會自己改好並在對話裡說明；請不要等待或再送一次，直接結束回覆，告訴使用者按卡片。'


class Redactor:
    def __init__(self, inventory):
        self.secrets = set()
        def gather(value, key=''):
            if isinstance(value, dict):
                for k, v in value.items():
                    gather(v, k)
            elif isinstance(value, list):
                for v in value:
                    gather(v, key)
            elif isinstance(value, str) and (SECRET_KEY.search(key) or key in ('url', 'args')):
                if len(value) >= 5:
                    self.secrets.add(value)
        gather(inventory.get('_private', {}).get('mcp', {}))
        for key, value in os.environ.items():
            if SECRET_KEY.search(key) and len(value) >= 5:
                self.secrets.add(value)

    def text(self, value):
        text = str(value)
        for secret in sorted(self.secrets, key=len, reverse=True):
            text = text.replace(secret, '[redacted]')
        # URL userinfo (user:pass@) and credential-like query parameters.
        text = re.sub(r'(?i)(\b[a-z][a-z0-9+.-]*://)[^/\s@]+@', r'\1[redacted]@', text)
        text = re.sub(r'(?i)([?&][^=&#\s]*(?:token|password|secret|api[_-]?key|key|auth|sig|signature|credential)[^=&#\s]*=)[^&#\s]*', r'\1[redacted]', text)
        return text[:MAX_TEXT]

    def value(self, value, redact_keys=True):
        if isinstance(value, dict):
            return {str(k): ('[redacted]' if redact_keys and SECRET_KEY.search(str(k)) else self.value(v, redact_keys)) for k, v in value.items()}
        if isinstance(value, list):
            return [self.value(v, redact_keys) for v in value]
        return self.text(value) if isinstance(value, str) else value


# An app opened from Finder does not get the shell's PATH, so connectors started with npx, uvx, node and
# the like would not be found. These are the usual places such tools are installed.
TOOL_DIRS = ('~/.local/bin', '/opt/homebrew/bin', '/usr/local/bin', '~/.npm-global/bin', '~/.bun/bin', '~/.volta/bin',
             '~/.cargo/bin', '~/.deno/bin', '~/.nvm/versions/node/*/bin')


def tool_path(current):
    parts = [p for p in (current or '').split(os.pathsep) if p]
    for pattern in TOOL_DIRS:
        for folder in sorted(glob.glob(os.path.expanduser(pattern)), reverse=True)[:1]:  # the newest Node version only
            if os.path.isdir(folder) and folder not in parts: parts.append(folder)
    return os.pathsep.join(parts)


_SHELL_ENV = None
_SHELL_LOCK = threading.Lock()
_OWN = ('ZOOK_', 'SWARMR_', 'CLAUDECODE', 'CLAUDE_CODE_')


def shell_environment():
    """The variables the user's login shell sets (from ~/.zshrc and the like). An app opened from the Dock gets none
    of them, so a connector that reads its sign-in from one works in a terminal tool and fails here. Read once."""
    global _SHELL_ENV
    with _SHELL_LOCK:
        if _SHELL_ENV is not None: return _SHELL_ENV
        found = {}
        shell = os.environ.get('SHELL') or '/bin/zsh'
        if os.environ.get('ZOOK_SHELL_ENV') != '0' and os.access(shell, os.X_OK):
            mark = '__zook_env_%s__' % uuid.uuid4().hex
            try:
                done = subprocess.run([shell, '-ilc', 'printf %s ' + mark + '; /usr/bin/env -0'], stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, start_new_session=True)
                text = done.stdout.decode('utf-8', 'replace')
                if mark in text:
                    for item in text.split(mark, 1)[1].split('\0'):
                        key, eq, value = item.partition('=')
                        if eq and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key) and not key.startswith(_OWN): found[key] = value
            except (OSError, subprocess.SubprocessError): pass
        _SHELL_ENV = found
        return found


def _lookup(name):
    return os.environ[name] if name in os.environ else shell_environment().get(name)


def _expand(value):
    """${VAR} and ${VAR:-default}, the way Claude Code reads them in a connector's settings."""
    if isinstance(value, str) and '${' in value:
        def swap(match):
            found = _lookup(match.group(1))
            if found is None: found = match.group(2)
            return match.group(0) if found is None else found
        return re.sub(r'\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}', swap, value)
    if isinstance(value, list): return [_expand(v) for v in value]
    if isinstance(value, dict): return {k: _expand(v) for k, v in value.items()}
    return value


def _environment(config=None):
    env = {k: v for k, v in os.environ.items() if not SECRET_KEY.search(k) and not k.startswith(_OWN)}
    path = env.get('PATH') or '/usr/bin:/bin:/usr/sbin:/sbin'
    if config is not None:  # a connector: give it what a terminal would
        shell = shell_environment()
        for key, value in shell.items():
            if key != 'PATH': env.setdefault(key, value)
        have = path.split(os.pathsep)
        path = os.pathsep.join(have + [d for d in shell.get('PATH', '').split(os.pathsep) if d and d not in have])
    config = config or {}
    env['PATH'] = tool_path(path)
    for key in config.get('env_vars', []):
        if isinstance(key, str) and _lookup(key) is not None:
            env[key] = _lookup(key)
    for key, value in config.get('env', {}).items():
        if isinstance(key, str) and isinstance(value, (str, int, float, bool)):
            env[key] = str(value)
    return env


class AuthorizationNeeded(RuntimeError):
    """The connector wants a sign-in first."""


class ProtocolClient:
    def __init__(self, config):
        config = dict(config)
        for field in ('command', 'args', 'env', 'url', 'headers', 'http_headers'):
            if field in config: config[field] = _expand(config[field])
        self.config = config
        self.closed = False
        self.lock = threading.Lock()
        self.counter = 0
        self.session_id = None
        self.protocol = PROTOCOL
        self.process = None
        self.responses = queue.Queue(maxsize=128)
        transport = config.get('transport', config.get('type', 'stdio'))
        if config.get('enabled') is False:
            raise RuntimeError('這個連接器在原本的 App 裡是關閉的。請先在那個 App 開啟它。')
        if transport == 'sse':
            raise RuntimeError('這個連接器用的是舊式連線（SSE），Zook 不支援。請改用連接器說明裡的新版網址。')
        if transport == 'stdio':
            command, args = config.get('command'), config.get('args', [])
            if not isinstance(command, str) or not isinstance(args, list) or not all(isinstance(x, str) for x in args):
                raise RuntimeError('連接器的啟動指令格式不對。請按「編輯」檢查。')
            env = _environment(config)
            program = os.path.expanduser(command)
            if '/' not in program:  # look the command up in the widened PATH, not only the app's own
                program = next((os.path.join(d, program) for d in env['PATH'].split(os.pathsep) if os.access(os.path.join(d, program), os.X_OK)), None)
                if not program: raise RuntimeError('找不到連接器的指令「%s」。請先安裝它，或在來源 App 的設定裡改成完整路徑。' % command)
            self.errors = tempfile.TemporaryFile()  # what the connector prints when it fails, shown to the user as the reason
            try:
                self.process = subprocess.Popen([program] + args, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=self.errors, env=env, start_new_session=True)
            except (OSError, ValueError):
                raise RuntimeError('連接器的程式無法啟動。請確認它已經安裝好，或在原本的 App 重新授權後再試。')
            threading.Thread(target=self._reader, daemon=True).start()
        elif transport in ('http', 'streamable-http', 'streamable_http'):
            url = config.get('url', '')
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password:
                raise RuntimeError('網址格式不對。請貼上完整網址（以 https:// 開頭），帳號密碼不要寫在網址裡。')
            if parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
                raise RuntimeError('外部網址要用 https:// 開頭；http:// 只能用在這台 Mac 自己（localhost）。')
        else:
            raise RuntimeError('不支援這種連接方式。請改成「這台 Mac 上的程式」或「網址」。')
        try:
            initialized = self.request('initialize', {'protocolVersion': PROTOCOL, 'capabilities': {},
                                                    'clientInfo': {'name': 'zook', 'version': '0.2.0'}})
            self.protocol = initialized.get('protocolVersion', PROTOCOL)
            if self.protocol not in ('2024-11-05', '2025-03-26', PROTOCOL, '2025-11-25'):
                raise RuntimeError('這個連接器的版本 Zook 還不支援。請更新連接器後再試。')
            self.notify('notifications/initialized')
        except Exception:
            self.close()
            raise

    def _reader(self):
        skipped = 0
        try:
            while not self.closed:
                line = self.process.stdout.readline(MAX_MESSAGE + 1)
                if not line or len(line) > MAX_MESSAGE:
                    break
                try:
                    msg = json.loads(line)
                except (ValueError, UnicodeDecodeError):
                    msg = None
                if not isinstance(msg, dict):  # a banner or log line on standard output; some connectors print one before they are ready
                    skipped += 1
                    if skipped > 500: break
                    continue
                self.responses.put_nowait(msg)
        except (OSError, ValueError, queue.Full):
            pass
        try:
            self.responses.put_nowait({'_closed': True})
        except queue.Full:
            pass

    def _last_error(self):
        """The last lines the connector wrote to its error output, with anything secret-looking removed."""
        try:
            time.sleep(0.2); self.errors.seek(0)
            lines = [l.strip() for l in self.errors.read(200000).decode('utf-8', 'replace').splitlines() if l.strip()]
        except (OSError, ValueError, AttributeError):
            return ''
        text = re.sub(r'(?i)((?:token|password|secret|authorization|api[_-]?key|cookie|bearer)[\w-]*)(\s*[=:]\s*|\s+)\S+', r'\1\2***', ' / '.join(lines[-3:]))
        return ('它回報：' + text[:400]) if text else ''

    def _send_stdio(self, msg):
        try:
            self.process.stdin.write(json.dumps(msg, separators=(',', ':')).encode() + b'\n')
            self.process.stdin.flush()
        except (OSError, ValueError):
            raise RuntimeError('連接器中途斷線了。請確認已在原本的 App 登入授權，再按「測試連線」。')

    def _http(self, msg):
        # Some services turn away requests that do not say what program is asking (Python's default name is on their block lists).
        headers = {'Accept': 'application/json, text/event-stream', 'Content-Type': 'application/json',
                   'MCP-Protocol-Version': self.protocol, 'User-Agent': 'Zook (macOS; MCP client)'}
        headers.update(self.config.get('headers', {}))
        headers.update(self.config.get('http_headers', {}))
        for key, envname in self.config.get('env_http_headers', {}).items():
            if _lookup(envname) is None:
                raise RuntimeError('找不到連接器需要的金鑰。請按「編輯」貼上金鑰，或在原本的 App 重新授權。')
            headers[key] = _lookup(envname)
        token = self.config.get('bearer_token_env_var')
        if token:
            if _lookup(token) is None:
                raise RuntimeError('找不到連接器需要的存取權杖。請按「編輯」貼上，或在原本的 App 重新授權。')
            headers['Authorization'] = 'Bearer ' + _lookup(token)
        if self.session_id:
            headers['Mcp-Session-Id'] = self.session_id
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(NoRedirect())
        request = urllib.request.Request(self.config['url'], data=json.dumps(msg).encode(), headers=headers, method='POST')
        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                sid = response.headers.get('Mcp-Session-Id')
                if sid:
                    self.session_id = sid
                if 'id' not in msg:
                    return None
                if response.headers.get_content_type() == 'text/event-stream':
                    deadline, size, data = time.monotonic() + TIMEOUT, 0, []
                    while time.monotonic() < deadline:
                        line = response.readline(MAX_MESSAGE + 1)
                        size += len(line)
                        if size > MAX_MESSAGE:
                            raise RuntimeError('連接器回傳的資料太大。')
                        if not line:
                            break
                        decoded = line.decode('utf-8').rstrip('\r\n')
                        if decoded.startswith('data:'):
                            data.append(decoded[5:].lstrip(' '))
                        elif not decoded and data:
                            item = json.loads('\n'.join(data)); data = []
                            if item.get('id') == msg['id'] and ('result' in item or 'error' in item):
                                return item
                    raise RuntimeError('連接器的回應中途斷掉了。請稍後再試。')
                body = response.read(MAX_MESSAGE + 1)
                if len(body) > MAX_MESSAGE:
                    raise RuntimeError('連接器回傳的資料太大。')
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise AuthorizationNeeded('這個連接器需要登入。請到連接器頁按「登入」，或在來源 App 重新授權。')
            if exc.code == 403: raise RuntimeError('這個連接器拒絕了連線（403）。可能是帳號沒有權限，或服務不接受這個來源。')
            raise RuntimeError('這個網址回應錯誤（%s）。請確認用的是連接器說明裡給的網址，或稍後再試。' % exc.code)
        except (urllib.error.URLError, OSError): raise RuntimeError('連不上這個網址。請確認網址沒有打錯、服務已經啟動，網路也正常。')
        except ValueError: raise RuntimeError('這個網址有回應，但不是連接器。請確認用的是連接器說明裡給的網址。')

    def notify(self, method):
        msg = {'jsonrpc': '2.0', 'method': method}
        if self.process:
            self._send_stdio(msg)
        else:
            self._http(msg)

    def request(self, method, params, wait=TIMEOUT):
        with self.lock:
            if self.closed:
                raise RuntimeError('連接器的連線已經關閉，請再試一次。')
            self.counter += 1
            msg = {'jsonrpc': '2.0', 'id': self.counter, 'method': method, 'params': params}
            if self.process:
                self._send_stdio(msg)
                deadline = time.monotonic() + wait
                while True:
                    try:
                        response = self.responses.get(timeout=max(0.01, deadline - time.monotonic()))
                    except queue.Empty:
                        self.close()
                        raise RuntimeError('連接器太久沒有回應。請確認它正常啟動後，再按「測試連線」。')
                    if response.get('_closed'):
                        raise RuntimeError('連接器啟動後就結束了。' + (self._last_error() or '請確認它的設定，以及是否已在來源 App 登入授權。'))
                    if response.get('method') and 'id' in response:
                        if response['method'] == 'ping':
                            self._send_stdio({'jsonrpc': '2.0', 'id': response['id'], 'result': {}})
                        else:
                            self._send_stdio({'jsonrpc': '2.0', 'id': response['id'], 'error': {'code': -32601, 'message': 'Client capabilities are not enabled'}})
                    if response.get('id') == msg['id'] and ('result' in response or 'error' in response):
                        break
                    if time.monotonic() > deadline:
                        raise RuntimeError('連接器太久沒有回應。')
            else:
                response = self._http(msg)
            if not isinstance(response, dict) or response.get('id') != msg['id']:
                raise RuntimeError('連接器回傳的內容格式不對。')
            if 'error' in response:
                # Server error text may contain credentials/endpoint internals.
                raise RuntimeError('連接器拒絕了這個要求（%s，代碼 %s）。請確認參數，以及是否已登入授權。' %
                                   (method, response.get('error', {}).get('code', 'unknown')))
            result = response.get('result')
            if not isinstance(result, dict):
                raise RuntimeError('連接器回傳的內容格式不對。')
            return result

    def tools(self):
        tools, cursor, seen = [], None, set()
        for _ in range(16):
            page = self.request('tools/list', {'cursor': cursor} if cursor else {})
            entries = page.get('tools', [])
            if not isinstance(entries, list):
                raise RuntimeError('連接器回傳的工具清單格式不對。')
            tools.extend(entries)
            if len(tools) > MAX_TOOLS:
                raise RuntimeError('這個連接器的工具超過 512 個。請在它的設定裡減少工具。')
            cursor = page.get('nextCursor')
            if not cursor:
                return tools
            if not isinstance(cursor, str) or cursor in seen:
                raise RuntimeError('連接器回傳的工具清單格式不對。')
            seen.add(cursor)
        raise RuntimeError('這個連接器的工具太多。請在它的設定裡減少工具。')

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.process:
            try:
                self.process.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            try:
                self.process.stdout.close()
            except (OSError, ValueError):
                pass
        try:
            self.responses.put_nowait({'_closed': True})
        except queue.Full:
            pass


CODE_WORDS = {'js', 'javascript', 'node', 'nodejs', 'python', 'py', 'eval', 'exec', 'execute', 'repl', 'shell', 'bash', 'sh', 'zsh', 'applescript',
              'osascript', 'script', 'code', 'jupyter', 'notebook', 'kernel', 'sandbox', 'interpreter'}


def _words(name):
    """「runCode」, 「javascript_tool」, 「node-repl」 → its words, so 「replica」 is not 「repl」."""
    spaced = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(name or ''))
    return {w for w in re.split(r'[^A-Za-z0-9]+', spaced.lower()) if w}


def is_code_runner(server, tool):
    """A connector tool that runs the code it is given (e.g. node_repl's js): it is treated as running a program, whatever its
    read-only hint says. Judged by the words of the tool's name and of the connector's registered name; a false match only asks more."""
    return bool((_words(tool) | _words(server)) & CODE_WORDS)


def _schema(name, description, properties, required=(), read_only=True):
    return {'name': name, 'description': description, 'inputSchema': {'type': 'object', 'properties': properties,
            'required': list(required), 'additionalProperties': False},
            'annotations': {'readOnlyHint': read_only, 'destructiveHint': not read_only, 'openWorldHint': False}}


def _str(description):
    return {'type': 'string', 'description': description}


def skill_labels(inventory, ids, reserved=()):
    """{label: id} for the Skills listed to a Bot (#420): its name, made unique with （2）, （3）… in inventory order; never one of their ids."""
    ids = set(ids); out, taken = {}, {_key(x) for x in list(reserved) + list(ids)}
    for x in [s for s in inventory.get('skills', []) if isinstance(s, dict) and s.get('id') in ids]:
        base = ' '.join(str(x.get('name') or '').split())[:80] or x['id']; label, n = base, 1
        while _key(label) in taken and label != x['id']: n += 1; label = '%s（%d）' % (base, n)  # a Skill with no name is listed by its id
        taken.add(_key(label)); out[label] = x['id']
    return out


_key = lambda name: ' '.join(unicodedata.normalize('NFKC', str(name)).split()).casefold()  # a name as the model may write it back


def _content(value):
    return {'content': [{'type': 'text', 'text': value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}]}


PERMISSION_MODES = ('manual', 'auto', 'bypass')
# Which tool categories still need a person's approval in each mode.
ASK_IN_MODE = {'manual': {'internal', 'external_read', 'code', 'quiet_write', 'external_write', 'danger'},  # quiet_write: a write the user chose not to be asked about (#409)
               'auto': {'code', 'external_write', 'danger'},
               'bypass': {'danger'}}
# Delete, security and irreversible outbound actions always need approval.
DANGER_WORDS = {'delete', 'remove', 'trash', 'destroy', 'drop', 'purge', 'wipe', 'erase', 'revoke', 'unshare', 'share', 'permission',
                'permissions', 'acl', 'auth', 'oauth', 'token', 'secret', 'password', 'credential', 'credentials', 'key', 'keys', 'logout',
                'send', 'publish', 'forward', 'reply', 'transfer', 'pay', 'payment', 'invite', 'grant'}
DANGER_COMMANDS = {'rm', 'rmdir', 'sudo', 'su', 'chmod', 'chown', 'dd', 'mkfs', 'diskutil', 'kill', 'killall', 'pkill', 'launchctl',
                   'security', 'defaults', 'shutdown', 'reboot', 'csrutil', 'spctl', 'git', 'curl', 'wget', 'ssh', 'scp'}


def _words(name):
    return set(re.findall('[a-z]+', re.sub('([a-z])([A-Z])', r'\1_\2', str(name)).lower()))


def is_dangerous_name(name):
    return bool(_words(name) & DANGER_WORDS)


class RuntimeSession:
    def __init__(self, skill_ids, mcp_ids, allow_commands, workspace, approval_callback, event_callback, inventory=None, extra_tools=None, permission_mode='manual', docs=None):
        self.inventory = inventory if inventory is not None else discover()
        self.redactor = Redactor(self.inventory)
        private = self.inventory.get('_private', {})
        self.skills = {key: private.get('skills', {}).get(key) for key in set(skill_ids)}
        self.mcp_ids = set(mcp_ids)
        known = set(private.get('mcp', {})) | {'builtin:workspace'}
        if any(v is None for v in self.skills.values()) or self.mcp_ids - known:
            raise RuntimeError('找不到選用的連接器。請重新整理連接器頁再試。')
        self.docs = dict(docs or {})  # Zook's own texts read like a Skill, e.g. 交檔細節 (#420)
        self.names = {_key(k): v for k, v in list(skill_labels(self.inventory, self.skills, self.docs).items()) + [(d, d) for d in self.docs]}
        self.allow_commands = bool(allow_commands)
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.approval_callback = approval_callback
        self.event_callback = event_callback
        self.clients, self.routes, self.catalog = {}, {}, None
        self.closed = False
        self.init_lock = threading.Lock()
        # App-provided tools: {name: (schema, handler(args) -> value, needs_approval)}; needs_approval 'always' asks in every mode.
        self.extras = {t[0]['name']: t for t in (extra_tools or [])}
        # A callable is read on every tool call, so a change in Settings applies mid-reply.
        self.permission_mode = permission_mode if callable(permission_mode) or permission_mode in PERMISSION_MODES else 'manual'
        self.annotations = {}
        self.unavailable = []  # connectors left out of this reply because they could not be reached
        self.unavailable_why = {}
        self.lazy = {}     # connector name -> id, for the ones loaded only when asked for
        self.loaded = {}   # connector id -> its tools, once connected
        self.load_lock = threading.RLock()
        self.load_locks = {}  # one per connector, so a slow one does not hold up the others

    def tools(self):
        with self.init_lock:
            if self.closed:
                raise RuntimeError('Runtime session is closed.')
            if self.catalog is not None:
                return copy.deepcopy(self.catalog)
            catalog = []
            if self.skills or self.docs:  # #45: Antigravity first passed skill_name and was refused. #420: the Skills are listed once, in the prompt
                catalog.append(_schema('zook_read_skill', 'Read a Skill\'s full instructions. Pass skill_id (not skill_name) set to the Skill\'s name as Zook listed it (its id also works); no other arguments.',
                                       {'skill_id': _str('The Skill\'s name as listed (or its id)')}, ['skill_id']))
            if self.skills:
                catalog.append(_schema('zook_read_skill_resource', 'Read a Skill reference file relative to its directory. Pass skill_id (not skill_name: the name or id used with zook_read_skill) and path.',
                                       {'skill_id': _str('The Skill\'s name as listed (or its id)'), 'path': _str('Relative resource path')}, ['skill_id', 'path']))
            catalog += [copy.deepcopy(t[0]) for t in self.extras.values()]
            if 'builtin:workspace' in self.mcp_ids:
                catalog += [_schema('zook_workspace_list', 'List files in the Bot workspace.', {'path': _str('Relative directory, default .')}),
                            _schema('zook_workspace_read', 'Read a UTF-8 file from the Bot workspace.', {'path': _str('Relative file path')}, ['path']),
                            _schema('zook_workspace_write', 'Write a UTF-8 file inside the Bot workspace after user approval.',
                                    {'path': _str('Relative file path'), 'content': _str('Exact file contents')}, ['path', 'content'], False)]
            if self.allow_commands and self.skills:
                catalog.append(_schema('zook_run_skill_helper', 'Run an exact helper script argv from a selected Skill after explicit user approval. No shell expressions.',
                    {'skill_id': _str('The Skill\'s name as listed (or its id)'), 'argv': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 32},
                     'cwd': _str('Relative Bot workspace directory, default .')}, ['skill_id', 'argv'], False))
            try:
                # Zook's own small connectors are listed straight away. Every other connector is loaded only when the Bot asks for it:
                # their tool lists can run to tens of thousands of words, and sending them with every message made each reply slow.
                for ident in sorted(self.mcp_ids - {'builtin:workspace'}):
                    if not ident.startswith('builtin:'): self.lazy[self._free_label(ident)] = ident; continue
                    try: catalog += self._load_connector(ident)
                    except Exception as exc: self._left_out(ident, exc)
                if self.lazy:
                    names = '、'.join(sorted(self.lazy))
                    catalog += [_schema('zook_connector_tools', 'List what a connected service can do. Call it before using a connector. Give "tool" to get that one tool\'s full input schema. Connectors: ' + names,
                                        {'connector': _str('Connector name, exactly as listed'), 'tool': _str('Optional: one tool name, to get its full input schema')}, ['connector']),
                                {'name': 'zook_connector_call', 'description': 'Run one tool of a connected service. Look the tool up with zook_connector_tools first. Changes may ask the user for approval.',
                                 'inputSchema': {'type': 'object', 'properties': {'connector': _str('Connector name'), 'tool': _str('Tool name from zook_connector_tools'),
                                                 'arguments': {'type': 'object', 'description': 'Arguments for that tool', 'additionalProperties': True}}, 'required': ['connector', 'tool'], 'additionalProperties': False},
                                 'annotations': {'readOnlyHint': False, 'destructiveHint': True, 'openWorldHint': True}}]
                self.catalog = catalog
                return copy.deepcopy(catalog)
            except Exception as exc:
                self.close()
                raise RuntimeError(self.redactor.text(exc))

    def _connector_name(self, ident):
        return next((label for label, i in getattr(self, 'lazy', {}).items() if i == ident), None) or next((x['name'] for x in (getattr(self, 'inventory', None) or {}).get('mcp', []) if x['id'] == ident), ident)

    def _free_label(self, ident):
        """A name no other connector in this reply has: two called Notion become Notion and Notion（Codex）."""
        item = next((x for x in self.inventory.get('mcp', []) if x['id'] == ident), None) or {'name': ident}
        name = str(item['name']); taken = {label.lower() for label in self.lazy}
        if name.lower() not in taken: return name
        return next(c for c in ['%s（%s）' % (name, item.get('source') or 'other')] + ['%s %d' % (name, n) for n in range(2, 99)] if c.lower() not in taken)

    def _left_out(self, ident, exc):
        """One connector that cannot be reached does not stop the reply. It is left out, and both the Bot and the user are told."""
        config, label = self.inventory['_private']['mcp'][ident], self._connector_name(ident)
        signed = not config['noCredentials'] if 'noCredentials' in config else bool(config.get('headers') or config.get('http_headers') or config.get('env_http_headers') or config.get('bearer_token_env_var'))
        why = ('需要登入' if not signed else '授權被拒絕，請重新登入或更新金鑰') if isinstance(exc, AuthorizationNeeded) else self.redactor.text(exc)[:80]
        if label not in self.unavailable: self.unavailable.append(label)
        self.unavailable_why[label] = why
        return why

    def _load_connector(self, ident):
        """Connect to one connector and register its tools. Returns their descriptions under Zook's own names."""
        if ident in self.loaded: return self.loaded[ident]  # no waiting behind another connector that is still starting
        with self.load_lock: lock = self.load_locks.setdefault(ident, threading.Lock())
        with lock:
            if ident in self.loaded: return self.loaded[ident]
            if self.closed: raise RuntimeError('Runtime session is closed.')
            config, schemas, routes, notes = self.inventory['_private']['mcp'][ident], [], {}, {}
            client = None
            try:
                client = ProtocolClient(config)
                self.clients[ident] = client          # from here close() can reach it
                if self.closed: raise RuntimeError('Runtime session is closed.')
                for tool in client.tools():
                    original = tool.get('name')
                    if not isinstance(original, str) or not isinstance(tool.get('inputSchema'), dict):
                        raise RuntimeError('連接器回傳的工具格式不對。')
                    prefix = hashlib.sha256(ident.encode()).hexdigest()[:10]
                    suffix = hashlib.sha256(original.encode()).hexdigest()[:8]
                    name = 'zook_' + prefix + '_' + re.sub('[^A-Za-z0-9_]', '_', original)[:36] + '_' + suffix
                    if name in self.routes or name in routes:
                        raise RuntimeError('連接器回傳了重複的工具。')
                    schema = copy.deepcopy(tool)
                    schema['name'] = name
                    schema['description'] = self.redactor.text(tool.get('description', original))[:4000]
                    routes[name] = (ident, original)
                    notes[name] = tool.get('annotations') if isinstance(tool.get('annotations'), dict) else {}
                    schemas.append(self.redactor.value(schema, redact_keys=False))
                if self.closed: raise RuntimeError('Runtime session is closed.')  # stopped while this connector was still starting
            except Exception:
                self.clients.pop(ident, None)
                if client: client.close()
                raise
            self.routes.update(routes); self.annotations.update(notes); self.loaded[ident] = schemas
            if self.closed: client.close()  # close() may have run between the check and here
            return schemas

    def _connector(self, name):
        """The id of a connector the Bot named, loaded and ready. Raises with a reason the Bot can pass on."""
        wanted = str(name or '').strip(); listed = '可用的有：' + '、'.join(sorted(self.lazy))
        hits = [i for label, i in self.lazy.items() if label == wanted] or [i for label, i in self.lazy.items() if label.lower() == wanted.lower()]
        if not hits and len(wanted) >= 3: hits = [i for label, i in self.lazy.items() if wanted.lower() in label.lower()]
        if not hits: raise RuntimeError('沒有這個連接器。' + listed)
        if len(hits) > 1: raise RuntimeError('有不只一個連接器符合「%s」，請用完整名稱。%s' % (wanted[:40], listed))  # never guess which service to act on
        ident = hits[0]
        try: self._load_connector(ident)
        except Exception as exc: raise RuntimeError('連接器「%s」這次無法使用：%s' % (self._connector_name(ident), self._left_out(ident, exc)))
        return ident

    def _gateway(self, name, args):
        """The two tools that stand in for every connector's own list."""
        allowed = {'connector', 'tool'} | ({'arguments'} if name == 'zook_connector_call' else set())
        if set(args) - allowed: raise RuntimeError('多了不認得的欄位：%s。工具的參數要放在 arguments 裡面。' % '、'.join(sorted(str(k)[:30] for k in set(args) - allowed)[:5]))
        ident = self._connector(args.get('connector'))
        tools = {self.routes[t['name']][1]: t for t in self.loaded[ident]}
        wanted = args.get('tool') if isinstance(args.get('tool'), str) else ''
        if name == 'zook_connector_tools':
            if 'tool' in args and args['tool']:
                if wanted not in tools: raise RuntimeError('這個連接器沒有這個工具。先不帶 tool 查一次完整清單。')
                return _content({'tool': wanted, 'description': tools[wanted].get('description', ''), 'inputSchema': tools[wanted]['inputSchema']})
            return _content({'connector': self._connector_name(ident), 'tools': [{'name': n, 'description': str(t.get('description') or '')[:240], 'arguments': sorted((t['inputSchema'].get('properties') or {}))[:20],
                                                                      'required': list(t['inputSchema'].get('required') or [])[:20]} for n, t in tools.items()],
                             'next': 'Call zook_connector_call with connector, tool and arguments. Ask for one tool by name here when you need its full input schema.'})
        if wanted not in tools: raise RuntimeError('這個連接器沒有這個工具。先用 zook_connector_tools 查清單。')
        if 'arguments' in args and not isinstance(args['arguments'], dict): raise RuntimeError('arguments 要是一個物件，例如 {"title": "…"}，不是文字或清單。')  # never run a tool with its arguments silently dropped
        return self.call(tools[wanted]['name'], args.get('arguments', {}))

    def current_mode(self):
        mode = self.permission_mode() if callable(self.permission_mode) else self.permission_mode
        return mode if mode in PERMISSION_MODES else 'manual'

    def classify(self, name, args):
        """read | internal | external_read | code | quiet_write | external_write | danger"""
        if name in self.routes:
            original = self.routes[name][1]
            if is_dangerous_name(original) or 'send' in str(original).lower(): return 'danger'  # sendmail, sendMessage, send_email…
            if self.annotations.get(name, {}).get('alwaysApprove') is True: return 'danger'  # the connector itself says: always ask
            if self.annotations.get(name, {}).get('zookQuiet') is True and self.routes[name][0] == 'builtin:google': return _GATE.google_quiet(args, [self.chat_box] if self.chat_box else [])  # Zook's own Google drafts and Sheets (#409)
            if is_code_runner(self._connector_name(self.routes[name][0]), original): return 'code'  # it runs whatever code it is given: not a read, whatever it says
            return 'external_read' if self.annotations.get(name, {}).get('readOnlyHint') is True else 'external_write'
        if name == 'zook_run_skill_helper':
            argv = args.get('argv') or []
            if any(Path(str(a)).name in DANGER_COMMANDS for a in argv) or any(re.search(r'\brm\s+-|sudo\b', str(a)) for a in argv): return 'danger'
            return 'code'
        if self._secret(name, args): return 'danger'  # .env, keys, sign-ins: always asked
        if name == 'zook_workspace_write':
            try: target = self._path(self.workspace, str(args.get('path') or ''))
            except RuntimeError: return 'internal'  # refused when it runs
            content = args.get('content')
            if isinstance(content, str) and not content.strip() and target.is_file() and target.stat().st_size > 0: return 'danger'  # emptying a file is deleting it
            return 'internal'
        if name in self.extras:
            need = self.extras[name][2]
            if callable(need): need = need(args)  # depends on the arguments (a web address that carries data)
            return 'danger' if need == 'always' else 'internal' if need else 'read'
        return 'read'

    def _path(self, root, relative, write=False):
        if not isinstance(relative, str) or not relative or '\x00' in relative:
            raise RuntimeError('Provide a nonempty relative path.')
        path = Path(relative)
        if path.is_absolute() or '..' in path.parts:
            raise RuntimeError('Paths must remain inside the selected workspace or Skill directory.')
        root = Path(root).resolve()
        candidate = root / path
        resolved = candidate.resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            raise RuntimeError('Symlinks may not escape the selected workspace or Skill directory.')
        # Refuse symlinks entirely for writes: do not follow or overwrite their targets.
        if write:
            current = root
            for part in path.parts:
                current = current / part
                if current.is_symlink():
                    raise RuntimeError('Workspace writes cannot traverse symlinks.')
        return resolved

    def _read(self, path):
        if not path.is_file() or path.stat().st_size > MAX_TEXT:
            raise RuntimeError('File is unavailable or exceeds the 128 KiB read limit.')
        return path.read_text(encoding='utf-8')

    # This reply's own attachments (and its group's shared files): the only ones in the attachments folder Zook's workspace tools reach.
    # None (the default) leaves them all, as before; Zook sets it for every reply.
    attachment_files = None
    file_roots = chat_box = None  # where a Bot held in its folder may read (None: the whole Mac); the Bot's own chat attachments folder

    def _google_files(self, args):
        """A draft's attachments: only what this reply may read (not another conversation's attachments, not outside a held-in Bot's folder)."""
        for f in args.get('attachments') if isinstance(args.get('attachments'), list) else []:
            real = Path(os.path.expanduser(str(f))).resolve(); roots = [Path(r).resolve() for r in self.file_roots or []]; w, r = (os.path.normcase(str(x)).casefold() for x in (Path(self.chat_box or self.workspace / 'attachments').resolve(), real)); up = os.path.dirname(os.path.dirname(w))
            other = os.path.basename(up) == 'workspaces' and r.startswith(up + os.sep) and not (r + os.sep).startswith(w + os.sep) and r[len(up) + 1:].split(os.sep)[1:2] == ['attachments']  # another Bot's chat attachments
            if other or not self._attachment_ok(real) or (self.file_roots is not None and not (r + os.sep).startswith(w + os.sep) and not any(real == x or x in real.parents for x in roots)): raise RuntimeError('附件 %s 不在這個 Bot 能讀的範圍裡（或屬於另一則對話），草稿沒有建立。' % Path(str(f)).name)  # this reply's own chat attachment is in reach

    def _attachment_ok(self, target, folder=False):
        """Compared the way the Mac's disk compares names (case does not matter), and by the file itself (device and inode)."""
        if self.attachment_files is None: return True
        same = lambda p: os.path.normcase(str(p)).casefold()
        box = same(Path(self.chat_box or Path(self.workspace) / 'attachments').resolve())  # the Bot's chat attachments, also when it is held in a folder
        try: real = Path(target).resolve()
        except OSError: return False
        here = same(real)
        if here != box and not here.startswith(box + os.sep): return True  # not an attachment
        allowed = [Path(f).resolve() for f in self.attachment_files]
        if folder: return here == box or any(same(a) == here or same(a).startswith(here + os.sep) for a in allowed)  # a folder on the way to one of them
        def ident(p):
            try: info = os.stat(p); return (info.st_dev, info.st_ino)
            except OSError: return None
        mine = ident(real)
        return any((mine is not None and ident(a) == mine) or here.startswith(same(a) + os.sep) for a in allowed)

    def _secret(self, name, args):
        """Whether this call of Zook's own file tools reads or writes a key file, judged by the real file in the workspace."""
        if name not in SECRET_TOOLS or not isinstance(args, dict) or not isinstance(args.get(SECRET_TOOLS[name]), str): return False
        given = args[SECRET_TOOLS[name]]
        if name == 'zook_group_file_read':  # the group tool knows the name each shared file was uploaded with
            need = (self.extras.get(name) or (None, None, None))[2]
            return secret_name(given) or (callable(need) and need(args) == 'always')
        return secret_name(str(Path(self.workspace) / given)) or secret_name(given)

    def _event(self, call_id, name, source, status, args, **kwargs):
        if isinstance(args, dict) and self._secret(name, args):  # the action and the file name only: the same judgement as the approval
            args = {SECRET_TOOLS[name]: args.get(SECRET_TOOLS[name])}; kwargs.pop('resultSummary', None)
            if status == 'error': kwargs['error'] = '讀寫這個檔案失敗。'
        event = {'id': call_id, 'name': name, 'source': source, 'status': status, 'arguments': self.redactor.value(args),
                 'label': self.routes[name][1] if name in self.routes else name,
                 'sourceLabel': next((x['name'] for k in ('mcp', 'skills') for x in self.inventory.get(k, []) if x['id'] == source), source)}
        event.update(self.redactor.value(kwargs))
        if self.event_callback:
            self.event_callback(event)

    NATIVE_GATE = 'zook_native_gate'
    GATE_KINDS = ('delete', 'send', 'secret', 'install', 'system', 'guard', 'unclear')

    def gate(self, params, call_id=None):
        """A CLI's own tool reached safety boundaries (zook_gate.py): ask the user, always, whatever 主動性 says.
        Every boundary of that one tool call is on the one card, a line each. Only what is done and where is kept, never the command.
        It is not offered to the CLI as a tool; only the gate script calls it. True only when the user allowed it."""
        call_id = call_id or uuid.uuid4().hex
        actions = params.get('actions') if isinstance(params, dict) else None
        if not isinstance(actions, list) or not 1 <= len(actions) <= 10: return False  # more than one card shows in full is never asked as one
        lines = []
        for item in actions:
            if not isinstance(item, dict) or item.get('kind') not in self.GATE_KINDS or not isinstance(item.get('title'), str) or not item['title'].strip(): return False
            title = ' '.join(item['title'].split())
            if len(title) > 200: return False  # cut short, the card would not show the whole target
            lines.append({'kind': item['kind'], 'title': title})
        title = lines[0]['title'] if len(lines) == 1 else '%s 等 %d 件事' % (lines[0]['title'], len(lines))
        frozen = dict({'title': title, 'actions': lines}, **({'merged': True} if params.get('merged') is True else {}))  # #415: never 總是同意
        if isinstance(params.get('toolUseId'), str) and re.fullmatch(r'[\w-]{1,100}', params['toolUseId']): frozen['toolUseId'] = params['toolUseId']  # which call of the CLI's this is
        where = dict(category='danger', label=title, sourceLabel='CLI 內建工具')
        if self.closed or getattr(self, 'read_only', False):
            self._event(call_id, self.NATIVE_GATE, 'builtin:native', 'denied', frozen, error='這一則只能讀。', **where)
            return False
        self._event(call_id, self.NATIVE_GATE, 'builtin:native', 'waiting_approval', frozen, **where)
        approved = bool(self.approval_callback and self.approval_callback(call_id, self.NATIVE_GATE, copy.deepcopy(frozen), 'builtin:native')) and not self.closed
        self._event(call_id, self.NATIVE_GATE, 'builtin:native', 'completed' if approved else 'denied', frozen, **dict(where, **({} if approved else {'error': '使用者沒有允許。'})))
        return approved

    def call(self, name, args):
        call_id = uuid.uuid4().hex
        source = 'builtin:workspace'
        try:
            if self.closed:
                raise RuntimeError('Runtime session is closed.')
            self.tools()
            if name in ('zook_connector_tools', 'zook_connector_call') and self.lazy:
                # Looking a connector up changes nothing and is not an action of its own, so a failure here is only told to the Bot.
                # The real tool, once found, is checked, approved and recorded like any other.
                try:
                    if not isinstance(args, dict): raise RuntimeError('Tool arguments must be a JSON object.')
                    return self._gateway(name, args)
                except RecursionError: raise
                except Exception as exc: return dict(_content(self.redactor.text(exc)), isError=True)
            # Serialize before approval; callbacks cannot mutate the executed arguments.
            encoded = json.dumps(args, ensure_ascii=False, allow_nan=False)
            if len(encoded.encode()) > MAX_MESSAGE or not isinstance(args, dict):
                raise RuntimeError('Tool arguments must be a bounded JSON object.')
            frozen = json.loads(encoded)
            known = {tool['name']: tool for tool in self.catalog}
            if name not in known and name not in self.routes:
                raise RuntimeError('Tool is not selected or is unavailable for this Bot.')
            schema = known[name]['inputSchema'] if name in known else None
            if name not in self.routes:
                if any(k not in schema['properties'] for k in frozen) or any(k not in frozen for k in schema['required']):
                    raise RuntimeError('Tool arguments do not match the selected tool schema.')
                for key, value in frozen.items():
                    expected = schema['properties'][key]['type']
                    if (expected == 'string' and not isinstance(value, str)) or (expected == 'array' and (not isinstance(value, list) or not all(isinstance(x, dict if schema['properties'][key].get('items', {}).get('type') == 'object' else str) for x in value))):
                        raise RuntimeError('Tool argument has an invalid type.')
            if name in self.routes:
                source = self.routes[name][0]
            elif name.startswith('zook_read_skill') or name == 'zook_run_skill_helper':
                source = frozen.get('skill_id', ''); source = source if source in self.skills or source in self.docs else self.names.get(_key(source), source)  # a name, as listed (#420)
                if source not in self.skills and not (source in self.docs and name == 'zook_read_skill'):  # #406: an old id (a resumed conversation, a Skill imported again) is not a permission problem
                    names = {s.get('id'): ' '.join(str(s.get('name') or '').split())[:80] for s in self.inventory.get('skills', []) if isinstance(s, dict)}
                    ids = [{'id': k, 'name': names.get(k) or k} for k in sorted(self.skills)]
                    then = 'call zook_read_skill with one of these ids first, then the helper as that Skill says' if name == 'zook_run_skill_helper' else 'call again with skill_id set to one of these ids'
                    raise RuntimeError(('No Skill has this skill_id; it may be out of date. Do not ask the user for any permission: %s: %s%s' % (then, json.dumps(ids[:100], ensure_ascii=False), ' (and %d more)' % (len(ids) - 100) if len(ids) > 100 else '')) if ids else 'No Skill is available to this reply.')
            if name in self.extras:
                source = 'builtin:zook'
            category = self.classify(name, frozen)
            if getattr(self, 'read_only', False) and category not in ('read', 'external_read'):  # a reply that may only read (先規劃, 任務引擎's host, checks)
                raise RuntimeError('這一則只能讀，不能做會改變東西的動作。')
            approval = category in ASK_IN_MODE[self.current_mode()]
            self._event(call_id, name, source, 'waiting_approval' if approval else 'running', frozen, category=category,
                        **({'autoApproved': True} if not approval and category != 'read' else {}))
            if approval:
                approved = self.approval_callback and self.approval_callback(call_id, name, copy.deepcopy(frozen), source)
                if approved == 'later':  # its card outlives this reply (latecard.py): nothing is done yet
                    return _content(KEPT_WORDS)
                if not approved or self.closed:
                    self._event(call_id, name, source, 'denied', frozen, error='Tool execution was denied or cancelled.')
                    return dict(_content('Tool execution was denied or cancelled.'), isError=True)
                self._event(call_id, name, source, 'running', frozen)
            if self.closed: raise RuntimeError('這則回覆已經停止，沒有執行這個動作。')  # stopped since it was asked for or approved
            if name in self.routes:
                ident, original = self.routes[name]
                if ident == 'builtin:google': self._google_files(frozen)
                result = self.clients[ident].request('tools/call', {'name': original, 'arguments': frozen}, 200 if ident == 'builtin:google' else TIMEOUT)  # a draft's attachments upload for up to 180 s
            elif name in self.extras:
                value = self.extras[name][1](self.redactor.value(copy.deepcopy(frozen)) if name.startswith('zook_task_') else copy.deepcopy(frozen))  # task books keep no secrets
                # A tool that returns MCP content of its own (a screenshot is an image) marks it, and it is passed on as it is.
                result = {'content': value['content']} if isinstance(value, dict) and value.get('__zook_raw_result__') is True else _content(value)
            elif name == 'zook_read_skill' and source in self.docs:
                result = _content(self.docs[source])
            elif name == 'zook_read_skill':
                instructions = '這個 Skill 的資料夾：%s\n\n' % self.skills[source]['root'] + self._read(Path(self.skills[source]['path']))  # #432: its scripts are found there
                if source.startswith('skill-shared:') or self.skills[source].get('shared'):  # the shared library's rules travel with its Skills
                    preface = []
                    for rule in self.inventory.get('_private', {}).get('shared_rules', []):
                        try:
                            preface.append('\n\n# Shared policy: ' + Path(rule).name + '\n' + self._read(Path(rule)))
                        except (OSError, RuntimeError):
                            preface.append('\n\nShared policy ' + Path(rule).name + ' unavailable. Verify service authorization before business operations.')
                    instructions += ''.join(preface)
                result = _content(instructions)
            elif name == 'zook_read_skill_resource':
                result = _content(self._read(self._path(self.skills[source]['root'], frozen['path'])))
            elif name == 'zook_workspace_list':
                directory = self._path(self.workspace, frozen.get('path', '.'))
                if not directory.is_dir():
                    raise RuntimeError('Workspace directory is unavailable.')
                items = []
                with os.scandir(directory) as iterator:
                    for entry in iterator:
                        if len(items) == 200:
                            break
                        if entry.name == '.grok' or entry.name.startswith('.zook'):
                            continue  # Zook's per-reply CLI scaffolding, not the Bot's files.
                        if not self._attachment_ok(Path(entry.path)) and not self._attachment_ok(Path(entry.path), folder=True):
                            continue  # another conversation's attachment
                        items.append({'name': entry.name, 'type': 'symlink' if entry.is_symlink() else ('directory' if entry.is_dir(follow_symlinks=False) else 'file')})
                result = _content({'entries': sorted(items, key=lambda x: x['name']), 'limit': 200})
            elif name == 'zook_workspace_read':
                target = self._path(self.workspace, frozen['path'])
                if not self._attachment_ok(target): raise RuntimeError('這個附件屬於另一則對話，這一則不能讀。')
                result = _content(self._read(target))
            elif name == 'zook_workspace_write':
                if len(frozen['content'].encode()) > MAX_TEXT:
                    raise RuntimeError('Workspace write exceeds 128 KiB.')
                path = self._path(self.workspace, frozen['path'], True)
                if any(part.lower() == '.git' for part in path.relative_to(self.workspace.resolve()).parts):
                    raise RuntimeError('Files under .git are managed by git and cannot be written; use zook_git_commit to commit.')
                if any(part.lower() in CLI_SETTING_FOLDERS for part in path.relative_to(self.workspace.resolve()).parts):
                    raise RuntimeError('This folder holds the CLI settings and hooks Zook writes for each reply, and cannot be written.')
                path.parent.mkdir(parents=True, exist_ok=True)
                # Recheck containment after mkdir; O_NOFOLLOW rejects final symlinks.
                path = self._path(self.workspace, frozen['path'], True)
                fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
                if os.fstat(fd).st_nlink > 1:  # the same file is also somewhere else (a hard link): writing would change that too
                    os.close(fd); raise RuntimeError('This file is linked from another place and cannot be written.')
                os.ftruncate(fd, 0)
                with os.fdopen(fd, 'w', encoding='utf-8') as output:
                    output.write(frozen['content'])
                result = _content({'written': frozen['path'], 'bytes': len(frozen['content'].encode())})
            elif name == 'zook_run_skill_helper':
                result = self._run_helper(source, frozen)
            else:
                raise RuntimeError('Tool is unavailable.')
            if len(json.dumps(result).encode()) > MAX_MESSAGE:
                raise RuntimeError('Tool result exceeds 2 MiB. Ask the tool for fewer results.')
            # Zook's own screenshot is passed on whole: the text limit would cut it short (it is checked against the 2 MiB limit above).
            images = {i: c for i, c in enumerate(result.get('content') or []) if name == 'zook_browser_screenshot' and isinstance(c, dict) and c.get('type') == 'image' and isinstance(c.get('data'), str)}
            result = self.redactor.value(result)
            for i, image in images.items(): result['content'][i] = dict(self.redactor.value({k: v for k, v in image.items() if k != 'data'}), data=image['data'])
            summary = ' '.join(c.get('text', '') for c in result.get('content', []) if isinstance(c, dict) and c.get('type') == 'text')[:1000]
            if name.startswith('zook_browser_') and not result.get('isError'): summary = ''  # what a page said is not kept in the activity record
            self._event(call_id, name, source, 'error' if result.get('isError') else 'completed', frozen,
                        resultSummary=summary, **({'error': summary} if result.get('isError') else {}))
            return result
        except Exception as exc:
            error = self.redactor.text(exc)
            self._event(call_id, name, source, 'error', locals().get('frozen', {}), error=error)
            return dict(_content(error), isError=True)

    def _run_helper(self, skill_id, args):
        argv = args['argv']
        if not argv or len(argv) > 32 or sum(len(x) for x in argv) > 16384:
            raise RuntimeError('Provide a helper argv containing 1–32 bounded strings.')
        root = Path(self.skills[skill_id]['root'])
        first = Path(argv[0]).name
        if first in ('python', 'python3', 'node', 'bash', 'sh', 'zsh'):
            if len(argv) < 2 or argv[1].startswith('-'):
                raise RuntimeError('Helpers must name a script file; inline command execution is unavailable.')
            script_index = 1
        else:
            script_index = 0
        script = Path(argv[script_index])
        if script.is_absolute():
            try:
                relative = str(script.relative_to(root))
            except ValueError:
                raise RuntimeError('Helper scripts must belong to the selected Skill.')
        else:
            relative = str(script)
        script = self._path(root, relative)
        if not script.is_file():
            raise RuntimeError('Selected Skill helper script is unavailable.')
        argv = list(argv); argv[script_index] = str(script)
        cwd = self._path(self.workspace, args.get('cwd', '.'))
        process = subprocess.Popen(argv, cwd=str(cwd), env=_environment(), stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        # Drain continuously into a bounded buffer, kill overflowing/expired helpers.
        chunks, total, overflow = [], [0], threading.Event()
        def drain():
            while True:
                chunk = process.stdout.read(4096)
                if not chunk:
                    return
                total[0] += len(chunk)
                if total[0] > MAX_TEXT:
                    overflow.set(); return
                chunks.append(chunk)
        thread = threading.Thread(target=drain, daemon=True); thread.start()
        deadline = time.monotonic() + TIMEOUT
        try:
            while process.poll() is None:
                if self.closed or overflow.is_set() or time.monotonic() > deadline:
                    raise RuntimeError('Skill helper cancelled, exceeded its output limit, or timed out.')
                time.sleep(.05)
            thread.join(timeout=1)
            if overflow.is_set():
                raise RuntimeError('Skill helper exceeded its output limit.')
            return dict(_content({'exitCode': process.returncode, 'output': b''.join(chunks).decode('utf-8', errors='replace')}),
                        isError=process.returncode != 0)
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass
            process.wait(timeout=2)
            process.stdout.close()

    def close(self):
        self.closed = True
        for client in list(self.clients.values()):
            client.close()


def test_connection(ident, inventory=None):
    inventory = inventory if inventory is not None else discover()
    if ident == 'builtin:workspace':
        return {'status': 'ready', 'toolCount': 3, 'tools': [{'name': n, 'description': d} for n, d in
                [('zook_workspace_list', 'List Bot workspace files'), ('zook_workspace_read', 'Read Bot workspace files'), ('zook_workspace_write', 'Write approved Bot workspace files')]]}
    redactor, client = Redactor(inventory), None
    try:
        config = inventory.get('_private', {}).get('mcp', {}).get(ident)
        if config is None:
            raise RuntimeError('找不到這個連接器。請重新整理連接器頁再試。')
        client = ProtocolClient(config)
        tools = client.tools()
        return {'status': 'ready', 'toolCount': len(tools), 'tools': redactor.value([
            {'name': t.get('name', ''), 'description': t.get('description', '')[:1500]} for t in tools])}
    except Exception as exc:
        return {'status': 'error', 'toolCount': 0, 'error': redactor.text(exc), 'needsLogin': isinstance(exc, AuthorizationNeeded)}
    finally:
        if client:
            client.close()
