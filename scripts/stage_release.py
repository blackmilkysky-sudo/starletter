"""Make a local source-only review ZIP. Never reads profile, exports or credentials."""
from hashlib import sha256
from pathlib import Path
import re, sys, zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION='1.5.0'
ROOT_FILES=('.gitignore','AGENTS.md','README.md','CHANGELOG.md','CONTRIBUTING.md','COPYRIGHT.md',
            'THIRD_PARTY_NOTICES.md','LICENSE','job.schema.json','requirements.txt','app.py',
            '启动星笺.cmd','检查环境.cmd','监测值守.cmd','start.cmd')
FILES={
    '.agents/skills/wechat-forward':('SKILL.md',),
    '.github/workflows':('validate.yml',),
    'docs':('Agent接入.md','GitHub发布准备.md','UI规范.md','search-results.schema.json',
            '功能介绍与教程讲稿.md','天文学史研究晨报模板.md','天文学史研究查新.md','监测与值守.md',
            '验证记录.md','WorkBuddy查新指南.md','GitHub网页补传.md','首次使用与Agent协作.md'),
    'examples':('job.json','search-results.json','单稿.md'),
    'scripts':('stage_release.py',),
    'starletter':('__init__.py','ingest.py','intro.py','legacy.py','network.py','server.py','style.py',
                  'watch.py','watch_policy.py','watch_search.py','watch_sources.py','workflow.py','pdf_layout.py'),
    'tests':('test_core.py','test_daily_discovery.py','test_watch.py','test_workbuddy.py','test_pdf_layout.py','watch_smoke.py','web_smoke.py','batch_smoke.py'),
    'ui':('app.css','app.js','index.html','orbit.svg','watch.css','watch.js'),
    'vendor/olefile':('__init__.py','olefile.py','olefile2.py','LICENSE.txt','CONTRIBUTORS.txt'),
    'vendor/olefile-0.47.dist-info':('LICENSE.txt','METADATA','top_level.txt'),
    'vendor':('OleFileIO_PL.py',),
}
# Catch common mistakes in the allowlisted, text-only release. This is not a complete secret scanner.
BAD=re.compile(rb'(?i)(?:[a-z]:[\\/](?:users[\\/]|[^\r\n"\x27 <>{}]{0,120}wechat-forward-workflow)|gh[pousr]_[0-9A-Za-z]{23,}|github_pat_[0-9A-Za-z_]{20,}|sk-(?:proj-)?[0-9A-Za-z_-]{24,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|[?&](?:access_token|mp_token|signature)=[^\x60\s&]{12,})')

def members():
    names=set(ROOT_FILES)
    for base,children in FILES.items():
        names.update(f'{base}/{child}' for child in children)
    for name in sorted(names):
        p=ROOT/name
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(ROOT):
            raise ValueError('Invalid source item: '+name)
        data=p.read_bytes()
        if len(data)>1_000_000 or b'\0' in data or BAD.search(data):raise ValueError('Review this source before packaging: '+name)
        if name=='LICENSE' and sha256(data).hexdigest()!='d8a6cc31abc16b6748c7a21f21611f5a1ec33f67d22ca23d7da1c19b95496bee':
            raise ValueError('LICENSE differs from the reviewed complete AGPL v3 text.')
        yield name,data

def main():
    if len(sys.argv)!=1:raise SystemExit('Usage: python scripts/stage_release.py')
    payload=list(members())
    release=ROOT/'release';release.mkdir(exist_ok=True)
    archive=release/f'Starletter-{VERSION}-github-ready.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=8) as z:
        for name,data in payload:
            item=zipfile.ZipInfo('Starletter-'+VERSION+'/'+name)
            item.compress_type=zipfile.ZIP_DEFLATED
            item.external_attr=0o100644<<16
            z.writestr(item,data)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(payload)
    digest=sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix('.sha256').write_text(digest+'  '+archive.name+'\n','ascii')
    # Byte-identical non-dot copies for the web UI. They stay outside the archive.
    mirrors=release/'GitHub网页补传';mirrors.mkdir(exist_ok=True)
    blobs=dict(payload)
    for local,remote in (
        ('01-gitignore-内容.txt','.gitignore'),
        ('02-validate工作流-内容.txt','.github/workflows/validate.yml'),
        ('03-Agent技能入口-内容.txt','.agents/skills/wechat-forward/SKILL.md'),
        ('从这里开始.md','docs/GitHub网页补传.md'),
    ):
        (mirrors/local).write_bytes(blobs[remote])
    print(f'{archive.name}: {len(payload)} source files; SHA256 {digest}')
if __name__=='__main__':main()
