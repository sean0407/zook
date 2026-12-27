"""Takes keys, passwords and sign-ins out of what Zook shows, keeps or hands on. Loaded by runtime.py from the file next to it."""
import os, re

MAX_TEXT = 128 * 1024
SECRET_KEY = re.compile(r'(?i)(token|password|secret|authorization|api[_-]?key|cookie|credential)')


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
                self._keep(value)
        gather(inventory.get('_private', {}).get('mcp', {}))
        for value in inventory.get('_private', {}).get('secrets', []): self._keep(value or '', lines=True)  # from the Keychain (library.py), whatever its variable is called
        for key, value in os.environ.items():
            if SECRET_KEY.search(key) and len(value) >= 5:
                self.secrets.add(value)

    def _keep(self, value, lines=False):
        if lines and '\n' in value: self.secrets.update(x.strip() for x in value.split('\n') if len(x.strip()) >= 8)  # a service may repeat one line of a key
        for one in [value] + re.findall(r'(?i)^(?:bearer|basic|token)\s+(\S+)$', value):  # a service may repeat the key without the word before it
            if len(one) >= 5: self.secrets.add(one)

    def text(self, value):
        text = str(value)
        for secret in sorted(self.secrets, key=len, reverse=True):
            text = text.replace(secret, '[redacted]')
        # URL userinfo (user:pass@) and credential-like query parameters.
        text = re.sub(r'(?i)(\b[a-z][a-z0-9+.-]*://)[^/\s@]+@', r'\1[redacted]@', text)
        text = re.sub(r'(?i)([?&][^=&#\s]*(?:token|password|secret|api[_-]?key|key|auth|sig|signature|credential)[^=&#\s]*=)[^&#\s]*', r'\1[redacted]', text)
        return text[:MAX_TEXT]

    def address(self, url):
        """(the site a web address goes to, the address) for one line of a card: the keys taken out first, in capitals or not (a site's
        name has none), then only the end of a long site's name, which says whose it is, and only the start of a long address."""
        bare = '://' not in url
        whole = re.sub(r'(://[^/?#\\]*)\\', r'\1/', 'https://' + url if bare else url, count=1)  # a \ ends the site's name, as a / does
        for secret in sorted(self.secrets, key=len, reverse=True): whole = re.sub(re.escape(secret), '[redacted]', whole, flags=re.I)
        ends = re.match(r'[^:/]*://[^/?#]*', whole); ends = ends.end() if ends else 0
        clean = ' '.join((self.text(whole[:ends]) + self.text(whole[ends:])).split())  # apart: an @ after the site's name is not a sign-in before it
        found = re.match(r'[^:/]*://(?:[^/?#]*@)?(\[[0-9A-Fa-f:.%]+\]|[^/?#:]*)', clean)
        site = (found.group(1).lower() if found else '') or '這個網站'
        clean = clean[len('https://'):] if bare else clean
        return site if len(site) <= 70 else '…' + site[-69:], clean if len(clean) <= 90 else '%s…（只顯示開頭，全長 %d 字）' % (clean[:80], len(url))

    def value(self, value, redact_keys=True):
        if isinstance(value, dict):
            return {str(k): ('[redacted]' if redact_keys and SECRET_KEY.search(str(k)) else self.value(v, redact_keys)) for k, v in value.items()}
        if isinstance(value, list):
            return [self.value(v, redact_keys) for v in value]
        return self.text(value) if isinstance(value, str) else value
