"""Create-only evidence manifests and reproducibility verification for WHSE."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import hashlib, json, os
SCHEMA_VERSION="1.0"
def _sha256(path:Path)->str:
 h=hashlib.sha256()
 with path.open("rb") as stream:
  for block in iter(lambda:stream.read(1024*1024),b""): h.update(block)
 return h.hexdigest()
def _aware(value:str,field:str)->str:
 dt=datetime.fromisoformat(value.replace("Z","+00:00"))
 if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError(f"{field} must include a timezone")
 return dt.isoformat()
def build_manifest(*,root:str,files:list[str],cutoff_at:str,sources:list[dict]|None=None,created_at:str|None=None,description:str="")->dict:
 base=Path(root).resolve(strict=True)
 if not base.is_dir(): raise ValueError("root must be a directory")
 cutoff=_aware(cutoff_at,"cutoff_at")
 created=_aware(created_at,"created_at") if created_at else datetime.now(timezone.utc).isoformat()
 if datetime.fromisoformat(created)>datetime.fromisoformat(cutoff): raise ValueError("manifest creation time is after forecast cutoff")
 if not files: raise ValueError("at least one evidence file is required")
 entries=[]; seen=set()
 for name in files:
  rel=PurePosixPath(name)
  if rel.is_absolute() or ".." in rel.parts or not rel.parts: raise ValueError(f"unsafe evidence path: {name}")
  if name in seen: raise ValueError(f"duplicate evidence path: {name}")
  seen.add(name); candidate=base/Path(*rel.parts)
  if candidate.is_symlink(): raise ValueError(f"symlink evidence files are not permitted: {name}")
  path=candidate.resolve(strict=True)
  if not path.is_file() or not path.is_relative_to(base): raise ValueError(f"evidence path must resolve to a file inside root: {name}")
  entries.append({"path":rel.as_posix(),"size_bytes":path.stat().st_size,"sha256":_sha256(path)})
 source_rows=[]; source_ids=set()
 for source in sources or []:
  if not isinstance(source,dict) or not source.get("source_id"): raise ValueError("each source requires a non-empty source_id")
  row=dict(source)
  if row["source_id"] in source_ids: raise ValueError(f"duplicate source_id: {row['source_id']}")
  source_ids.add(row["source_id"])
  for field in ("published_at","retrieved_at"):
   if row.get(field):
    row[field]=_aware(row[field],f"source {field}")
    if datetime.fromisoformat(row[field])>datetime.fromisoformat(cutoff): raise ValueError(f"source {field} is after forecast cutoff: {row['source_id']}")
  source_rows.append(row)
 return {"manifest_schema":SCHEMA_VERSION,"created_at":created,"forecast_cutoff_at":cutoff,"description":description,
  "sources":sorted(source_rows,key=lambda x:x["source_id"]),"files":sorted(entries,key=lambda x:x["path"])}
def write_manifest(manifest:dict,output:str)->dict:
 path=Path(output); path.parent.mkdir(parents=True,exist_ok=True)
 payload=json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n"
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
 with os.fdopen(fd,"w",encoding="utf-8") as stream:
  stream.write(payload); stream.flush(); os.fsync(stream.fileno())
 return {"manifest_path":str(path),"manifest_sha256":hashlib.sha256(payload.encode()).hexdigest()}
def verify_manifest(*,root:str,manifest_path:str)->dict:
 base=Path(root).resolve(strict=True); mf=Path(manifest_path)
 try: manifest=json.loads(mf.read_text(encoding="utf-8"))
 except (OSError,json.JSONDecodeError) as exc: raise ValueError(f"cannot read evidence manifest: {exc}") from exc
 if not isinstance(manifest,dict) or manifest.get("manifest_schema")!=SCHEMA_VERSION: raise ValueError("unsupported evidence manifest schema")
 created=datetime.fromisoformat(_aware(manifest.get("created_at",""),"created_at"))
 cutoff=datetime.fromisoformat(_aware(manifest.get("forecast_cutoff_at",""),"forecast_cutoff_at"))
 if created>cutoff: raise ValueError("manifest creation time is after forecast cutoff")
 sources=manifest.get("sources",[])
 if not isinstance(sources,list): raise ValueError("manifest sources must be a list")
 source_ids=set()
 for source in sources:
  if not isinstance(source,dict) or not source.get("source_id") or source["source_id"] in source_ids: raise ValueError("manifest contains invalid or duplicate source_id")
  source_ids.add(source["source_id"])
  for field in ("published_at","retrieved_at"):
   if source.get(field) and datetime.fromisoformat(_aware(source[field],f"source {field}"))>cutoff: raise ValueError(f"manifest source {field} is after forecast cutoff: {source['source_id']}")
 files=manifest.get("files")
 if not isinstance(files,list) or not files: raise ValueError("manifest files must be a non-empty list")
 checked=[]; seen=set(); errors=[]
 for entry in files:
  if not isinstance(entry,dict): errors.append({"status":"invalid_file_entry"}); continue
  name=entry.get("path",""); rel=PurePosixPath(name)
  if not name or rel.is_absolute() or ".." in rel.parts or name in seen: errors.append({"path":name,"status":"invalid_path"}); continue
  seen.add(name)
  try:
   candidate=base/Path(*rel.parts)
   if candidate.is_symlink(): raise ValueError("symlink evidence files are not permitted")
   path=candidate.resolve(strict=True)
   if not path.is_file() or not path.is_relative_to(base): raise ValueError("not a regular file inside evidence root")
   digest,size=_sha256(path),path.stat().st_size
   status="ok" if digest==entry.get("sha256") and size==entry.get("size_bytes") else "mismatch"
   checked.append({"path":name,"status":status,"sha256":digest,"size_bytes":size})
   if status!="ok": errors.append({"path":name,"status":status})
  except (OSError,ValueError) as exc: errors.append({"path":name,"status":"missing_or_unsafe","detail":str(exc)})
 return {"valid":not errors,"checked_files":len(checked),"files":checked,"errors":errors,"manifest_sha256":_sha256(mf)}
