"""Fast-forward updates for Git installations, applied after Studio exits."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import uuid
import webbrowser
import zipfile

_VERSION_FILE = Path(__file__).with_name("VERSION.txt")
VERSION = _VERSION_FILE.read_text(encoding="ascii").strip() if _VERSION_FILE.is_file() else "2.0.0"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(args, root, timeout=45, check=True):
    result = subprocess.run(args, cwd=root, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=timeout,
                            stdin=subprocess.DEVNULL, creationflags=FLAGS,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
    if check and result.returncode:
        # Git can echo a remote URL with embedded credentials.
        message = re.sub(r'\b(?:https?|ssh)://\S+', '[repository]', result.stderr.strip())
        raise ValueError(message[-1000:] if message else "Git or dependency check failed.")
    return result


def git(root, *args, **options):
    return run(["git", *args], root, **options).stdout.strip()


def repository(root):
    location=git(root, "rev-parse", "--show-toplevel",check=False)
    if not location or Path(location).resolve() != root.resolve():
        raise ValueError("Open Studio from the root of its Git clone.")
    branch = git(root, "symbolic-ref", "--short", "HEAD", check=False)
    if not branch:
        raise ValueError("Switch to the tracked application branch in GitHub Desktop.")
    remote = git(root, "config", "--get", f"branch.{branch}.remote", check=False)
    ref = git(root, "config", "--get", f"branch.{branch}.merge", check=False)
    if not remote or remote == "." or remote.startswith("-") or not ref.startswith("refs/heads/"):
        raise ValueError("Configure an upstream branch for this Git clone.")
    return branch, remote, ref


def revision(root, ref="HEAD"):
    return git(root, "rev-parse", "--verify", ref+"^{commit}")


def installed_version(root, ref):
    data = git(root, "show", ref+":VERSION.txt", check=False)
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-.][\w.-]+)?", data):
        return data
    return "Version not declared"


def check_update(root):
    branch, remote, ref = repository(root)
    before = revision(root)
    git(root, "fetch", "--no-tags", "--", remote, ref, timeout=60)
    after = revision(root, "FETCH_HEAD")
    return dict(branch=branch, before=before, after=after, checked=time.time(),
                current=installed_version(root,before), latest=installed_version(root,after),
                available=before!=after and ancestor(root,before,after),
                notes=git(root,"log","-12","--format=%h %s",f"{before}..{after}")[:4000],
                dirty=bool(git(root,"status","--porcelain","--untracked-files=all")),
                diverged=before!=after and not ancestor(root,before,after))


def ancestor(root, before, after):
    return run(["git","merge-base","--is-ancestor",before,after],root,check=False).returncode==0


def guard(root, branch, before, after):
    current,_,_=repository(root)
    if current!=branch or revision(root)!=before:
        raise ValueError("The branch changed since the update check. Check again.")
    for marker in ("MERGE_HEAD","CHERRY_PICK_HEAD","REVERT_HEAD","rebase-merge","rebase-apply"):
        path=Path(git(root,"rev-parse","--git-path",marker))
        if (root/path).exists():raise ValueError("Finish the Git operation before installing.")
    if git(root,"status","--porcelain","--untracked-files=all"):
        raise ValueError("Commit or resolve local changes in GitHub Desktop before updating.")
    if before==after or not ancestor(root,before,after):
        raise ValueError("The checked update cannot be applied as a fast-forward.")


def protect_paths(root,data,before,after):
    private={"exports","screenshots","recordings","sounds","sound-library","reference-images",
             "image-reveals","projects","models","ai","cache"}
    relative=None
    if data.resolve().is_relative_to(root.resolve()):
        relative=data.resolve().relative_to(root.resolve())
    changed=subprocess.check_output(["git","diff","--name-only","-z",before,after],cwd=root,
                                    creationflags=FLAGS,timeout=25).decode("utf-8","replace")
    for name in filter(None,changed.split("\0")):
        path=Path(name)
        if (path.parts[0].lower() in private or
                path.suffix.lower() in {".sqlite",".sqlite3",".db",".mp4",".mkv",".mov",".webm",".m4v",".gguf"} or
                relative is not None and path.is_relative_to(relative)):
            raise ValueError("The checked update modifies a personal-data path. Review it in GitHub Desktop.")


def write_status(path, **fields):
    temp=path.with_suffix(".partial")
    temp.write_text(json.dumps(fields),encoding="utf-8")
    temp.replace(path)


def prepare(root, data, plan, port):
    guard(root,plan["branch"],plan["before"],plan["after"])
    protect_paths(root,data,plan["before"],plan["after"])
    folder=data/"updates"
    folder.mkdir(parents=True,exist_ok=True)
    job=folder/uuid.uuid4().hex
    job.mkdir()
    shutil.copyfile(Path(__file__),job/"updater.py")
    details={**plan,"root":str(root),"port":port}
    (job/"plan.json").write_text(json.dumps(details),encoding="utf-8")
    write_status(folder/"status.json",state="pending",message="Waiting for Studio to shut down.")
    subprocess.Popen([sys.executable,str(job/"updater.py"),str(job)],cwd=job,
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                     creationflags=FLAGS|getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
    return job


def check_candidate(root,before,after,report):
    with tempfile.TemporaryDirectory(prefix="playthru-update-") as tmp:
        staged=Path(tmp)
        archive=staged/"app.zip"
        git(root,"archive","--format=zip","-o",str(archive),after)
        with zipfile.ZipFile(archive) as package:
            for entry in package.infolist():
                destination=(staged/entry.filename).resolve()
                if not destination.is_relative_to(staged):raise ValueError("Invalid path in the update.")
            package.extractall(staged)
        for name in ("requirements.txt","requirements-ai.txt"):
            if name=="requirements-ai.txt" and importlib.util.find_spec("faster_whisper") is None:continue
            requirements=staged/name
            old=git(root,"show",before+":"+name,check=False)
            if requirements.exists() and requirements.read_text(encoding="utf-8").strip()!=old:
                report("Installing changed Python requirements.")
                run([sys.executable,"-m","pip","install","--disable-pip-version-check","-r",name],staged,300)
        report("Checking staged application dependencies.")
        run([sys.executable,"studio.py","--check-core"],staged,60)


def start_studio(root, port, job):
    with (job/"startup.log").open("ab") as log:
        process=subprocess.Popen([sys.executable,"-u","studio.py","--port",str(port),"--no-browser"],cwd=root,
                                 stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=FLAGS)
    url=f"http://127.0.0.1:{port}/"
    deadline=time.monotonic()+35
    while time.monotonic()<deadline and process.poll() is None:
        try:
            with urlopen(url,timeout=2) as response:
                if b'name="studio-token"' in response.read(4096):
                    if process.poll() is None:return url
        except OSError:pass
        time.sleep(.35)
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=10)
    raise ValueError("Studio did not respond after restart. See the update startup log.")


def apply_plan(root, plan, job, verify=check_candidate, launch=start_studio):
    status=job.parent/"status.json"
    before,after,branch=(plan[key] for key in ("before","after","branch"))
    def report(message):
        write_status(status,state="running",message=message)
    merged=False
    backup="playthru-before-"+before[:12]
    try:
        guard(root,branch,before,after)
        protect_paths(root,job.parent.parent,before,after)
        verify(root,before,after,report)
        guard(root,branch,before,after)
        backup_ref="refs/heads/"+backup
        existing=git(root,"rev-parse","--verify",backup_ref,check=False)
        if existing and existing!=before:
            backup+="-"+job.name[:8]
            backup_ref="refs/heads/"+backup
        if existing!=before:git(root,"update-ref",backup_ref,before,"0"*len(before))
        write_status(status,state="running",message="Applying the checked fast-forward update.",backup=backup)
        git(root,"merge","--ff-only","--no-overwrite-ignore",after,timeout=60)
        merged=True
        report("Restarting Studio and checking its local response.")
        url=launch(root,plan["port"],job)
        write_status(status,state="done",message="Update installed and restart verified.",backup=backup,commit=after)
        return url
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        message=str(exc)
        try:
            if merged:
                if revision(root)!=after or git(root,"status","--porcelain","--untracked-files=all"):
                    raise ValueError("The checkout changed during recovery. Open the backup branch in GitHub Desktop.")
                git(root,"switch",backup)
            url=launch(root,plan["port"],job)
        except (ValueError,OSError,subprocess.SubprocessError) as recovery:
            url=None
            message+=" "+str(recovery)
        write_status(status,state="error",message=message,backup=backup if merged else "")
        return url


def main(job):
    plan=json.loads((job/"plan.json").read_text(encoding="utf-8"))
    deadline=time.monotonic()+60
    while not (job/"ready").exists():
        if time.monotonic()>=deadline:
            write_status(job.parent/"status.json",state="error",message="Studio did not finish shutting down. Try again.")
            return
        time.sleep(.25)
    url=apply_plan(Path(plan["root"]),plan,job)
    if url:webbrowser.open(url)


if __name__=="__main__":
    main(Path(sys.argv[1]))
