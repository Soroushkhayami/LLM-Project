"""Run the shared mini_dev comparison. Outputs and credentials stay outside the repository."""
import argparse
import asyncio
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("VAKRA_ADVANCED", "~/LLM-Project/vakra-advanced")).expanduser().resolve()
V = ROOT/"vendor/vakra"
SPLIT = ROOT/"data/splits/mini_dev/capability_4_multiturn"
OUT = Path.home()/"vakra4-k40-paired-v1"
MODEL = "Qwen/Qwen2.5-7B-Instruct-AWQ"
MODES = ("baseline","improved")


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def save(path,data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str)+"\n")
    temp.replace(path)


def prepare():
    py = V/".venv/bin/python"
    if not py.is_file():
        sys.exit(f"Missing environment at {py}")
    cmd = [str(py),"-Bu",str(HERE/"run.py"),*sys.argv[1:]]
    if Path(sys.prefix).resolve()!=py.parent.parent.resolve():
        os.execv(cmd[0],cmd)
    if subprocess.run(["docker","info"],capture_output=True).returncode:
        if os.getenv("SUBTASK4_SG"):
            sys.exit("Docker unavailable. Check group membership.")
        os.environ["SUBTASK4_SG"]="1"
        os.execlp("sg","sg","docker","-c",shlex.join(cmd))
    container="capability_4_multiturn"
    state=subprocess.check_output(["docker","inspect","-f","{{.State.Running}}",container],text=True)
    if state.strip()!="true":
        subprocess.run(["docker","start",container],check=True)
    print("Waiting for both capability 4 services (up to five minutes).")
    deadline=time.monotonic()+300
    for port in (8000,8001):
        while subprocess.run(["docker","exec",container,"curl","-sf","-m","4",
                              f"http://localhost:{port}/openapi.json"],capture_output=True).returncode:
            if time.monotonic()>=deadline:
                sys.exit(f"Container service {port} is not ready. Check Docker logs.")
            time.sleep(3)
    os.chdir(V)
    sys.path.insert(0,str(V))
    os.environ.update(CAPABILITY_4_DIR=str(SPLIT),AGENT_TIMEOUT_SECONDS="300")
    from mcp.types import Tool
    sample=Tool(name="probe",inputSchema={"type":"object"})
    if not hasattr(sample,"inputSchema") and hasattr(sample,"input_schema"):
        Tool.inputSchema=property(lambda t:t.input_schema)
    if not getattr(sample,"inputSchema",None):
        sys.exit("MCP schema check failed.")


def connect():
    from dotenv import dotenv_values
    from urllib.parse import urlsplit
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/"model.env"
        subprocess.run(["bash",str(ROOT/"docker/set_model.sh")],check=True,
                       env=dict(os.environ,VAKRA_ENV=str(f)))
        env=dotenv_values(f,interpolate=False)
    if env.get("MODEL")!=MODEL:
        sys.exit("Expected "+MODEL+". Check the model in Colab.")
    url=urlsplit(env["OPENAI_BASE_URL"])
    if url.scheme!="https" or not (url.hostname or "").endswith(".trycloudflare.com") or url.path!="/v1":
        sys.exit("Check the temporary Colab URL.")
    os.environ.update({k:env[k] for k in ("MODEL","OPENAI_API_KEY","OPENAI_BASE_URL")})
    os.environ["OPENAI_API_BASE"]=env["OPENAI_BASE_URL"]


def check_inputs():
    manifest=read(ROOT/"eval/splits.json")["mini_dev"]["capability_4_multiturn"]
    ids={r["domain"]:r["uuid"] for r in manifest}
    if len(manifest)!=25 or len(set(ids.values()))!=25:
        sys.exit("Expected 25 unique mini_dev domains and IDs.")
    digest=hashlib.sha256()
    files=sorted((SPLIT/"input").glob("*.json"))
    if set(ids)!={p.stem for p in files}:
        sys.exit("Domain mismatch.")
    for p in files:
        r,=read(p)
        if r["uuid"]!=ids[p.stem] or "answer" in r["dialogue"]["turns"][-1]:
            sys.exit("Check the split at "+p.name)
        digest.update(p.name.encode())
        digest.update(p.read_bytes())
    config=dict(model=MODEL,split="mini_dev",capability=4,top_k=40,temperature=0,
                agent_timeout_s=300,iterations="upstream default",ids=ids,
                input_sha256=digest.hexdigest(),
                code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                    [HERE/"run.py",HERE/"policy.py",V/"benchmark_runner.py",V/"agents/agent_interface.py"]})
    if config["input_sha256"] != "961faa8b849609e64ae97b91148c60e8ff0258b659b8673d05d44203589a5cb5":
        sys.exit("This mini_dev split differs from the K=10 pilot. Check input files before comparing.")
    path=OUT/"config.json"
    if path.exists() and read(path)!=config:
        sys.exit("Configuration changed. Previous results preserved. Use a separate output directory.")
    save(path,config)
    return ids


