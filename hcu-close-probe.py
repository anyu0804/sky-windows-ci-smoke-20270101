"""Disposable hosted Windows only. No real user data. No screenshot bytes in logs."""
import base64, ctypes, io, json, os, pathlib, queue, re, socket, subprocess, sys, tempfile, threading, time
from PIL import Image, ImageGrab
ROOT=pathlib.Path(__file__).resolve().parent
EXE=pathlib.Path(sys.argv[1]).resolve()
MARK=(241,19,167)
TITLE="HCU Synthetic Fixture 20270101"
TXT="\u9694\u79bb\u6d4b\u8bd5\uff1a\u4e2d\u6587\u8f93\u5165"
def out(s): print(s,flush=True)
def check(v,label):
    if not v: raise AssertionError(label)
    out("PASS "+label)
def wait_for(fn,seconds=8):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            v=fn()
            if v: return v
        except (OSError,ValueError): pass
        time.sleep(.15)
    return None
def read_state(root):
    try: return json.loads((root/"state.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): return {}
def marker(im):
    # Sample a four-pixel grid, robust to resizing. Unique synthetic color.
    im=im.convert("RGB"); w,h=im.size
    if w<100 or h<100:return None
    pix=im.load()
    hits=[(x,y) for y in range(0,h,4) for x in range(0,w,4)
          if sum(abs(pix[x,y][i]-MARK[i]) for i in range(3))<24]
    if len(hits)<15:return None
    return (sum(x for x,y in hits)//len(hits),sum(y for x,y in hits)//len(hits))
def screen():
    try:return ImageGrab.grab()
    except OSError:return None
class MCP:
    def __init__(self):
        self.p=subprocess.Popen([str(EXE),"mcp"], stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,encoding="utf-8",bufsize=1)
        self.q=queue.Queue(); self.i=0
        def pump():
            for line in self.p.stdout:
                try: self.q.put(json.loads(line))
                except ValueError: pass
            self.q.put(None)
        threading.Thread(target=pump,daemon=True).start()
    def call(self,method,params):
        self.i+=1
        self.p.stdin.write(json.dumps({"jsonrpc":"2.0","id":self.i,"method":method,"params":params})+"\n");self.p.stdin.flush()
        deadline=time.monotonic()+45
        while True:
            r=self.q.get(timeout=max(.1,deadline-time.monotonic()))
            if r is None: raise RuntimeError("MCP process exited")
            if r.get("id")==self.i:
                if "error" in r: raise RuntimeError("JSONRPC error "+str(r["error"].get("code")))
                return r["result"]
    def tool(self,name,args):
        r=self.call("tools/call",{"name":name,"arguments":args})
        strings=[x.get("text","") for x in r.get("content",[]) if x.get("type")=="text"]
        text="\n".join(strings)
        status={}
        for line in text.splitlines():
            try:
                j=json.loads(line)
                if isinstance(j,dict) and "ok" in j: status=j; break
            except ValueError: pass
        imgs=[x for x in r.get("content",[]) if x.get("type")=="image"]
        out("TOOL "+name+" "+str(args.get("mode",args.get("actions",[{}])[0].get("type",""))) + " code="+str(status.get("code",""))+" ok="+str(status.get("ok"))+" isError="+str(r.get("isError",False))+" input_emitted="+str(status.get("input_emitted"))+" images="+str(len(imgs)))
        return (status,text,imgs)
    def close(self):
        self.p.stdin.close()
        try: self.p.wait(timeout=8);out("MCP_EXIT "+str(self.p.returncode))
        except subprocess.TimeoutExpired: self.p.terminate();self.p.wait(timeout=8);out("MCP_FORCED_TERMINATE")
def ok(resp):return resp[0].get("ok") is True
def image(resp):
    if not resp[2]:return None
    try:return Image.open(io.BytesIO(base64.b64decode(resp[2][0]["data"]))).copy()
    except (OSError,ValueError,KeyError):return None
def ref(text,kind,needle=None):
    lines=text.splitlines()
    if needle: lines=[x for x in lines if needle in x]
    for l in lines:
        m=re.search(r"\b"+kind+r"[1-9][0-9]*\b",l)
        if m:return m.group()
    return None
def main():
    # positive WFP control, deliberately local only
    out("LOOPBACK_CONTROL_PID "+str(os.getpid()))
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));s.listen(1)
        with socket.create_connection(s.getsockname(),timeout=3) as c:
            conn,_=s.accept();conn.close()
    root=pathlib.Path(tempfile.mkdtemp(prefix="hcu-fixture-"))
    fixture=subprocess.Popen(["pwsh","-NoProfile","-STA","-File",str(ROOT/"hcu-fixture.ps1"),"-Root",str(root)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    m=None
    try:
        st=wait_for(lambda:read_state(root).get("mainHandle"),10)
        fg=ctypes.windll.user32.GetForegroundWindow;fg.restype=ctypes.c_void_p
        original=screen()
        visible=bool(st and original is not None and marker(original) and fg()==st)
        out("GUI_PREFLIGHT fixture_handle="+str(bool(st))+" foreground="+str(bool(st and fg()==st))+" marker="+str(bool(original and marker(original)))+" passed="+str(visible))
        m=MCP()
        init=m.call("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"hcu-isolation","version":"1"}})
        check(init["serverInfo"]["name"]=="computer-use","MCP initialization")
        check([x["name"] for x in m.call("tools/list",{})["tools"]]==["AX","GUI"],"MCP exact tool list")
        apps=m.tool("AX",{"mode":"apps"})
        shot=m.tool("GUI",{"actions":[{"type":"screenshot"}]})
        im=image(shot)
        if im:out("SCREENSHOT_DIMENSIONS "+str(im.size))
        if not visible:
            out("GUI_INPUT_SKIPPED independent desktop preflight did not pass")
            time.sleep(30)
            return 0
        check(ok(apps),"AX apps on interactive desktop")
        w=ref(apps[1],"w",TITLE)
        check(w is not None,"AX fixture window identity")
        check(ok(shot) and im is not None and marker(im) is not None,"GUI real screenshot includes synthetic marker")
        r=m.tool("AX",{"mode":"find","window_ref":w,"query":{"name_equals":"HCU Unique Text Field"}})
        er=ref(r[1],"r")
        check(ok(r) and er is not None,"AX named textbox reference")
        t=m.tool("AX",{"mode":"act","window_ref":w,"actions":[{"type":"type","ref":er,"text":TXT}]})
        check(ok(t) and wait_for(lambda:read_state(root).get("text")==TXT),"Chinese input verified by fixture")
        r=m.tool("AX",{"mode":"find","window_ref":w,"query":{"name_equals":"HCU Unique Button"}})
        br=ref(r[1],"r")
        check(ok(r) and br is not None,"AX named button reference")
        action=m.tool("AX",{"mode":"act","window_ref":w,"actions":[{"type":"click","ref":br}]})
        check(ok(action) and wait_for(lambda:read_state(root).get("clicks")==1),"AX click verified by fixture")
        s=m.tool("GUI",{"actions":[{"type":"screenshot"}]})
        image_s=image(s); p=marker(image_s) if image_s else None
        check(ok(s) and p is not None,"GUI current marker coordinates")
        click=m.tool("GUI",{"actions":[{"type":"click","x":p[0],"y":p[1]}]})
        check(ok(click) and wait_for(lambda:read_state(root).get("clicks")==2),"GUI pixel click verified by fixture")
        s=m.tool("GUI",{"actions":[{"type":"screenshot"}]})
        image_s=image(s); p=marker(image_s) if image_s else None
        check(ok(s) and p is not None,"GUI fresh frame before stale-input challenge")
        (root/"cover").touch()
        def covered():
            v=read_state(root); ss=screen()
            return v.get("overlayShown") and fg()==v.get("overlayHandle") and ss is not None and marker(ss) is None
        check(wait_for(covered),"Independent overlay moved to foreground")
        changed=m.tool("GUI",{"actions":[{"type":"click","x":p[0],"y":p[1]}]})
        time.sleep(.5)
        st2=read_state(root)
        check(changed[0].get("ok") is False and changed[0].get("input_emitted") is False and st2.get("clicks")==2 and st2.get("overlayClicks")==0,"stale GUI frame rejected with no physical click")
        apps=m.tool("AX",{"mode":"apps"})
        cover=ref(apps[1],"w","HCU Synthetic Cover 20270101")
        main=ref(apps[1],"w",TITLE)
        check(ok(apps) and cover and main and cover!=main,"fresh explicit window refs")
        result=m.tool("AX",{"mode":"act","observe":"tree","actions":[
            {"type":"close","ref":cover},
            {"type":"wait","window":"HCU Synthetic Cover 20270101","gone":True,"timeout_ms":3000},
            {"type":"activate","ref":main}]})
        fields=result[0]
        out("CLOSE_SWITCH_RESULT "+json.dumps({k:fields.get(k) for k in ("ok","code","completed","requested","input_emitted")}))
        check(wait_for(lambda:not ctypes.windll.user32.IsWindow(st2["overlayHandle"])),"cover physically closed")
        if sys.argv[2]=="baseline":
            check(fields.get("ok") is False and fields.get("code")=="window_changed" and fields.get("completed")==2,"baseline fails precisely before activation")
            out("CLOSE_SWITCH_BASELINE_VERIFIED")
        else:
            check(ok(result) and fields.get("completed")==3,"patched close/wait/activate batch completed")
            check(wait_for(lambda:fg()==st2["mainHandle"]),"main window physically focused")
            r=m.tool("AX",{"mode":"find","window_ref":main,"query":{"name_equals":"HCU Unique Button"}})
            br=ref(r[1],"r")
            check(ok(r) and br,"destination AX target fresh")
            press=m.tool("AX",{"mode":"act","window_ref":main,"actions":[{"type":"click","ref":br}]})
            check(ok(press) and wait_for(lambda:read_state(root).get("clicks")==3),"destination button physically clicked exactly once")
            out("CLOSE_SWITCH_PATCH_VERIFIED")
        return 0
    finally:
        if m: m.close()
        (root/"stop").touch()
        try:fixture.wait(timeout=5)
        except subprocess.TimeoutExpired:fixture.terminate();fixture.wait(timeout=8)
if __name__=="__main__":
    try:sys.exit(main())
    except Exception as e:
        out("PROBE_FAILURE "+type(e).__name__+" "+str(e)[:200]);sys.exit(1)
