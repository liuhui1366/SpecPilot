"""Loopback web console. Run with python app.py."""
import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from agent import Store, advance, clarify, start
from domain import ROOT
from orders import confirm
from intent import propose

def public(s):
    return {**{k:v for k,v in s.items() if k!="data"}, "spec":s["data"]["spec"]}

class Handler(BaseHTTPRequestHandler):
    def send(self,status,body,mime="application/json"):
        if mime=="application/json":
            body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path in ("/","/app.js","/app.css"):
            name,mime={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/app.css":("app.css","text/css")}[self.path]
            self.send(200,(ROOT/"static"/name).read_bytes(),mime)
        elif self.path=="/api/tasks":
            self.send(200,self.server.store.recent())
        elif re.fullmatch(r"/api/tasks/[a-f0-9]{32}",self.path):
            try:
                self.send(200,public(self.server.store.get(self.path.split("/")[-1])))
            except KeyError:
                self.send(404,{"error":"任务不存在"})
        else:
            self.send(404,{"error":"未知路径"})
    def do_POST(self):
        store=self.server.store
        try:
            origin=self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                return self.send(403,{"error":"请求来源无效"})
            if self.headers.get_content_type()!="application/json":
                return self.send(415,{"error":"需要 JSON"})
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=16384:
                raise ValueError("请求大小无效")
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                raise ValueError("需要 JSON 对象")
            if self.path=="/api/tasks":
                s=start(store,self.server.dataset,data.get("request",""),data.get("policy","offline"),data.get("logs","available"))
            else:
                match=re.fullmatch(r"/api/tasks/([a-f0-9]{32})/(step|clarify|propose|confirm)",self.path)
                if not match:
                    return self.send(404,{"error":"未知路径"})
                task,action=match.groups()
                s=store.get(task)
                if action=="step":
                    advance(store,s)
                elif action=="clarify":
                    clarify(store,s,data.get("request",""))
                elif action=="propose":
                    propose(store,s)
                else:
                    s=confirm(store,task)
            self.send(200,public(s))
        except KeyError as e:
            self.send(404,{"error":str(e)})
        except (TypeError,ValueError) as e:
            self.send(400,{"error":str(e)})
        except RuntimeError as e:
            self.send(409,{"error":str(e)})
        except Exception as e:
            self.log_error("%s: %s",type(e).__name__,e)
            self.send(502,{"error":f"{type(e).__name__}：执行失败，已保存检查点。请检查模型或 Java 服务后重试。"})
if __name__=="__main__":
    from pathlib import Path
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--data",type=Path,default=ROOT/"data")
    parser.add_argument("--state",type=Path,default=ROOT/".runtime")
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    server.store=Store(args.state.resolve())
    server.dataset=args.data
    print(f"SpecPilot http://127.0.0.1:{args.port}",flush=True)
    server.serve_forever()

