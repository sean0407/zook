# -*- coding: utf-8 -*-
"""Reading, searching, building, testing and committing in a project go ahead without a card: the everyday lines of a day's work are read
by the gate (zook_gate.py) and none of them may start asking. Nothing here is run."""
import os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, os.environ.get('GATE_BACKEND') or str(Path(__file__).resolve().parents[1] / 'backend'))
import zook_gate as g  # noqa: E402

FILES = {'src/index.js': 'console.log(1)\n', 'src/app.py': 'import json\nprint(json.dumps({"a": 1}))\n', 'tests/app_test.py': 'print("ok")\n', 'README.md': '# Hi\n',
         'package.json': '{"name": "a", "scripts": {}}\n', 'a.txt': 'b\na\n', 'b.txt': 'c\n', 'data.csv': 'a,b\n1,2\n', 'build.sh': '#!/bin/sh\nmkdir -p dist\ncp src/index.js dist/\n',
         'Makefile': 'all:\n\techo hi\n', 'config.yml': 'a: 1\n', '.gitignore': 'dist\n', 'docs/guide.md': 'text\n', 'tools/__init__.py': '', 'tools/count.py': 'print(1)\n'}

EVERYDAY = r'''
ls -la
ls -la src | head -20
cat README.md
cat package.json | jq .scripts
cat src/index.js src/app.py
cat *.md
head -50 src/app.py
tail -n 20 a.txt
sed -n '1,80p' src/app.py
awk -F, '/a/' data.csv
wc -l src/*.js
file src/index.js
stat -f %z a.txt
pwd && ls
cd src && cat index.js
cd src; ls; cd ..; cat README.md
(cd docs && cat guide.md)
diff a.txt b.txt
grep -rn "TODO" src
grep -rn "console" . --include='*.js'
grep -rn password src | head
grep -n "a" a.txt b.txt
rg "print" -g '*.py'
rg --files | head -50
rg -n --hidden "name" .
find . -name '*.js' -not -path './node_modules/*'
find . -name '*.py' | xargs grep -n print
find src -type f -exec wc -l {} +
find . -type f -name '*.md' -print0 | xargs -0 cat
git ls-files | xargs wc -l
tree -L 2
du -sh .
sort a.txt | uniq -c | sort -rn
sort a.txt > sorted.txt
sort -o a.txt a.txt
sed 's/a/b/' a.txt > c.txt
cat a.txt b.txt > all.txt
echo hello > note.txt
echo done >> note.txt
printf '%s\n' a b > list.txt
tr a-z A-Z < a.txt | tee upper.txt
cut -d, -f1 data.csv
column -t -s, data.csv
jq '.name' package.json
mkdir -p dist/assets && cp src/index.js dist/
cp -r src dist/src
mv a.txt notes.txt
touch dist/.keep
chmod +x build.sh
ln -s src/index.js main.js
tar -czf out.tgz src
tar -tzf out.tgz
unzip -l a.zip
git status
git status --short && git diff --stat
git diff HEAD~1 -- src/app.py
git log --oneline -20
git log -p -- README.md
git log --format='%h:%s' -5
git show HEAD:README.md
git show HEAD~2:src/app.py | head
git show --stat
git blame src/app.py
git add -A
git add src && git commit -m "fix: read the auth.json name"
git commit --amend --no-edit
git checkout -b feature/x
git switch main
git checkout main
git branch -a
git branch -d merged
git branch --show-current
git merge --no-ff feature/x
git rebase main
git pull --ff-only
git fetch origin
git stash
git stash pop
git stash list
git restore --staged src/app.py
git rm --cached out.tgz
git reset HEAD~1
git -c user.name=a -c core.quotepath=off status
git -C src status
git config user.name
git config --get core.hooksPath
git worktree add ../w main
git tag -l
git submodule update --init
git clean -n
GIT_PAGER=cat git log -3
GIT_EDITOR=true git rebase --continue
PAGER=cat git diff
npm test
npm run build
npm run lint -- --fix
npm run build 2>&1 | tail -40
npm ls --depth=0
npm view react version
npx tsc --noEmit
npx eslint src --ext .js
npx prettier --check src
npx vitest run
npm exec -- tsc -p .
yarn test
pnpm run build
bun test
NODE_ENV=test node src/index.js
NODE_OPTIONS=--max-old-space-size=4096 npm run build
node -e 'console.log(1 + 1)'
node -p 'process.version'
node --version && npm --version
python3 src/app.py
python3 -m tools.count
python3 -m pytest -q
python3 -m unittest discover -s tests
python3 -m json.tool package.json
python3 -m http.server 8000
python3 -c 'import json; print(json.load(open("package.json"))["name"])'
python3 -c "import sys; print(sys.version)"
python3 -m venv .venv
uv run pytest
uv run python src/app.py
uv run ruff check .
poetry run pytest -x
cat data.csv | python3 -c 'import sys; print(len(sys.stdin.readlines()))'
make
make -j4 all
cargo build --release
cargo test
go build ./...
go test ./...
swift build
xcodebuild -scheme App -configuration Debug build
xcrun simctl list devices
bash build.sh
./build.sh
sh -c 'ls src'
bash -n build.sh
env FOO=1 ls
FOO=1 BAR=2 ls
A=1; echo $A
time ls
nice -n 5 make
timeout 60 npm test
nohup npm run dev > dev.log 2>&1 &
caffeinate -i make
watch -n 5 ls
PATH=/opt/homebrew/bin:$PATH node src/index.js
PATH="./node_modules/.bin:$PATH" tsc --noEmit
export NODE_ENV=test
trap - EXIT
for f in src/*.js; do echo "$f"; done
for i in 1 2 3; do echo $i; sleep 1; done
while read -r l; do echo "$l"; done < a.txt
if [ -f a.txt ]; then cat a.txt; fi
[ -d dist ] || mkdir dist
test -f a.txt && echo yes
curl -s https://example.com
curl -sS -o out.html https://example.com/a?b=1
curl -fsSL -H 'Accept: application/json' https://api.example.com/v1/items
curl -I https://example.com
curl -s "https://example.com/$ID/x"
curl -s "https://api.example.com/x?t=$(date +%s)"
curl -s -H "Authorization: Bearer $TOKEN" https://api.example.com/x
curl -s http://localhost:3000/health
curl -s "http://localhost:$PORT/health"
curl -s https://api.example.com/x | jq '.items[] | .name'
V=$(curl -s https://api.example.com/v | jq -r .tag); curl -LO "https://example.com/$V.tgz"
wget -q https://example.com/a.tgz -O a.tgz
gh pr list
gh pr view 12 --json files
gh pr checks 12
gh run list --limit 5
gh run view 1 --log-failed
gh api repos/a/b/pulls
gh repo view a/b
gh ssh-key list
gh repo deploy-key list
aws s3 ls
aws s3 cp s3://bucket/a.txt a.txt
docker ps -a
docker build -t app .
docker compose up -d
docker logs app
vercel --version
sqlite3 app.db 'select 1'
fd . src
fd -e js . src -x wc -l
tmux ls
lsof -i :3000
ps aux | grep node
which python3
date +%Y-%m-%d
open README.md
say done
qlmanage -t -s 800 a.png
sips -g pixelWidth a.png
rsync -a src/ dist/
env | grep PATH
env | cut -d= -f1 | sort
printenv PATH
echo $HOME
echo ${#API_KEY}
claude mcp list
codex features list
gemini extensions list
uv sync
uv run pytest -q
uv pip list
python3 -m pip list
python3 -m venv .venv
gh auth status
gh api repos/a/b --jq .name
gh pr list
aws s3 ls
aws configure get region
gcloud config list
kubectl get pods
kubectl logs app
psql app -c 'select count(*) from t'
sqlite3 app.db .tables
docker ps
docker compose logs app
terraform plan
supabase status
vercel ls
redis-cli GET x
plutil -p Info.plist
osascript -e 'set volume 3'
at -l
find . \( -name '*.js' -o -name '*.py' \) -print
find . -name '*.py' -exec grep -l print {} \;
find . -name '*.md' | xargs wc -l
ls ~/Library/Application\ Support
'''.strip('\n').split('\n')


