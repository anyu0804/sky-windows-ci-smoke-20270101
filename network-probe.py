import json, os, pathlib, queue, socket, subprocess, sys, tempfile, threading, time
bins = pathlib.Path(sys.argv[1]).resolve()
keys = ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','PATHEXT')
env = {k:os.environ[k] for k in keys if k in os.environ}
# Positive sensor control: exchange a byte only over loopback.
with socket.socket() as s:
    s.bind(('127.0.0.1',0)); s.listen(1)
    with socket.create_connection(s.getsockname(),timeout=2) as c:
        conn,_=s.accept()
        with conn:
            c.sendall(b'x'); assert conn.recv(1)==b'x'
print('LOOPBACK_CONTROL_PID',os.getpid(),flush=True)
class Rpc:
    def __init__(self, binary, e):
        self.p=subprocess.Popen([str(bins/binary)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',env=e)
        self.q=queue.Queue(); self.n=0
        def reader():
            for line in self.p.stdout:
                try:self.q.put(json.loads(line))
                except ValueError:pass
            self.q.put(None)
        threading.Thread(target=reader,daemon=True).start()
    def send(self,body):
        self.p.stdin.write(json.dumps(body)+'\n');self.p.stdin.flush()
    def call(self,method,params=None,mcp=False):
        self.n+=1; self.send(dict({'jsonrpc':'2.0'} if mcp else {},id=self.n,method=method,params=params or {}))
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            r=self.q.get(timeout=max(.1,deadline-time.monotonic()))
            if r is None:raise RuntimeError('process exited')
            if r.get('id')==self.n:return r
        raise TimeoutError(method)
    def close(self):
        try:self.p.stdin.close(); self.p.wait(timeout=10)
        except Exception:self.p.kill();self.p.wait(timeout=5)
with tempfile.TemporaryDirectory(prefix='sky-net-ci-') as t:
    home=str(pathlib.Path(t)/'home')
    cfg=dict(env,CODEX_HOME=home,CUA_REPL_ENABLED_SURFACES='computer',CUA_REPL_NODE_REPL_PATH=str(bins/'node_repl.exe'), OAI_SKY_WINDOWS_BIN=str(bins/'sky_windows.exe'))
    a=Rpc('cua_repl.exe',cfg); b=None
    try:
        r=a.call('initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'synthetic-ci','version':'1'}},True); assert 'result' in r
        a.send({'jsonrpc':'2.0','method':'notifications/initialized'})
        r=a.call('tools/list',mcp=True); assert r['result']['tools']
        print('MCP_INITIALIZE PASS',flush=True)
        try:
            r=a.call('tools/call',{'name':'js','arguments':{'code':'console.log("synthetic-network-observation")'}},True)
            print('MCP_BENIGN_CALL', 'PASS' if 'result' in r and not r['result'].get('isError') else 'FAIL',flush=True)
        except Exception as e:
            print('MCP_BENIGN_CALL FAIL',type(e).__name__,flush=True)
        b=Rpc('sky_windows.exe',dict(env,CODEX_HOME=home))
        r=b.call('service_info'); assert r.get('ok') is True
        r=b.call('list_windows'); assert r.get('ok') is True
        print('NATIVE_SERVICE_INFO_AND_INVENTORY PASS',flush=True)
        # No screenshot, typing, data access, credentials, or external URL is used.
        time.sleep(30)
        print('IDLE_WINDOW_SECONDS 30',flush=True)
    finally:
        if b:b.close()
        a.close()