def pending(mode,ids):
    remaining=[]
    for d,uid in sorted(ids.items()):
        p=OUT/mode/(d+".json")
        if not p.exists():
            remaining.append(d)
        elif read(p)[0]["uuid"]!=uid:
            sys.exit("Unexpected checkpoint at "+str(p))
    return remaining


def transport(error):
    s=str(error).lower()
    return any(x in s for x in ("connection error","apiconnection","authenticationerror","apitimeout",
            "unauthorized","cloudflare","error code: 401","error code: 429","error code: 502",
            "error code: 503","error code: 504","error code: 524","error code: 530"))


async def run(modes,ids):
    import benchmark_runner as br
    from policy import guarded_factory, source_rule
    items,_=br.load_benchmark_data(capability_id=4)
    if len(items)!=25 or {i.domain:i.uuid for i in items}!=ids:
        sys.exit("Runner loaded a different dataset.")
    items={i.domain:i for i in items}
    cfg=br.load_mcp_config(br.DEFAULT_MCP_CONFIG)[4]
    model=br.create_llm(provider="openai",model=MODEL,temperature=0.0)
    original=br._get_agent
    for mode in modes:
        dest=OUT/mode
        dest.mkdir(exist_ok=True)
        streak=0
        for d in pending(mode,ids):
            item=items[d]
            temp=Path(tempfile.mkdtemp(prefix=d+"-",dir=dest))
            print(f"Starting {mode} / {d}",flush=True)
            trace={"rule":"ORIGINAL"}
            if mode=="improved":
                t=time.monotonic()
                trace["rule"]=await asyncio.wait_for(source_rule(model,item.query,item.additional_instructions),60)
                trace["policy_seconds"]=round(time.monotonic()-t,3)
                br._get_agent=guarded_factory(original,model,item,trace)
            log=br.CapabilityLogger(4,temp/"run.log")
            try:
                results=await br.run_benchmark_for_domain(domain=d,items=[item],cfg=cfg,
                    capability_id=4,llm=model,top_k_tools=40,max_iterations=None,tlog=log)
            finally:
                br._get_agent=original
                log.close()
            if len(results)!=1 or results[0].uuid!=ids[d] or results[0].domain!=d:
                sys.exit("Incomplete result. Check the container and resume.")
            r=results[0]
            if mode=="improved":
                r.shortlisted_tools=trace.get("offered",[])
            br.save_results_ground_truth(results,temp)
            br.save_tools_log(results,temp)
            save(temp/"trace.json",trace)
            if transport(r.error):
                sys.exit("Transport error. Restore Colab and rerun. Attempt retained separately.")
            record=read(temp/(d+".json"))
            record[0]["decision"]={k:v for k,v in trace.items() if k not in ("draft","offered")}
            save(dest/(d+".json"),record)
            ok=r.status=="success"
            streak=0 if ok else streak+1
            print(f"RECORDED {mode} {25-len(pending(mode,ids))}/25 {d} {r.status} {r.duration_s:.1f}s")
            if streak>=3 and pending(mode,ids):
                sys.exit("Paused after three consecutive failures. Inspect logs, then resume.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["both","baseline","improved","status","report","check"])
    mode=parser.parse_args().mode
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    print("Private output:",OUT,flush=True)
    if mode=="status":
        ids=read(OUT/"config.json")["ids"]
        for m in MODES:
            print(m,25-len(pending(m,ids)),"/ 25 recorded")
        return
    with (OUT/".lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Already running.")
        ids=check_inputs()
        modes=MODES if mode=="both" else (mode,)
        if mode not in ("report","check") and any(pending(m,ids) for m in modes):
            prepare()
            connect()
            logging.basicConfig(level=logging.WARNING)
            asyncio.run(run(modes,ids))
        if mode=="check":
            print("25 mini_dev inputs verified.")
        elif all(not pending(m,ids) for m in MODES):
            from score import report
            report(OUT,SPLIT,ids,HERE)
        else:
            print("Comparison needs both arms. Resume with both.")


if __name__=="__main__":
    main()