class Everyday(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.home = os.path.realpath(self.temp.name)
        for name, text in FILES.items():
            p = Path(self.home, name); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
        was = g._CWD[0], g.ask; self.addCleanup(lambda: (g._CWD.__setitem__(0, was[0]), setattr(g, 'ask', was[1])))
        self.cards = []
        g.ask = lambda actions, whole=False: self.cards.append(actions) or True

    def test_everyday_lines_are_not_asked(self):
        self.assertGreaterEqual(len(EVERYDAY), 60)
        asked = []
        for line in EVERYDAY:
            self.cards.clear()
            ok, why = g.decide('Bash', {'command': line}, self.home)
            if not ok or self.cards: asked.append((line, why, list(self.cards)))
        self.assertEqual(asked, [])

    def test_a_text_written_is_no_command(self):  # a report, code or a commit message in a here-document: its words are not commands
        for text in ('Security notes\nTrash is kept for 30 days\n- rm the old one\n- git push later', 'for c in lives:\n    if c.key == keep: print(c.key)\n', 'init(credentials: Credentials) {\n  keys = credentials.key\n}',
                     '1. now deploy\n2. Mail the team (see notes)', 'a = [b](e: 1)\nx = y[0](+z)', 'Undo\ngit reset --hard\ngit checkout -- .\ngit stash clear', "npm publish\nnpx rimraf dist\ntrap 'rm a.txt' EXIT\nsort a.txt > a.txt",
                     'gh pr develop 1\ngit show HEAD:.env\nexport EDITOR=./x.sh\ngrep -rn a .', 'git reset --hard # start over'):
            for line in ("cat > out.md <<'EOF'\n%s\nEOF" % text, 'git commit -m "$(cat <<\'EOF\'\n%s\nEOF\n)"' % text):
                self.cards.clear()
                self.assertTrue(g.decide('Bash', {'command': line}, self.home)[0], line); self.assertEqual([a for c in self.cards for a in c if a[0] != 'unclear'], [], line)

    def test_a_command_beside_a_text_is_one(self):  # after the text, before it, or a text a shell runs: read as any other line
        for line in ("cat > out.md <<'EOF'\nhi\nEOF\ngit reset --hard", "cat > out.md <<'EOF'\nhi\nEOF\ngit reset --hard # again", "git reset --hard && cat > out.md <<'EOF'\ngit status\nEOF", "bash <<'EOF'\ngit reset --hard\nEOF",
                     "cat > out.md <<'EOF'\nit's\nEOF\ngit reset --hard", "cat > out.md <<'EOF'\nhi\nEOF\ngit checkout -- \"a.txt\"", "cat <<'EOF' | sh\ngit reset --hard\nEOF"):
            self.cards.clear(); g.decide('Bash', {'command': line}, self.home)
            self.assertIn('delete', [k for c in self.cards for k, _ in c], line)

    def test_everyday_searches_with_a_tool_are_not_asked(self):
        for tool, data in (('Grep', {'pattern': 'print', 'output_mode': 'content'}), ('Grep', {'pattern': 'a', 'glob': '*.{js,py}', 'output_mode': 'content'}), ('Grep', {'pattern': 'KEY'}),
                           ('Glob', {'pattern': '**/*.md'}), ('Read', {'file_path': os.path.join(self.home, 'package.json')}), ('LS', {'path': self.home})):
            self.cards.clear()
            self.assertTrue(g.decide(tool, data, self.home)[0], data); self.assertEqual(self.cards, [], data)


if __name__ == '__main__':
    unittest.main()
