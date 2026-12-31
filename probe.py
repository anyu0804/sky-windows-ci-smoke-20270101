import json, os, pathlib, queue, subprocess, sys, tempfile, threading, time

bins = pathlib.Path(sys.argv[1]).resolve()
# Do not pass repository or CI service credentials to the candidate process.
keys = ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','PATHEXT')
baseenv = {k:os.environ[k] for k in keys if k in os.environ}

class Rpc:
    def __init__(self, executable, args=(), extra=None):
        self.env = dict(baseenv, **(extra or {}))
        self.p = subprocess.Popen([str(executable), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', env=self.env)
        self.q = queue.Queue()
        self.n = 0
        def reader():
            for line in self.p.stdout:
                try: self.q.put(json.loads(line))
                except ValueError: pass
            self.q.put(None)
        threading.Thread(target=reader, daemon=True).start()
    def send(self, body):
        self.p.stdin.write(json.dumps(body)+'\n'); self.p.stdin.flush()
    def call(self, method, params=None, mcp=False):
        self.n += 1
        self.send(dict({'jsonrpc':'2.0'} if mcp else {},id=self.n,method=method,params=params or {}))
        expiry=time.monotonic()+20
        while time.monotonic()<expiry:
            r=self.q.get(timeout=max(.1,expiry-time.monotonic()))
            if r is None: raise RuntimeError('Candidate exited during '+method)
            if r.get('id')==self.n: return r
        raise TimeoutError(method)
    def close(self):
        try: self.p.stdin.close(); self.p.wait(timeout=10)
        except Exception: self.p.kill(); self.p.wait(timeout=5)
        return self.p.returncode

with tempfile.TemporaryDirectory(prefix='sky-lab-') as td:
    td=pathlib.Path(td)
    env={'CODEX_HOME':str(td/'home'), 'CUA_REPL_ENABLED_SURFACES':'computer', 'CUA_REPL_NODE_REPL_PATH':str(bins/'node_repl.exe'), 'OAI_SKY_WINDOWS_BIN':str(bins/'sky_windows.exe')}
    rpc=Rpc(bins/'cua_repl.exe',extra=env)
    try:
        r=rpc.call('initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'synthetic-ci','version':'1.0'}},True)
        assert 'result' in r, 'MCP initialize failed'
        rpc.send({'jsonrpc':'2.0','method':'notifications/initialized'})
        r=rpc.call('tools/list',mcp=True)
        tools=[t['name'] for t in r['result']['tools']]
        assert tools, 'No MCP tools'
        print('MCP_HANDSHAKE PASS; tools:',', '.join(tools))
    finally:
        print('MCP_PROCESS_EXIT',rpc.close())
    # Start a harmless WinForms window. Its text contains no private information.
    fixture=td/'fixture.ps1'
    fixture.write_text('''Add-Type -AssemblyName System.Windows.Forms
$f=New-Object Windows.Forms.Form
$f.Text="SKY-CI-SYNTHETIC-FIXTURE"
$f.Width=380; $f.Height=200
$t=New-Object Windows.Forms.TextBox
$t.Text="Synthetic input"; $t.Width=300; $t.Location=New-Object System.Drawing.Point(20,20)
$f.Controls.Add($t)
[void]$f.ShowDialog()
''',encoding='utf-8')
    proc=subprocess.Popen(['powershell.exe','-NoProfile','-STA','-File',str(fixture)],env=baseenv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        if proc.poll() is not None:
            print('NATIVE_GUI SKIP: fixture failed to open'); sys.exit(0)
        rpc=Rpc(bins/'sky_windows.exe',extra={'CODEX_HOME':env['CODEX_HOME']})
        try:
            winlist=rpc.call('list_windows')
            assert winlist.get('ok') is True,'Native inventory failed'
            windows=winlist['result']
            fixture_windows=[w for w in windows if 'SKY-CI-SYNTHETIC-FIXTURE' in str(w.get('title',''))]
            if not fixture_windows:
                print('NATIVE_GUI SKIP: interactive fixture unavailable'); sys.exit(0)
            assert len(fixture_windows)==1,'Ambiguous fixture'
            r=rpc.call('get_window_state',{'window':{'id':fixture_windows[0]['id']},'include_text':True,'include_screenshot':True})
            assert r.get('ok') is True,'Fixture capture failed'
            v=r['result']; acc=v.get('accessibility',{}); shots=v.get('screenshots',[])
            assert 'Synthetic input' in json.dumps(acc), 'Fixture text not observed'
            assert shots and shots[0].get('width',0)>0 and shots[0].get('height',0)>0,'Fixture screenshot missing'
            print('NATIVE_GUI PASS: synthetic window text and screenshot dimensions verified; no screen content exported')
        finally:
            rpc.close()
    finally:
        proc.terminate(); proc.wait(timeout=5)
