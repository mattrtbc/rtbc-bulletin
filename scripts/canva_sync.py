"""Fetch latest dated Canva video and safely stage an announcements ZIP.

Requires CANVA_CLIENT_ID, CANVA_CLIENT_SECRET, CANVA_REFRESH_TOKEN, and
CANVA_SECRET_UPDATE_TOKEN (fine-grained GitHub PAT with Secrets: read/write).
Refresh tokens rotate. We update the GitHub secret BEFORE exporting.
"""
import base64, datetime as dt, io, json, os, re, sys, time, urllib.parse, urllib.request, zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

API="https://api.canva.com/rest/v1"
REPO=os.environ.get("GITHUB_REPOSITORY","mattrtbc/rtbc-bulletin")
PAT=os.environ.get("CANVA_SECRET_UPDATE_TOKEN")
ID=os.environ["CANVA_CLIENT_ID"]
SECRET=os.environ["CANVA_CLIENT_SECRET"]
REFRESH=os.environ["CANVA_REFRESH_TOKEN"]
TODAY=dt.datetime.now(ZoneInfo("America/New_York")).date()
PATTERN=re.compile(r"^(\d{2}) Video (\d{1,2})\.(\d{1,2})$",re.I)

def request(url, method="GET", payload=None, headers=None):
    h={"Accept":"application/json",**(headers or {})}
    data=None if payload is None else json.dumps(payload).encode()
    if data is not None: h["Content-Type"]="application/json"
    with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=h,method=method),timeout=60) as r:
        raw=r.read()
        return json.loads(raw) if raw.strip() else {}

def github(url, method="GET", payload=None):
    return request("https://api.github.com"+url,method,payload,{
        "Authorization":"Bearer "+PAT,
        "Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28"})

def rotate_token():
    if not PAT:
        raise RuntimeError("CANVA_SECRET_UPDATE_TOKEN is required to persist rotating Canva refresh tokens")
    # Validate PAT permissions before consuming the existing refresh token.
    key=github(f"/repos/{REPO}/actions/secrets/public-key")
    body=urllib.parse.urlencode({"grant_type":"refresh_token","refresh_token":REFRESH}).encode()
    auth=base64.b64encode((ID+":"+SECRET).encode()).decode()
    with urllib.request.urlopen(urllib.request.Request(API+"/oauth/token",data=body,headers={
        "Authorization":"Basic "+auth,"Content-Type":"application/x-www-form-urlencoded"}),timeout=60) as r:
        tokens=json.load(r)
    new_refresh=tokens["refresh_token"]
    from nacl import encoding, public
    box=public.SealedBox(public.PublicKey(key["key"].encode(),encoding.Base64Encoder()))
    encrypted=base64.b64encode(box.encrypt(new_refresh.encode())).decode()
    github(f"/repos/{REPO}/actions/secrets/CANVA_REFRESH_TOKEN","PUT",{
        "encrypted_value":encrypted,"key_id":key["key_id"]})
    return tokens["access_token"]

def canva(path, method="GET", payload=None, token=None):
    return request(API+path,method,payload,{"Authorization":"Bearer "+token})

def target_date(name):
    m=PATTERN.fullmatch(name.strip())
    if not m:return None
    year,month,day=map(int,m.groups())
    try:
        date=dt.date(2000+year,month,day)
        return date if date<=TODAY and date.weekday()==6 else None
    except ValueError:return None

def get_designs(token):
    items=[]; continuation=None
    for _ in range(100):
        q={"query":"Video","limit":"100"}
        if continuation:q["continuation"]=continuation
        result=canva("/designs?"+urllib.parse.urlencode(q),token=token)
        items.extend(result.get("items",[]))
        continuation=result.get("continuation")
        if not continuation:break
    else:raise RuntimeError("Canva design pagination limit reached")
    return items

def main():
    token=rotate_token()
    candidates=[]
    for d in get_designs(token):
        date=target_date(d.get("title",""))
        if date:candidates.append((date,d))
    if not candidates:
        print("No matching Canva weekly videos; preserving existing announcements")
        return
    date,design=max(candidates,key=lambda x:x[0])
    dest=Path("announcements")/(date.isoformat()+".zip")
    if dest.exists() and os.environ.get("CANVA_DRY_RUN") != "true":
        print(f"{dest} already exists; no changes")
        return
    design_id=design["id"]
    # Canva PNG export returns a ZIP of numbered PNG pages for multi-page designs.
    result=canva("/exports",method="POST",payload={
        "design_id":design_id,"format":{"type":"png"}},token=token)
    job_id=result["job"]["id"]
    for _ in range(45):
        status=canva("/exports/"+urllib.parse.quote(job_id,safe=""),token=token)["job"]
        if status["status"]=="success":break
        if status["status"]=="failed":raise RuntimeError("Canva export failed: "+str(status.get("error")))
        time.sleep(4)
    else:raise RuntimeError("Canva export timed out")
    urls=status.get("urls",[])
    if not urls:raise RuntimeError("Canva export returned no download URLs")
    pages=[]
    total=0
    for url in urls:
        with urllib.request.urlopen(url,timeout=120) as r:
            content_type=r.headers.get("Content-Type","unknown")
            data=r.read(150*1024*1024+1)
        print(f"Canva download: content_type={content_type}, bytes={len(data)}, signature={data[:12].hex()}",flush=True)
        total+=len(data)
        if total>150*1024*1024:raise RuntimeError("Export exceeds size limit")
        if data.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
            # Canva can return one PNG URL per design page.
            pages.append(data)
        elif zipfile.is_zipfile(io.BytesIO(data)):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names=[n for n in z.namelist() if n.lower().endswith(".png") and not n.startswith("__MACOSX/")]
                def page_key(name):
                    match=re.search(r"(\\d+)$",Path(name).stem)
                    return int(match.group(1)) if match else 999999
                names.sort(key=page_key)
                for name in names:
                    png=z.read(name)
                    if not png.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
                        raise RuntimeError("Invalid PNG in Canva ZIP")
                    pages.append(png)
        else:
            raise RuntimeError(f"Canva export returned unsupported file type ({content_type}; signature {data[:12].hex()})")
    if not pages:raise RuntimeError("No PNG pages in export")
    dest.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(dest,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as out:
        for n,b in enumerate(pages,1):out.writestr(f"{n}.png",b)
    print(f"Exported {len(pages)} pages from {design['title']} to {dest}")

if __name__=="__main__":main()
