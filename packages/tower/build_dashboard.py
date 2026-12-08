# -*- coding: utf-8 -*-
"""
Agent Tower — 대시보드 생성기 (스프레드시트형, 탭 하나에 표 하나)
사용법:  python build_dashboard.py inventory.json dashboard.html [--state state_snapshot.json]
inventory.json = 전수조사 결과(projects, synthesis, critic, areas). state = tower.py가 만든 라이브 상태(선택).
"""
import json, sys, hashlib, argparse
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument('inventory'); ap.add_argument('out'); ap.add_argument('--state', default=None)
args = ap.parse_args()
inv = json.loads(Path(args.inventory).read_text(encoding='utf-8'))
state = json.loads(Path(args.state).read_text(encoding='utf-8')) if args.state and Path(args.state).exists() else {}

def pid(path):
    return 'p' + hashlib.sha1((path or '').lower().replace('/', '\\').encode('utf-8')).hexdigest()[:10]
def aid(action, project):
    return 'a' + hashlib.sha1((action + '|' + project).encode('utf-8')).hexdigest()[:10]

CATEGORIES = ['Control-MCP','Code-DevTools','Web-Apps','Docs-Office','Content-Publishing','Media-AudioVideo','Design-Assets','Data-Analytics','System-Ops','Archive-Other']
STATUSES = {'active','dormant','stale','done','abandoned','unknown'}

def as_list(v):
    if v is None: return []
    if isinstance(v, str): return [v] if v.strip() else []
    if isinstance(v, list): return [str(x) for x in v if x is not None and str(x).strip()]
    return [str(v)]
def as_int(v, d=-1):
    try: return int(float(v))
    except Exception: return d
def as_float(v):
    try: return round(float(v), 2)
    except Exception: return None

projects = inv.get('projects', [])
for p in projects:
    p['id'] = pid(p.get('path', ''))
    for k in ('urls', 'next_actions', 'blockers', 'user_actions_needed', 'key_docs'):
        p[k] = as_list(p.get(k))
    p['url_checks'] = [u for u in (p.get('url_checks') or []) if isinstance(u, dict) and u.get('url')]
    for u in p['url_checks']:
        u['alive'] = bool(u.get('alive')); u['http_status'] = as_int(u.get('http_status'), 0)
    st = str(p.get('status') or 'unknown').lower().strip(); p['status'] = st if st in STATUSES else 'unknown'
    cat = str(p.get('category') or '기타').strip()
    if cat not in CATEGORIES:
        p['category_raw'] = cat; cat = next((c for c in CATEGORIES if c.split('-')[0] in cat), '기타')
    p['category'] = cat
    p['git_uncommitted'] = as_int(p.get('git_uncommitted'), -1); p['size_gb'] = as_float(p.get('size_gb'))
    p['area'] = str(p.get('area') or '')
    for k in ('name', 'path', 'purpose', 'status_evidence', 'last_activity', 'tech_stack', 'deploy_target', 'git_remote', 'duplicates_of', 'risk_notes'):
        v = p.get(k); p[k] = '' if v is None else str(v)
    if not p['name']: p['name'] = p['path'].rstrip('\\/').split('\\')[-1].split('/')[-1] or '(이름 없음)'
    p['live'] = sum(1 for u in p['url_checks'] if u['alive']); p['dead'] = len(p['url_checks']) - p['live']

syn = inv.get('synthesis') or {}
for a in syn.get('user_action_queue', []):
    a['id'] = aid(a.get('action', ''), a.get('project', ''))
# tower.py 에서 추가된 액션(state.actions)도 큐에 합친다
for k, a in (state.get('actions') or {}).items():
    if a.get('action') and not any(q['id'] == k for q in syn.get('user_action_queue', [])):
        syn.setdefault('user_action_queue', []).append({'id': k, 'action': a['action'], 'project': a.get('project', ''), 'priority': a.get('priority', 'P1'), 'why': a.get('why', ''), 'source': 'tower'})

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import data_root, load_config
_ROOT = data_root(); _CFG = load_config(_ROOT)
try: launchers = json.loads((_ROOT / 'launchers.json').read_text(encoding='utf-8')).get('launchers', [])
except Exception: launchers = []
launchers = [{k: v for k, v in l.items() if k in ('id','name','project','kind','target','confirm','note')} for l in launchers]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import catalog as _cat_mod
    GROUPS = [{'id': g, **(_cat_mod.GROUP_META.get(g) or {})} for g in _cat_mod.GROUP_ORDER]
except Exception:
    GROUPS = []
website_businesses = _cat_mod.load_website_businesses() if GROUPS else []
data = {'tower_name': _CFG.get('tower_name', 'Agent Tower'), 'tower_root': str(_ROOT), 'generated': inv.get('generated', ''), 'projects': projects, 'synthesis': syn, 'critic': inv.get('critic') or {}, 'areas': inv.get('areas') or [], 'state': state, 'launchers': launchers, 'groups': GROUPS, 'website_businesses': website_businesses}
resume_index = _cat_mod.load_project_handoffs() if GROUPS else {}
data['resume'] = {
    group: [{k: v for k, v in item.items() if k in ('title', 'path', 'aliases', 'date')}
            for item in resume_index.get(group, [])]
    for group in ('projects', 'legacy')
}
data['resume']['index_path'] = resume_index.get('resume_index', '')
data['resume']['hold_path'] = resume_index.get('hold_index', '')
data_json = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')

page = r'''<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent Tower</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<style>
:root{
  --bg:#F2F4F6; --bg2:#E9EDF0; --surface:#FFFFFF; --surface2:#F6F8FA; --line:#D3DAE1; --line2:#E4E9EE; --zebra:#FAFBFC;
  --text:#14202B; --text2:#4E5E6C; --muted:#7C8B98;
  --accent:#137D93; --accent-bg:#DDF0F4; --accent-ink:#0B5A6A; --sel:#E3F3F7;
  --good:#1F9D6A; --good-bg:#DDF3E8; --warn:#C77A0B; --warn-bg:#FBEBD0; --crit:#C93B45; --crit-bg:#F9DEE0; --idle:#6B7A87; --idle-bg:#E4E9ED;
  --shadow:0 1px 2px rgba(20,32,43,.06),0 12px 40px rgba(20,32,43,.14);
  --font:"IBM Plex Sans KR","Malgun Gothic","Apple SD Gothic Neo",system-ui,sans-serif; --mono:"IBM Plex Mono",Consolas,"D2Coding",monospace;
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#0F161C; --bg2:#141C24; --surface:#18222B; --surface2:#1E2A34; --line:#2A3743; --line2:#243039; --zebra:#1B2530;
  --text:#E6EDF3; --text2:#AEBBC6; --muted:#7F8E9B;
  --accent:#4FC3D9; --accent-bg:#153842; --accent-ink:#9FE3F0; --sel:#1A3A44;
  --good:#3FB68B; --good-bg:#153A2D; --warn:#E8A33D; --warn-bg:#3E2E12; --crit:#E0555B; --crit-bg:#43191D; --idle:#7C8A96; --idle-bg:#243039;
  --shadow:0 1px 2px rgba(0,0,0,.4),0 14px 44px rgba(0,0,0,.5);
}}
:root[data-theme="dark"]{
  --bg:#0F161C; --bg2:#141C24; --surface:#18222B; --surface2:#1E2A34; --line:#2A3743; --line2:#243039; --zebra:#1B2530;
  --text:#E6EDF3; --text2:#AEBBC6; --muted:#7F8E9B;
  --accent:#4FC3D9; --accent-bg:#153842; --accent-ink:#9FE3F0; --sel:#1A3A44;
  --good:#3FB68B; --good-bg:#153A2D; --warn:#E8A33D; --warn-bg:#3E2E12; --crit:#E0555B; --crit-bg:#43191D; --idle:#7C8A96; --idle-bg:#243039;
  --shadow:0 1px 2px rgba(0,0,0,.4),0 14px 44px rgba(0,0,0,.5);
}
*{box-sizing:border-box}
@media (prefers-reduced-motion: reduce){ *{transition:none!important;animation:none!important} }
html,body{height:100%;overflow:hidden}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font);font-size:13px;line-height:1.45;-webkit-font-smoothing:antialiased;display:flex;flex-direction:column}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
button,select,input,textarea{font:inherit;color:inherit}
.mono{font-family:var(--mono);font-size:12px}
:focus-visible{outline:2px solid var(--accent);outline-offset:1px}

/* 상단 바 */
.top{display:flex;align-items:center;gap:14px;padding:8px 14px;background:var(--bg2);border-bottom:1px solid var(--line);flex:none;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:9px;margin-right:6px}
.brand .dot{width:9px;height:9px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.brand b{font-weight:600;font-size:14px} .brand small{font-family:var(--mono);font-size:10.5px;color:var(--muted);margin-left:6px}
.kpis{display:flex;gap:6px;flex-wrap:wrap}
.kpi{display:flex;align-items:baseline;gap:5px;background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:3px 9px}
.kpi .v{font-family:var(--mono);font-weight:600;font-size:15px;font-variant-numeric:tabular-nums} .kpi .l{color:var(--muted);font-size:11px}
.kpi.good .v{color:var(--good)} .kpi.warn .v{color:var(--warn)} .kpi.crit .v{color:var(--crit)}
.live{margin-left:auto;display:flex;align-items:center;gap:8px;font-size:11.5px;color:var(--muted);font-family:var(--mono)}
.live i{width:8px;height:8px;border-radius:50%;background:var(--idle);display:inline-block} .live.on i{background:var(--good);box-shadow:0 0 0 3px var(--good-bg)} .live.db i{background:var(--accent)}
.live button{border:1px solid var(--line);background:var(--surface);border-radius:6px;padding:2px 8px;cursor:pointer;font-size:11px}

/* 탭 */
.tabs{display:flex;gap:2px;padding:0 10px;background:var(--bg2);border-bottom:1px solid var(--line);flex:none;overflow-x:auto}
.tab{padding:8px 12px;border:1px solid transparent;border-bottom:none;border-radius:8px 8px 0 0;color:var(--text2);cursor:pointer;white-space:nowrap;font-weight:500;background:none;display:flex;gap:6px;align-items:center}
.tab .n{font-family:var(--mono);font-size:10.5px;color:var(--muted)}
.tab:hover{color:var(--text);background:var(--surface2)}
.tab.on{background:var(--surface);border-color:var(--line);color:var(--accent-ink);margin-bottom:-1px}
.tab.on .n{color:var(--accent-ink)}

/* 패널 */
.panels{flex:1;min-height:0;display:flex}
.panel{display:none;flex:1;min-width:0;flex-direction:column;background:var(--surface)}
.panel.on{display:flex}
.bar{display:flex;gap:6px;align-items:center;padding:7px 10px;border-bottom:1px solid var(--line);flex-wrap:wrap;flex:none;background:var(--surface2)}
.bar input[type=search]{min-width:220px;padding:5px 9px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--text)}
.bar select{padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:var(--surface)}
.bar .sp{flex:1} .bar .hint{color:var(--muted);font-size:11.5px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:500;border:1px solid var(--line);background:var(--surface);color:var(--text2);white-space:nowrap;cursor:pointer}
.chip:hover{border-color:var(--accent);color:var(--accent-ink)} .chip.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent-ink)}
.chip .n{font-family:var(--mono);font-size:10.5px;color:var(--muted)}
.gridwrap{flex:1;min-height:0;overflow:auto}
table.grid{border-collapse:separate;border-spacing:0;table-layout:fixed;width:max-content;min-width:100%;font-size:var(--gridfs,12.5px)}
table.grid:focus{outline:none}
.grid th{position:sticky;top:0;z-index:2;background:var(--surface2);color:var(--text2);font-weight:600;font-size:11.5px;text-align:left;padding:0 22px 0 8px;height:30px;border-bottom:1px solid var(--line);border-right:1px solid var(--line2);white-space:nowrap;user-select:none;overflow:hidden;text-overflow:ellipsis}
.grid th .thl{cursor:pointer;display:inline-block;max-width:100%;overflow:hidden;text-overflow:ellipsis;vertical-align:middle}
.grid th.filtered{color:var(--accent-ink);background:var(--accent-bg)}
.grid th .fbtn{position:absolute;right:8px;top:50%;transform:translateY(-50%);border:none;background:none;color:var(--muted);cursor:pointer;font-size:11px;padding:2px 3px;border-radius:4px}
.grid th .fbtn:hover,.grid th.filtered .fbtn{color:var(--accent-ink);background:var(--surface)}
.grid th .rz{position:absolute;right:0;top:0;bottom:0;width:6px;cursor:col-resize}
.grid th .rz:hover{background:var(--accent)}
.grid th.sortable{cursor:pointer} .grid th.sortable:hover{color:var(--text)} .grid th .arrow{color:var(--accent);margin-left:3px;font-size:10px}
.grid td{padding:0 8px;border-bottom:1px solid var(--line2);border-right:1px solid var(--line2);vertical-align:middle;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;height:var(--rowh,30px);line-height:1.3}
.grid td.editable{cursor:cell}
.grid td.editing{padding:0}
.cellin{width:100%;height:100%;border:2px solid var(--accent);background:var(--surface);color:var(--text);font:inherit;padding:0 6px;outline:none}
.grid td.flash{background:var(--warn-bg)!important}
.grid td.wrap{white-space:normal;line-height:1.3;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical}
.pop{position:fixed;z-index:40;width:300px;max-height:70vh;background:var(--surface);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow);display:flex;flex-direction:column;padding:8px}
.pop .pt{font-weight:600;font-size:12px;padding:2px 4px 6px}
.pop .ft{padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:var(--surface2);color:var(--text)}
.pop .pl{overflow:auto;flex:1;margin:6px 0;border:1px solid var(--line2);border-radius:6px;padding:4px}
.pop .pl label{display:flex;gap:6px;align-items:center;padding:2px 4px;font-size:12px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pop .pa{display:flex;gap:4px} .pop .pa button{flex:1;padding:4px;border:1px solid var(--line);border-radius:6px;background:var(--surface2);cursor:pointer;font-size:11.5px} .pop .pa button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
.grid td.rn.runnable{color:var(--accent-ink);background:var(--accent-bg);cursor:pointer;font-weight:600} .grid td.rn.runnable:hover{background:var(--accent);color:#fff} .grid td.rn .rg{font-size:8px;margin-left:2px;vertical-align:middle}
.pop.runmenu .pl{display:flex;flex-direction:column;gap:4px;border:none;padding:2px} .pop.runmenu .rb{height:26px;justify-content:flex-start;font-size:12px}
.rb{display:inline-flex;align-items:center;gap:3px;padding:0 7px;height:20px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--accent-ink);cursor:pointer;font-size:11px;white-space:nowrap;margin-right:3px}
.rb:hover{border-color:var(--accent);background:var(--accent-bg)} .rb.conf{border-style:dashed} .rb.folder{color:var(--text2)} .rb:disabled{opacity:.5;cursor:default}
.rs{display:inline-block;font-family:var(--mono);font-size:10px;color:var(--muted);margin-left:2px} .rs.running{color:var(--good)} .rs.failed,.rs.error{color:var(--crit)}
.toast{position:fixed;right:16px;bottom:16px;z-index:60;display:flex;flex-direction:column;gap:6px} .toast div{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:8px;padding:8px 12px;font-size:12.5px;box-shadow:var(--shadow);max-width:360px} .toast div.err{border-left-color:var(--crit)} .toast div.ok{border-left-color:var(--good)}
.modal.prog{width:min(1560px,97vw);height:min(960px,95vh)} .modal.prog .mb{grid-template-columns:1fr} .modal.prog .right{display:none} .modal.prog .left{border-right:none;padding:10px 14px;overflow:hidden}
.pg{flex:1;min-height:0;display:flex;flex-direction:column;gap:10px}
.pgh p{margin:0 0 6px;font-size:13px} .pgl{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:4px} .pgl .chip{text-decoration:none}
.pgb{display:grid;grid-template-columns:320px minmax(0,1fr);gap:12px;flex:1;min-height:0}
.pgs{overflow:auto;display:flex;flex-direction:column;gap:6px;padding-right:4px;min-height:0}
.pgi{display:grid;gap:6px;padding:8px;border:1px solid var(--line2);border-radius:8px;background:var(--surface2);margin-bottom:4px} .pin{display:grid;gap:3px;font-size:11.5px;color:var(--text2)} .pin input,.pin select,.pin textarea{font-size:12.5px;padding:5px 7px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--text);width:100%}.pin textarea{min-height:96px;resize:vertical;font-family:inherit;line-height:1.45}
.stp .sb{display:flex;align-items:center;gap:10px;width:100%;text-align:left;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--surface);cursor:pointer;font-size:13px;color:var(--text)} .stp .sb:hover{border-color:var(--accent);background:var(--accent-bg)} .stp .sb.conf{border-style:dashed}
.stp .sn{width:22px;height:22px;border-radius:50%;background:var(--accent);color:#fff;display:inline-flex;align-items:center;justify-content:center;font-size:11.5px;font-weight:600;flex:none} .stp .st{flex:1} .stp .cf{font-size:10px;color:var(--muted);border:1px solid var(--line);border-radius:4px;padding:0 4px} .stp .sd{font-size:11px;color:var(--muted);padding:2px 4px 0 40px}
.pgp{overflow:auto;display:flex;flex-direction:column;gap:10px;min-width:0;min-height:0}
.pnl{flex:none;border:1px solid var(--line2);border-radius:8px;background:var(--surface);overflow:hidden} .stp,.pgi{flex:none} .pnh{display:flex;align-items:center;gap:8px;padding:6px 8px;border-bottom:1px solid var(--line2);font-size:12.5px} .pnh .n{color:var(--muted);font-family:var(--mono);font-size:11px;flex:1}
.pt{width:100%;border-collapse:collapse;font-size:12px;table-layout:auto} .pt th{font-weight:600;text-align:left;padding:4px 8px;background:var(--surface2);color:var(--text2);font-size:11px;white-space:nowrap} .pt td{padding:4px 8px;border-top:1px solid var(--line2);vertical-align:middle;white-space:nowrap} .pt td.wrap{white-space:normal;word-break:break-word} .pt .num{text-align:right} .pt tr.pr{cursor:pointer} .pt tr.pr:hover td{background:var(--accent-bg)} .path.lnk{cursor:pointer} .path.lnk:hover{color:var(--accent-ink);text-decoration:underline} a.code{color:var(--accent-ink);text-decoration:none;border-bottom:1px dotted var(--accent)} a.code:hover{background:var(--accent-bg)} .chip.code{border-color:var(--accent);font-weight:600} .pt td.nw{white-space:nowrap} .pt .mono{font-family:var(--mono);font-size:11.5px}
.pglog{border:1px solid var(--line2);border-radius:8px;background:var(--surface2);display:flex;flex-direction:column;height:200px;flex:none} .pglh{display:flex;align-items:center;gap:8px;padding:5px 8px;border-bottom:1px solid var(--line2)} .pglh select{font-size:11.5px;padding:3px 6px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--text);max-width:460px} .pglh .chip{text-decoration:none}
#pg-log{margin:0;padding:8px;overflow:auto;flex:1;font-family:var(--mono);font-size:11px;line-height:1.45;white-space:pre-wrap;word-break:break-all;color:var(--text)}
.rb.prog{border-color:var(--accent);font-weight:600}
.stp .sb.broken{border-color:var(--crit);background:rgba(220,60,60,.07)} .stp .sb.broken .sn{background:var(--crit)} .stp .sb.warn{border-color:var(--warn);border-style:dashed} .pnl.warnp{border-color:var(--crit)} .pt td.bad{color:var(--crit);font-weight:600}
@media (max-width:760px){ .pgb{grid-template-columns:1fr} .pglog{height:150px} }
.headline{padding:6px 12px;border-bottom:1px solid var(--line);background:var(--surface);font-size:12.5px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:none}
.view{display:flex;align-items:center;gap:8px;font-size:11.5px;color:var(--muted)} .view label{display:flex;align-items:center;gap:4px} .view input[type=range]{width:80px}
.grid tr:nth-child(even) td{background:var(--zebra)}
.grid tr.row{cursor:pointer} .grid tr.row:hover td{background:var(--sel)}
.grid tr.sel td{background:var(--accent-bg)}
.grid td.rn,.grid th.rn{position:sticky;left:0;z-index:1;background:var(--surface2);color:var(--muted);font-family:var(--mono);font-size:10.5px;text-align:right;padding:0 6px;border-right:1px solid var(--line)}
.grid th.rn{z-index:3}
.grid td.num{font-family:var(--mono);font-variant-numeric:tabular-nums;text-align:right}
.grid td .name{font-weight:600}
.grid td .path{font-family:var(--mono);font-size:10.5px;color:var(--muted)}
.pill{display:inline-flex;align-items:center;gap:5px;padding:0 7px;border-radius:999px;font-size:11px;font-weight:600;white-space:nowrap;line-height:18px}
.pill::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.pill.active{background:var(--good-bg);color:var(--good)} .pill.dormant{background:var(--warn-bg);color:var(--warn)}
.pill.stale{background:var(--idle-bg);color:var(--idle)} .pill.done{background:var(--accent-bg);color:var(--accent-ink)}
.pill.abandoned{background:var(--crit-bg);color:var(--crit)} .pill.unknown{background:var(--idle-bg);color:var(--muted)}
.pill.P0{background:var(--crit-bg);color:var(--crit)} .pill.P1{background:var(--warn-bg);color:var(--warn)} .pill.P2{background:var(--idle-bg);color:var(--idle)}
.pill.good{background:var(--good-bg);color:var(--good)} .pill.warning{background:var(--warn-bg);color:var(--warn)} .pill.critical{background:var(--crit-bg);color:var(--crit)} .pill.idle{background:var(--idle-bg);color:var(--idle)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--idle);vertical-align:middle;margin-right:4px}
.dot.live{background:var(--good);box-shadow:0 0 0 3px var(--good-bg)} .dot.dead{background:var(--crit);box-shadow:0 0 0 3px var(--crit-bg)} .dot.stale{background:var(--warn);box-shadow:0 0 0 3px var(--warn-bg)}
.empty{padding:28px;text-align:center;color:var(--muted)}
input.cb{width:16px;height:16px;accent-color:var(--accent);cursor:pointer}
.tag{display:inline-block;padding:0 6px;border-radius:4px;background:var(--surface2);border:1px solid var(--line2);font-size:11px;color:var(--text2)}

/* 개요 */
.ov{flex:1;min-height:0;overflow:auto;padding:14px 16px;display:grid;grid-template-columns:1.2fr .8fr;gap:14px;align-content:start}
.ov h1{font-size:17px;font-weight:600;margin:0 0 6px;text-wrap:balance}
.ov .head{grid-column:1/-1;background:var(--surface2);border:1px solid var(--line);border-radius:10px;padding:12px 16px}
.ov .head p{margin:0;color:var(--text2);max-width:110ch}
.ov h2{font-size:13px;font-weight:600;margin:0 0 8px;color:var(--text2);letter-spacing:.02em}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:10px 12px 10px 14px;position:relative;overflow:hidden;cursor:pointer}
.card::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--idle)}
.card.good::before{background:var(--good)} .card.warning::before{background:var(--warn)} .card.critical::before{background:var(--crit)}
.card:hover{border-color:var(--accent)}
.card h3{font-size:13px;font-weight:600;margin:0;display:flex;justify-content:space-between;gap:8px;align-items:center}
.card p{margin:4px 0 0;color:var(--text2);font-size:12px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.card .why{margin-top:5px;font-size:11.5px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.mini{width:100%;border-collapse:collapse;font-size:12px} .mini td{padding:4px 6px;border-bottom:1px solid var(--line2)} .mini td:first-child{color:var(--text2)} .mini td.num{font-family:var(--mono);text-align:right}
.ovbox{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:10px 12px}

/* 모달 (크게 보기) */
.scrim{position:fixed;inset:0;background:rgba(10,16,22,.55);z-index:30;display:none;align-items:center;justify-content:center;padding:24px}
.scrim.on{display:flex}
.modal{width:min(1180px,96vw);height:min(860px,92vh);background:var(--surface);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow);display:flex;flex-direction:column;overflow:hidden}
.mh{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;padding:16px 20px 12px;border-bottom:1px solid var(--line)}
.mh h2{margin:0;font-size:19px;font-weight:600} .mh .path{font-family:var(--mono);font-size:11.5px;color:var(--muted);margin-top:4px;word-break:break-all}
.mh .x{border:1px solid var(--line);background:var(--surface2);border-radius:8px;width:34px;height:34px;cursor:pointer;flex:none;font-size:16px}
.mb{flex:1;min-height:0;display:grid;grid-template-columns:1.35fr .65fr;gap:0}
.mb .left{overflow:auto;padding:14px 20px;display:flex;flex-direction:column;gap:14px;border-right:1px solid var(--line)}
.mb .right{overflow:auto;padding:14px 18px;background:var(--surface2);display:flex;flex-direction:column;gap:12px}
.f .eyebrow{font-family:var(--mono);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:5px}
.f p{margin:0;font-size:13px} .f ul{margin:0;padding-left:18px;font-size:13px} .f li{margin:3px 0}
.f .ev{font-size:12px;color:var(--text2);background:var(--surface2);border:1px solid var(--line2);border-radius:8px;padding:8px 10px;white-space:pre-wrap;line-height:1.5}
.manage{display:grid;gap:8px}
.manage select,.manage textarea,.manage input[type=text]{width:100%;font-size:13px;padding:7px 9px;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text)}
.manage textarea{min-height:70px;resize:vertical}
.manage .row2{display:grid;grid-template-columns:1fr auto;gap:8px;align-items:center}
.manage .save{font-size:11px;color:var(--muted);font-family:var(--mono)}
.manage button{padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--surface);cursor:pointer;font-size:12.5px}
.manage button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
.manage.off{opacity:.65} .note{font-size:11.5px;color:var(--muted)}
.copy{background:var(--surface2);border:1px solid var(--line);border-radius:6px;padding:1px 7px;font-size:10.5px;cursor:pointer;font-family:var(--mono)}
.urls{display:flex;flex-direction:column;gap:5px} .urls a{font-family:var(--mono);font-size:12px;word-break:break-all}
.evlist{display:flex;flex-direction:column;gap:5px;font-size:12px} .evlist div{padding:5px 8px;border:1px solid var(--line2);border-radius:6px;background:var(--surface)} .evlist .t{font-family:var(--mono);font-size:10.5px;color:var(--muted)}
.evlist .warn{border-color:var(--warn)} .evlist .error{border-color:var(--crit)}
.sub{display:flex;gap:14px;padding:8px 10px 0;flex-wrap:wrap} .sub h3{font-size:12px;font-weight:600;color:var(--text2);margin:8px 10px 4px;letter-spacing:.02em}
.stack{flex:1;min-height:0;overflow:auto}
.stack .blk{padding:0 0 10px}
/* 카테고리 대시보드 (build-dashboard + IA) */
.catwrap{flex:1;min-height:0;overflow:auto;padding:14px 16px 28px;display:flex;flex-direction:column;gap:14px}
.cat-kpis{display:grid;grid-template-columns:repeat(4,minmax(160px,1fr));gap:10px}
.ckpi{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:11px 14px;cursor:pointer;display:flex;flex-direction:column;gap:3px;transition:border-color .15s,background .15s}
.ckpi:hover{border-color:var(--accent)} .ckpi.on{border-color:var(--accent);background:var(--accent-bg)}
.ckpi .cl{font-size:11.5px;color:var(--text2);display:flex;justify-content:space-between;align-items:center}
.ckpi .cv{font-family:var(--mono);font-size:22px;font-weight:700;line-height:1.15;font-variant-numeric:tabular-nums}
.ckpi .cs{font-size:11px;color:var(--muted)}
.ckpi.good .cv{color:var(--good)} .ckpi.warn .cv{color:var(--warn)} .ckpi.accent .cv{color:var(--accent)}
.cat-board{display:grid;grid-template-columns:1.55fr 1fr;gap:12px;align-items:start}
.cat-panel{background:var(--surface2);border:1px solid var(--line);border-radius:10px;padding:11px 12px}
.cat-panel-h{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:9px}
.cat-panel-h b{font-size:12.5px;color:var(--text)} .cat-panel-h span{font-size:11px;color:var(--muted)}
.cat-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(195px,1fr));gap:8px}
.gcard{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:9px 10px;cursor:pointer;display:flex;flex-direction:column;gap:5px;transition:border-color .12s,background .12s}
.gcard:hover{border-color:var(--accent)} .gcard.on{border-color:var(--accent);background:var(--accent-bg);box-shadow:inset 0 0 0 1px var(--accent)}
.gcard-top{display:flex;align-items:center;justify-content:space-between;gap:6px}
.gcard-name{font-weight:600;font-size:12.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.gcard-cnt{font-family:var(--mono);font-size:13px;font-weight:700;color:var(--accent-ink);flex:none}
.gcard-bar{height:5px;border-radius:999px;background:var(--line2);overflow:hidden;display:flex}
.gcard-bar i{display:block;height:100%}
.gcard-bar .b-act{background:var(--good)} .gcard-bar .b-wrn{background:var(--warn)} .gcard-bar .b-arc{background:var(--idle)}
.gcard-meta{display:flex;flex-wrap:wrap;gap:5px;font-size:10.5px;color:var(--muted)}
.gcard-meta .m-mcp{color:var(--accent-ink);font-weight:600} .gcard-meta .m-wrn{color:var(--warn);font-weight:600}
.cat-chart{display:flex;flex-direction:column;gap:7px}
.cbar-row{display:grid;grid-template-columns:128px 1fr 56px;gap:8px;align-items:center;cursor:pointer;padding:2px 4px;border-radius:6px}
.cbar-row:hover{background:var(--surface)} .cbar-row.on{background:var(--accent-bg)}
.cbar-lbl{font-size:11.5px;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cbar-track{height:10px;border-radius:999px;background:var(--line2);overflow:hidden;display:flex}
.cbar-track .b-act{background:var(--good)} .cbar-track .b-wrn{background:var(--warn)} .cbar-track .b-arc{background:var(--idle)}
.cbar-num{font-family:var(--mono);font-size:11px;color:var(--text2);text-align:right;font-variant-numeric:tabular-nums}
.cat-sec{display:flex;flex-direction:column;gap:8px}
.cat-sec-h{display:flex;align-items:center;gap:8px;padding:6px 2px;border-bottom:1px solid var(--line)}
.cat-sec-h h3{margin:0;font-size:14px;font-weight:600;display:flex;align-items:center;gap:6px}
.cat-sec-h .cnt{font-family:var(--mono);font-size:11px;color:var(--accent-ink);background:var(--accent-bg);padding:1px 7px;border-radius:999px}
.cat-sec-h .hint{font-size:11.5px;color:var(--muted);flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cat-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:9px}
.pgcard{background:var(--surface);border:1px solid var(--line);border-radius:9px;padding:10px 12px 10px 14px;position:relative;cursor:pointer;display:flex;flex-direction:column;gap:6px;transition:border-color .12s,box-shadow .12s}
.pgcard::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;border-radius:9px 0 0 9px;background:var(--good)}
.pgcard.warn::before{background:var(--warn)} .pgcard.archived::before{background:var(--idle)}
.pgcard:hover{border-color:var(--accent);box-shadow:0 2px 10px rgba(20,32,43,.07)}
.pgcard-h{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}
.pgcard-title{font-weight:600;font-size:13px;line-height:1.3;color:var(--text)}
.pgcard-id{font-family:var(--mono);font-size:10.5px;color:var(--muted);margin-top:2px}
.pgcard-badges{display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end;flex:none}
.mcp-badge{display:inline-flex;align-items:center;padding:0 6px;border-radius:999px;font-family:var(--mono);font-size:10px;font-weight:600;background:var(--accent-bg);color:var(--accent-ink);border:1px solid var(--accent);line-height:17px}
.pgcard-desc{font-size:12px;color:var(--text2);line-height:1.4;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:17px}
.pgcard-tags{display:flex;flex-wrap:wrap;gap:4px}
.pgcard-tags .tag{font-size:10.5px;padding:0 5px}
.pgcard-foot{display:flex;align-items:center;gap:6px;margin-top:auto;padding-top:5px;border-top:1px solid var(--line2);font-size:11px;color:var(--muted)}
.pgcard-path{font-family:var(--mono);font-size:10.5px;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cat-table-host{min-height:360px;border:1px solid var(--line);border-radius:8px;overflow:auto;background:var(--surface)}
@media (max-width:1050px){ .cat-board{grid-template-columns:1fr} .cat-kpis{grid-template-columns:repeat(2,minmax(140px,1fr))} }
@media (max-width:900px){ .ov{grid-template-columns:1fr} .mb{grid-template-columns:1fr} .mb .left{border-right:none} }
</style>

<header class="top">
  <div class="brand"><span class="dot"></span><b>Agent Tower</b><small id="gen"></small></div>
  <div class="kpis" id="kpis"></div>
  <div class="view" id="view"></div>
  <div class="live" id="livebadge"><i></i><span>연결 확인 중…</span><button id="btn-collect" hidden>지금 수집</button></div>
</header>
<nav class="tabs" id="tabs"></nav>
<main class="panels" id="panels"></main>

<div class="toast" id="toast"></div>
<div class="scrim" id="scrim"><div class="modal" role="dialog" aria-modal="true">
  <div class="mh"><div><h2 id="m-title"></h2><div class="path" id="m-path"></div></div><button class="x" id="m-close" aria-label="닫기">✕</button></div>
  <div class="mb"><div class="left" id="m-left"></div><div class="right" id="m-right"></div></div>
</div></div>

<script type="application/json" id="data">__DATA__</script>
<script>
(function(){
const D = JSON.parse(document.getElementById('data').textContent);
const P = D.projects, S = D.synthesis || {}, C = D.critic || {};
let ST = D.state || {};
const STATUS_KO = {active:'활성', dormant:'휴면', stale:'정체', done:'완료', abandoned:'폐기', unknown:'미확인'};
const STATUS_ORDER = ['active','dormant','stale','done','abandoned','unknown'];
const HEALTH_KO = {good:'정상', warning:'주의', critical:'위험', idle:'유휴'};
const CATS = __CATS__;
const esc = s => String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $ = (s, r=document) => r.querySelector(s);
const DAILY_HB=new Set(['cloud-push','tower-collector']);   // 하루 1회(04:00) 신호는 25시간까지 정상으로 본다
const byId = Object.fromEntries(P.map(p=>[p.id,p]));

// ---------- 상태 저장 (로컬 서버 → db → 없음) ----------
let mode = 'none', db = null, isCloud = false;
const overrides = Object.assign({}, ST.overrides || {});
const doneMap = {}; Object.entries(ST.actions||{}).forEach(([k,v])=>{ if(v.done) doneMap[k]=true; });
function effStatus(p){ return (overrides[p.id] && overrides[p.id].status) || p.status; }
async function api(path, body){ const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)}); const j = await r.json(); if(!j.ok) throw new Error(j.error||'fail'); return j; }
async function saveStatus(p, status, note){
  if(mode==='local'){ await api('/api/status', {key:p.path, pid:p.id, name:p.name, status: status||null, note, by:'ui'}); overrides[p.id]={status:status||null, note, path:p.path, name:p.name, updatedAt:new Date().toISOString()}; }
  else if(mode==='db'){ const body={status:status||null, note:note||'', updatedAt:new Date().toISOString(), path:p.path, name:p.name}; await db.doc('overrides/'+p.id).set(body); overrides[p.id]=body; }
  else throw new Error('저장소 없음');
}
async function saveAction(id, done, meta){
  if(mode==='local'){ await api('/api/action', {op:'set', aid:id, done, meta:meta||{}, by:'ui'}); }
  else if(mode==='db'){ await db.doc('actions/'+id).set({done, updatedAt:new Date().toISOString(), ...(meta||{})}); }
  else throw new Error('저장소 없음');
  doneMap[id]=done;
}
async function addAction(action, project, priority, why){
  if(mode==='local'){ const j = await api('/api/action', {op:'add', action, project, priority, why, by:'ui'}); S.user_action_queue.push({id:j.aid, action, project, priority, why, source:'ui'}); }
  else if(mode==='db'){ const id='a'+Math.random().toString(16).slice(2,12); await db.doc('actions/'+id).set({done:false, action, project, priority, why, updatedAt:new Date().toISOString()}); S.user_action_queue.push({id, action, project, priority, why, source:'ui'}); }
  else throw new Error('저장소 없음');
}
async function logEvent(message, project){ if(mode==='local'){ try{ await api('/api/event', {source:'ui', message, project, kind:'note'}); }catch(e){} } }

// ---------- 날짜 ----------
const GEN = new Date((D.generated||'2026-01-01') + 'T00:00:00');
function rel(d){ if(!d||d==='unknown') return '—'; const m=String(d).match(/\d{4}-\d{2}-\d{2}/); if(!m) return String(d).slice(0,10); const t=new Date(m[0]+'T00:00:00'); const days=Math.round((GEN-t)/86400000); if(days<=0) return '오늘'; if(days===1) return '어제'; if(days<14) return days+'일 전'; if(days<60) return Math.round(days/7)+'주 전'; if(days<365) return Math.round(days/30)+'개월 전'; return (Math.round(days/365*10)/10)+'년 전'; }
function ago(iso){ if(!iso) return '—'; const t=new Date(iso); if(isNaN(t)) return iso; const s=(Date.now()-t)/1000; if(s<90) return '방금'; if(s<3600) return Math.round(s/60)+'분 전'; if(s<86400) return Math.round(s/3600)+'시간 전'; return Math.round(s/86400)+'일 전'; }
function fresh(iso, warnMin=40, critMin=180){ if(!iso) return 'dead'; const m=(Date.now()-new Date(iso))/60000; return m<warnMin?'live':m<critMin?'stale':'dead'; }

// ---------- 보기 설정 (행 높이·열 너비·숨김·정렬·필터) — 바꾸면 저장, 다시 바꿀 때까지 유지 ----------
const DEFAULT_PREFS = {rowH:30, fontPx:12.5, colW:{}, hidden:{}, sort:{}, filters:{}, tab:'overview', v:1};
let prefs = Object.assign({}, DEFAULT_PREFS);
try{ const s=JSON.parse(localStorage.getItem('tower.prefs')||'null'); if(s) prefs=Object.assign({}, DEFAULT_PREFS, s); }catch(_){}
let prefsTimer=null;
function savePrefs(){ try{ localStorage.setItem('tower.prefs', JSON.stringify(prefs)); }catch(_){}
  clearTimeout(prefsTimer); prefsTimer=setTimeout(async()=>{ try{ if(mode==='local') await api('/api/prefs', {prefs}); else if(mode==='db') await db.doc('ui/prefs').set({prefs, updatedAt:new Date().toISOString()}); }catch(_){} }, 600); }
function applyPrefsCss(){ document.documentElement.style.setProperty('--rowh', prefs.rowH+'px'); document.documentElement.style.setProperty('--gridfs', prefs.fontPx+'px'); }
applyPrefsCss();
function mergePrefs(remote){ if(!remote||typeof remote!=='object') return; prefs=Object.assign({}, DEFAULT_PREFS, prefs, remote); applyPrefsCss(); }

// ---------- 공용 표 렌더러 (엑셀식: 틀 고정·정렬·열 필터·열 너비·숨김·키보드·인라인 편집) ----------
const openPops = ()=>document.querySelectorAll('.pop').forEach(p=>p.remove());
function renderGrid(host, cols, rows, opts={}){
  const tabId = opts.tabId || host.id || 'grid';
  const st = prefs.sort[tabId] || (opts.sortK ? {k:opts.sortK, dir:opts.dir||1} : null);
  const colF = (prefs.filters[tabId] && prefs.filters[tabId].cols) || {};
  const visible = cols.filter(c=>!prefs.hidden[c.k]);
  // 열 필터 적용
  let R = rows.filter(r=>visible.every(c=>{ const f=colF[c.k]; if(!f) return true; const v=String(c.val(r)??''); if(f.text && !v.toLowerCase().includes(f.text.toLowerCase())) return false; if(f.values && f.values.length && !f.values.includes(v)) return false; return true; }));
  if(st){ const c = cols.find(c=>c.k===st.k); if(c) R.sort((a,b)=>{ let x=c.sortVal?c.sortVal(a):c.val(a), y=c.sortVal?c.sortVal(b):c.val(b); if(typeof x==='number'||typeof y==='number'){ return ((+x||0)-(+y||0))*st.dir; } return String(x??'').localeCompare(String(y??''))*st.dir; }); }
  const w = c => prefs.colW[c.k] || c.w || 120;
  const colgroup = '<colgroup><col style="width:44px">' + visible.map(c=>`<col style="width:${w(c)}px">`).join('') + '</colgroup>';
  const head = '<tr><th class="rn">#</th>' + visible.map(c=>`<th class="${c.sort!==false?'sortable':''} ${colF[c.k]?'filtered':''}" data-k="${c.k}"><span class="thl">${esc(c.h)}${st&&st.k===c.k?`<span class="arrow">${st.dir>0?'▲':'▼'}</span>`:''}</span>${c.filter!==false?`<button class="fbtn" data-fk="${c.k}" title="필터">▾</button>`:''}<span class="rz" data-rk="${c.k}"></span></th>`).join('') + '</tr>';
  const body = R.map((r,i)=>`<tr class="row" data-id="${opts.rowId?esc(opts.rowId(r)):''}" data-i="${i}"><td class="rn ${opts.runnable&&opts.runnable(r).n?'runnable':''}" title="${opts.runnable?esc(opts.runnable(r).title):''}">${i+1}${opts.runnable&&opts.runnable(r).n?'<span class="rg">▶</span>':''}</td>${visible.map(c=>`<td class="${c.cls||''} ${c.edit?'editable':''}" data-k="${c.k}" title="${esc(c.title?c.title(r):(c.cls==='wrap'?'':String(c.val(r)??'')))}">${c.html?c.html(r):esc(c.val(r))}</td>`).join('')}</tr>`).join('') || `<tr><td colspan="${visible.length+1}" class="empty">해당 없음</td></tr>`;
  host.innerHTML = `<table class="grid" tabindex="0">${colgroup}<thead>${head}</thead><tbody>${body}</tbody></table>`;
  host._rows = R; host._cols = cols; host._opts = opts; host._allRows = rows;
  const table = host.querySelector('table');
  // 정렬
  host.querySelectorAll('th.sortable .thl').forEach(el=>el.addEventListener('click', ()=>{ const k=el.parentElement.getAttribute('data-k'); const cur=prefs.sort[tabId]; prefs.sort[tabId] = (cur&&cur.k===k)?{k, dir:-cur.dir}:{k, dir:1}; savePrefs(); renderGrid(host, cols, rows, opts); }));
  // 열 너비 드래그
  host.querySelectorAll('.rz').forEach(h=>h.addEventListener('mousedown', e=>{ e.preventDefault(); e.stopPropagation(); const k=h.getAttribute('data-rk'); const c=cols.find(x=>x.k===k); const startX=e.clientX, startW=w(c); const idx=visible.indexOf(c)+1; const col=table.querySelectorAll('col')[idx];
    const mv=ev=>{ const nw=Math.max(40, startW+ev.clientX-startX); col.style.width=nw+'px'; prefs.colW[k]=nw; }; const up=()=>{ document.removeEventListener('mousemove',mv); document.removeEventListener('mouseup',up); savePrefs(); }; document.addEventListener('mousemove',mv); document.addEventListener('mouseup',up); }));
  // 열 필터 팝오버
  host.querySelectorAll('.fbtn').forEach(b=>b.addEventListener('click', e=>{ e.stopPropagation(); openPops(); const k=b.getAttribute('data-fk'); const c=cols.find(x=>x.k===k); const f=colF[k]||{}; const vals=[...new Set(rows.map(r=>String(c.val(r)??'')))].sort((a,b)=>a.localeCompare(b)).slice(0,400);
    const pop=el(`<div class="pop"><div class="pt">${esc(c.h)} 필터</div><input type="search" class="ft" placeholder="포함하는 글자" value="${esc(f.text||'')}"><div class="pa"><button data-a="all">모두</button><button data-a="none">없음</button><button data-a="clear">필터 해제</button></div><div class="pl">${vals.map(v=>`<label><input type="checkbox" value="${esc(v)}" ${!f.values||f.values.includes(v)?'checked':''}> <span>${v===''?'(비어있음)':esc(v)}</span></label>`).join('')}</div><div class="pa"><button class="primary" data-a="apply">적용</button></div></div>`);
    document.body.appendChild(pop); const r=b.getBoundingClientRect(); pop.style.left=Math.min(r.left, innerWidth-320)+'px'; pop.style.top=(r.bottom+4)+'px';
    pop.addEventListener('click', ev=>{ const a=ev.target.getAttribute('data-a'); if(!a) return; const boxes=[...pop.querySelectorAll('.pl input')];
      if(a==='all') boxes.forEach(x=>x.checked=true); else if(a==='none') boxes.forEach(x=>x.checked=false);
      else if(a==='clear'){ const F=prefs.filters[tabId]=prefs.filters[tabId]||{}; F.cols=F.cols||{}; delete F.cols[k]; savePrefs(); openPops(); renderGrid(host, cols, rows, opts); if(opts.onFilter) opts.onFilter(); }
      else if(a==='apply'){ const F=prefs.filters[tabId]=prefs.filters[tabId]||{}; F.cols=F.cols||{}; const chosen=boxes.filter(x=>x.checked).map(x=>x.value); const text=pop.querySelector('.ft').value.trim(); if(chosen.length===boxes.length && !text) delete F.cols[k]; else F.cols[k]={values: chosen.length===boxes.length?null:chosen, text}; savePrefs(); openPops(); renderGrid(host, cols, rows, opts); if(opts.onFilter) opts.onFilter(); } });
    pop.querySelector('.ft').focus(); }));
  // 행 클릭 / 키보드 / 인라인 편집
  let selIdx=-1; const trs=[...host.querySelectorAll('tr.row')];
  const select=i=>{ trs.forEach(t=>t.classList.remove('sel')); selIdx=Math.max(0,Math.min(trs.length-1,i)); if(trs[selIdx]){ trs[selIdx].classList.add('sel'); trs[selIdx].scrollIntoView({block:'nearest'}); } };
  trs.forEach(tr=>{ tr.addEventListener('click', e=>{ if(e.target.closest('a,input,button,.editing,.lnk')) return; const rn=e.target.closest('td.rn'); if(rn){ e.stopPropagation(); select(+tr.getAttribute('data-i')); if(opts.onRun) opts.onRun(R[+tr.getAttribute('data-i')], rn); return; } select(+tr.getAttribute('data-i')); if(opts.onRow) opts.onRow(tr.getAttribute('data-id'), R[+tr.getAttribute('data-i')], tr); });
    tr.addEventListener('dblclick', e=>{ const td=e.target.closest('td.editable'); if(!td||!opts.onEdit) return; e.preventDefault(); opts.onEdit(td.getAttribute('data-k'), R[+tr.getAttribute('data-i')], td); }); });
  table.addEventListener('keydown', e=>{ if(e.key==='ArrowDown'){ e.preventDefault(); select(selIdx+1); } else if(e.key==='ArrowUp'){ e.preventDefault(); select(selIdx-1); } else if(e.key==='Enter'&&selIdx>=0&&opts.onRow){ opts.onRow(trs[selIdx].getAttribute('data-id'), R[selIdx], trs[selIdx]); } else if(e.key===' '&&selIdx>=0&&opts.onRun){ e.preventDefault(); opts.onRun(R[selIdx], trs[selIdx].querySelector('td.rn')); } else if(e.key==='Home'){ select(0); } else if(e.key==='End'){ select(trs.length-1); } });
  return R.length;
}
function el(h){ const t=document.createElement('template'); t.innerHTML=h.trim(); return t.content.firstChild; }
document.addEventListener('click', e=>{ if(!e.target.closest('.pop')) openPops(); });
function gridToTSV(host){ const cols=(host._cols||[]).filter(c=>!prefs.hidden[c.k]); const R=host._rows||[]; return [cols.map(c=>c.h).join('\t')].concat(R.map(r=>cols.map(c=>String(c.val(r)??'').replace(/[\t\r\n]+/g,' ')).join('\t'))).join('\n'); }

// ---------- 공통 열 규격 (모든 탭 동일) ----------
const KIND_ORDER = ['사업라인','프로젝트','사이트','자동화','예약작업','프로세스','Codex자동화','하트비트','액션','계정','프로필','정리','자산','리스크','사본','헬스','대기열','저장소','활동','디스크','이벤트','조사영역','지적'];
const COMMON_COLS = [
  {k:'kind',h:'종류',w:78,val:r=>r.kind,sortVal:r=>KIND_ORDER.indexOf(r.kind),html:r=>`<span class="tag">${esc(r.kind)}</span>`},
  {k:'name',h:'이름',w:240,val:r=>r.name,html:r=>`<div class="name">${esc(r.name)}</div>`},
  {k:'status',h:'상태',w:86,val:r=>r.status||'',sortVal:r=>['critical','abandoned','dormant','warning','stale','unknown','idle','active','good','done'].indexOf(r.statusCls),html:r=>r.status?`<span class="pill ${esc(r.statusCls||'unknown')}">${esc(r.status)}</span>${r.manual?' <span class="tag">수동</span>':''}`:'', edit:true},
  {k:'prio',h:'우선/건강',w:80,val:r=>r.prio||'',sortVal:r=>({P0:0,위험:0,P1:1,주의:1,P2:2,정상:3,유휴:4}[r.prio]??9),html:r=>r.prio?`<span class="pill ${esc(r.prioCls||'unknown')}">${esc(r.prio)}</span>`:''},
  {k:'cat',h:'분류',w:120,val:r=>r.cat||''},
  {k:'area',h:'영역',w:140,val:r=>r.area||''},
  {k:'last',h:'마지막 활동',w:100,cls:'num',val:r=>r.last?String(r.last).slice(0,16):'',sortVal:r=>{const m=String(r.last||'').match(/\d{4}-\d{2}-\d{2}/); return m?m[0]:'0000';},html:r=>r.last?`<span title="${esc(r.last)}">${r.lastRel||rel(r.last)}</span>`:'—'},
  {k:'signal',h:'신호',w:110,val:r=>r.signal||'',sortVal:r=>({dead:0,stale:1,live:2}[r.signalCls]??3),html:r=>r.signal?`${r.signalCls?`<span class="dot ${esc(r.signalCls)}"></span>`:''}${esc(r.signal)}`:'—'},
  {k:'next',h:'다음 할 일 / 이유',w:380,cls:'wrap',filter:false,val:r=>r.next||'',html:r=>esc((r.next||'').slice(0,220))+(r.more?` <span class="tag">+${r.more}</span>`:'')},
  {k:'source',h:'출처',w:72,val:r=>r.source||'',html:r=>r.source?`<span class="tag">${esc(r.source)}</span>`:''},
  {k:'loc',h:'위치',w:300,filter:false,val:r=>r.loc||'',html:r=>r.locUrl?`<a href="${esc(r.locUrl)}" target="_blank" rel="noopener" class="mono" style="font-size:11px" title="클릭 = 사이트 열기">${esc(r.loc)}</a>`:/^https?:\/\//i.test(r.loc||'')?`<a href="${esc(r.loc)}" target="_blank" rel="noopener" class="mono" style="font-size:11px" title="클릭 = 열기">${esc(r.loc)}</a>`:/^[A-Za-z]:\\/.test(r.loc||'')?`<span class="path lnk" data-run="folder" data-path="${esc(r.loc)}" title="클릭 = PC 탐색기로 이 폴더 열기">📁 ${esc(r.loc)}</span>`:`<span class="path">${esc(r.loc||'')}</span>`},
  {k:'note',h:'메모',w:180,filter:false,val:r=>r.note||'',html:r=>esc((r.note||'').slice(0,100)), edit:true},
  {k:'num',h:'수치',w:84,cls:'num',filter:false,val:r=>r.num??'',sortVal:r=>typeof r.num==='number'?r.num:-1,html:r=>r.num!=null&&r.num!==''?`${esc(r.num)}${r.numLabel?` <span style="color:var(--muted);font-size:10.5px">${esc(r.numLabel)}</span>`:''}`:'—'},
];
// ---------- 실행 열 ----------
function allLaunchers(){ return (ST.launchers&&ST.launchers.length)?ST.launchers:(D.launchers||[]); }
function normP(s){ return (s||'').toLowerCase().replace(/\//g,'\\').replace(/\\+$/,''); }
function launchersFor(r){ const p=normP(r.loc||''); if(!p||p.startsWith('http')||p.startsWith('account:')) return []; return allLaunchers().filter(l=>normP(l.project)===p); }
function allPrograms(){ return (ST.programs&&ST.programs.length)?ST.programs:((D.state||{}).programs||[]); }
function programsFor(r){ const p=normP(r.loc||''); if(!p||p.startsWith('http')||p.startsWith('account:')) return []; return allPrograms().filter(x=>normP(x.project)===p); }
function lastRunFor(id){ return (ST.runs||[]).find(x=>x.launcher===id); }
const KIND_ICON={'notebook-open':'📓','notebook-run':'🤖','bat':'▶','python':'▶','python-gui':'▶','powershell':'▶','node':'▶','url':'🔗','tower':'⚙'};
function runCell(r){ const ls=launchersFor(r); const p=(r.loc||''); const isFs=/^[A-Za-z]:\\/.test(p);
  const btns=ls.map(l=>{ const lr=lastRunFor(l.id); const st=lr?`<span class="rs ${esc(lr.status)}" title="${esc(lr.started||'')}">${lr.status==='running'?'실행중':lr.status==='done'?'✓':lr.status==='failed'?'✗'+(lr.code??''):lr.status==='error'?'!':''}</span>`:''; return `<button class="rb ${l.confirm?'conf':''}" data-run="${esc(l.id)}" title="${esc((l.kind||'')+' '+(l.target||'')+(l.note?' — '+l.note:''))}">${KIND_ICON[l.kind]||'▶'} ${esc(l.name)}</button>${st}`; }).join('');
  const folder=isFs?`<button class="rb folder" data-run="folder" data-path="${esc(p)}" title="탐색기로 열기">📁</button>`:'';
  return btns+folder; }
function toast(msg, cls){ const t=document.getElementById('toast'); const d=document.createElement('div'); d.className=cls||''; d.textContent=msg; t.appendChild(d); setTimeout(()=>d.remove(), 6000); }
async function runLauncher(id, extra){
  const l=id==='folder'?{name:'폴더 열기',confirm:false}:allLaunchers().find(x=>x.id===id); if(!l) return;
  if(l.confirm && !confirm(`"${l.name}" 을(를) 실행할까요?${l.note?'\n'+l.note:''}`)) return;
  if(mode==='none'){ toast('서버 연결이 없어 실행할 수 없습니다 (로컬 서버 또는 클라우드 주소로 여세요)','err'); return; }
  try{ const j=await api('/api/run', {launcher:id, extra:extra||null, by:'ui'});
    if(j.queued){ toast(`${l.name}: PC에 실행 요청을 보냈습니다 (20초 내 실행)`); watchCmd(j.cid, l.name); }
    else { const r=j.run||{}; toast(`${l.name}: ${r.status==='done'?'실행됨':r.status==='running'?'실행 중 (PID '+r.pid+')':r.status}`, r.status==='error'?'err':'ok'); setTimeout(()=>refreshState(true), 1500); }
  }catch(e){ toast(`${l.name}: 실패 — ${e.message}`,'err'); }
}
function watchCmd(cid, name, cb){ let n=0; const t=setInterval(async()=>{ n++; try{ const r=await fetch('/api/commands?cid='+encodeURIComponent(cid),{cache:'no-store'}); const j=await r.json(); const c=(j.commands||[])[0]; if(c && c.status!=='queued'){ clearInterval(t); const run=c.run||{}; toast(`${name}: PC에서 ${run.status==='done'?'실행됨':run.status==='running'?'실행 중':run.status||c.status}${run.error?' — '+run.error:''}`, (run.status==='error'||run.status==='failed')?'err':'ok'); refreshState(true); if(cb) cb(run); } }catch(_){} if(n>30) clearInterval(t); }, 4000); }
document.addEventListener('click', e=>{ const b=e.target.closest('[data-run]'); if(!b) return; e.stopPropagation(); openPops(); const id=b.getAttribute('data-run'); runLauncher(id, id==='folder'?{path:b.getAttribute('data-path')}:null); });
document.addEventListener('click', e=>{ const b=e.target.closest('[data-prog]'); if(!b) return; e.stopPropagation(); openPops(); openProgram(b.getAttribute('data-prog')); });
document.addEventListener('click', e=>{ const b=e.target.closest('[data-handoff]'); if(!b) return; e.stopPropagation(); openPops(); openHandoff(b.getAttribute('data-handoff')); });
function openHandoff(id){
  const pg=allPrograms().find(x=>x.id===id); if(!pg){ toast('프로그램 없음: '+id,'err'); return; }
  const hp=pg.handoff_path||''; const prev=pg.handoff_preview||[]; const cnt=pg.handoff_count||prev.length;
  const master=(D.resume&&D.resume.index_path)||'';
  const rows=prev.map(x=>`<div style="padding:8px 10px;border:1px solid var(--line2);border-radius:8px;background:var(--surface2);margin-bottom:8px">
    <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:4px"><b>${esc(x.title||'(제목 없음)')}</b><span class="mono" style="color:var(--muted)">${esc(x.date)} · ${esc(x.source)}</span></div>
    <div style="font-size:12.5px;margin-bottom:4px"><span class="tag">지난 작업</span> ${esc(x.done||'')}</div>
    <div style="font-size:12.5px"><span class="tag" style="background:var(--accent-bg);color:var(--accent-ink)">앞으로 할 일</span> ${esc(x.next||'')}</div>
  </div>`).join('') || '<div class="note">요약 미리보기가 없습니다. 폴더의 HANDOFF.md 또는 통합 인계 MD를 열어 확인하세요.</div>';
  const left=`<div class="f"><div class="eyebrow">최근 대화 인계 (누적 ${cnt}건 · 최신순)</div>${rows}</div>`;
  const right=`<div class="f"><div class="eyebrow">인계 MD 파일</div>
    ${hp?`<p class="mono" style="font-size:11.5px;word-break:break-all">${esc(hp)} <button class="copy" data-copy="${esc(hp)}">복사</button></p><div style="margin:6px 0 10px;display:flex;gap:6px;flex-wrap:wrap"><button class="rb" data-run="folder" data-path="${esc(hp)}">📝 HANDOFF.md 열기</button><button class="rb folder" data-run="folder" data-path="${esc(pg.project||'')}">📁 작업 폴더</button></div>`:'<p class="note">개별 폴더 HANDOFF.md 없음 — 아래 통합 인계 MD 참조</p>'}
    <div class="eyebrow" style="margin-top:10px">전체 통합 인계 정본</div>
    <p class="mono" style="font-size:11.5px;word-break:break-all">${esc(master)} <button class="copy" data-copy="${esc(master)}">복사</button></p>
    <div style="margin-top:6px"><button class="rb" data-run="folder" data-path="${esc(master)}">📚 통합 인계 MD 열기</button></div>
    <div class="eyebrow" style="margin-top:12px">새 채팅창 즉시 조회 명령</div>
    <p class="mono" style="font-size:11px">python tower.py handoff ${esc(pg.id)} <button class="copy" data-copy="python tower.py handoff ${esc(pg.id)}">복사</button></p>
  </div>`;
  openModal('📝 작업 인계 · '+pg.name, esc(pg.project||''), left, right);
}
function runMenu(r, td){ const ls=launchersFor(r); const p=(r.loc||''); const isFs=/^[A-Za-z]:\\/.test(p);
  if(r.program){ openProgram(r.program); return; }
  const pgs=programsFor(r); if(pgs.length){ openPops(); const pop=el(`<div class="pop runmenu"><div class="pt">${esc(r.name)}</div><div class="pl">${pgs.map(pg=>`<button class="rb prog" data-prog="${esc(pg.id)}">🖥 ${esc(pg.name)}</button>`).join('')}${runCell(r)}</div></div>`); document.body.appendChild(pop); const b=td.getBoundingClientRect(); pop.style.left=Math.min(b.right+4, innerWidth-320)+'px'; pop.style.top=Math.min(b.top, innerHeight-300)+'px'; return; }
  if(ls.length===1 && !ls[0].confirm){ runLauncher(ls[0].id); return; }
  if(!ls.length && isFs){ runLauncher('folder', {path:p}); return; }
  if(!ls.length){ toast('이 행에는 실행할 것이 없습니다'); return; }
  openPops(); const pop=el(`<div class="pop runmenu"><div class="pt">${esc(r.name)}</div><div class="pl">${runCell(r)}</div></div>`); document.body.appendChild(pop); const b=td.getBoundingClientRect(); pop.style.left=Math.min(b.right+4, innerWidth-320)+'px'; pop.style.top=Math.min(b.top, innerHeight-260)+'px'; }


// ---------- 프로그램 화면 (programs/<id>.json) ----------
let PG=null, pgTimer=null, pgSnapTimer=null;
function pgReport(pg){ const ids=new Set(pg.hb_ids||[]); return (ST.heartbeats||[]).filter(h=>ids.has(h.id)).sort((a,b)=>String(b.ts||'').localeCompare(String(a.ts||'')))[0]||null; }
function pgCatalogStatus(pg){ if(pg.catalog_status) return pg.catalog_status; if(pg.error||(pg.verify&&pg.verify.broken)) return 'warn'; return 'active'; }
function rowFromProgram(pg){ const runs=(ST.runs||[]).filter(x=>x.program===pg.id); const rep=pgReport(pg); let last=runs[0]; if(rep&&(!last||String(rep.ts)>String(last.started||''))) last={started:rep.ts, status:rep.ok===false?'failed':'done', name:'보고: '+(rep.detail||''), by:rep.source||'program', report:true}; const st=pg.error?'오류':!last?'대기':last.status==='running'?'실행 중':last.status==='done'?(last.report?'보고 정상':'마지막 성공'):last.status==='failed'?(last.report?'보고 실패':'마지막 실패'):'오류'; const cls=pg.error?'abandoned':!last?'dormant':last.status==='running'?'active':last.status==='done'?'done':'abandoned'; const grp=pg.group||pg.cat||'프로그램'; const sub=[pg.mcp?'MCP:'+pg.mcp:'', pg.cat||'', pg.area||''].filter(Boolean).join(' · '); const search=[pg.id, pg.name, grp, pg.cat, pg.area, pg.mcp, ...(pg.tags||[]), pg.desc, pg.project].filter(Boolean).join(' ').toLowerCase(); return {id:'pg:'+pg.id, kind:'프로그램', name:pg.name, status:st, statusCls:cls, prio:(pg.verify&&pg.verify.broken)?'연결 끊김 '+pg.verify.broken:'', prioCls:'critical', cat:grp, area:sub, last:last?last.started:'', lastRel:last?ago(last.started):'', signal:(pg.verify?(pg.verify.broken?'연결 ✗ '+pg.verify.broken+' · ':'연결 ✓ · '):'')+(pg.summary||pg.error||''), signalCls:((pg.verify&&pg.verify.broken)||pg.error)?'dead':(pg.verify?'live':''), next:pg.desc||'', source:'programs/'+pg.id+'.json', loc:pg.project||'', note:last?`${last.name} · ${last.by||''}`:(pg.tags&&pg.tags.length?pg.tags.slice(0,5).join(', '):''), num:pg.steps||0, numLabel:'단계', program:pg.id, _search:search, open:()=>openProgram(pg.id)}; }
function rowsPrograms(){ return allPrograms().map(rowFromProgram); }
function pgRuns(){ return PG?(ST.runs||[]).filter(x=>x.program===PG.id):[]; }
function pgStepStatus(stepId){ const r=pgRuns().find(x=>x.step===stepId); if(!r) return ''; return `<span class="rs ${esc(r.status)}" title="${esc(r.started||'')}${r.error?' — '+esc(r.error):''}">${r.status==='running'?'실행중':r.status==='done'?'✓ '+esc((r.ended||'').slice(5,16)):r.status==='failed'?'✗ exit '+(r.code??''):r.status==='error'?'! 오류':''}</span>`; }
function fmtSize(b){ if(b==null) return ''; if(b<1024) return b+' B'; if(b<1048576) return (b/1024).toFixed(0)+' KB'; if(b<1073741824) return (b/1048576).toFixed(1)+' MB'; return (b/1073741824).toFixed(2)+' GB'; }
function fileLink(path,label){ if(!path) return ''; if(isCloud||mode!=='local') return `<span class="note" title="PC의 로컬 판(127.0.0.1:8790)에서만 열림">${esc(label)}</span>`; return `<a href="/files/${encodeURI(path.replace(/\\/g,'/'))}" target="_blank" rel="noopener">${esc(label)}</a>`; }
async function fetchRuns(){ try{ const r=await fetch('/api/launchers',{cache:'no-store'}); const j=await r.json(); const map=new Map((j.runs||[]).map(x=>[x.run_id,x])); (j.commands||[]).forEach(c=>{ if(c.run&&c.run.run_id&&!map.has(c.run.run_id)) map.set(c.run.run_id,c.run); }); ST.runs=[...map.values()].sort((a,b)=>String(b.started||'').localeCompare(String(a.started||''))); if(j.launchers&&j.launchers.length) ST.launchers=j.launchers; }catch(_){} }
async function openProgram(id){
  const meta=allPrograms().find(x=>x.id===id); if(!meta){ toast('프로그램 정의 없음: '+id,'err'); return; }
  openModal(meta.name, `${esc(meta.project||'')} · <span class="tag">프로그램 화면</span>`, '<div class="note">불러오는 중…</div>', '');
  $('.modal').classList.add('prog'); PG={id, def:meta, snap:null, rid:null};
  if(mode==='none'){ renderProgram(); return; }
  await reloadProgram(false); if(PG&&PG.id===id) renderProgram();
  // 실시간: 열려 있는 동안 폴더 지문(fp)이 바뀌면 다시 그린다 (로컬 15초, 클라우드 60초 — PC 감시가 올린 것을 읽음)
  if(pgSnapTimer) clearInterval(pgSnapTimer);
  pgSnapTimer=setInterval(async()=>{ if(!PG||PG.id!==id||pgTimer) return; const before=(PG.snap||{}).fp; await reloadProgram(false); if(PG&&PG.id===id&&(PG.snap||{}).fp!==before){ renderProgram(); toast('폴더 변경 감지 — 화면 갱신','ok'); } }, isCloud?60000:15000);
}
async function reloadProgram(rerender){ if(!PG) return; const id=PG.id; try{ const r=await fetch('/api/program?id='+encodeURIComponent(id),{cache:'no-store'}); const j=await r.json(); if(j.ok&&PG&&PG.id===id){ PG.def=j.program||PG.def; PG.snap=j.snapshot||PG.snap; PG.verify=j.verify||PG.verify; } }catch(_){} await fetchRuns(); if(rerender&&PG&&PG.id===id) renderProgram(); }
function renderPanel(p, data){
  const items=data.items||[]; const n=data.count!=null?data.count:items.length; let body='';
  if(data.missing) body=`<div class="note" style="padding:8px">폴더 없음: ${esc(data.path||p.path||'')}</div>`;
  else if(data.error) body=`<div class="note" style="padding:8px">${esc(data.error)}</div>`;
  else if(p.type==='slots') body=`<table class="pt"><thead><tr><th>슬롯</th><th>제목</th><th class="num">이미지</th><th>품질</th><th></th></tr></thead><tbody>${items.map(x=>`<tr class="pr" data-path="${esc(x.path)}" title="클릭 = 이 글 폴더를 PC 탐색기로 열기"><td class="mono">${esc(x.name)}</td><td class="wrap">${esc(x.title||'')}</td><td class="num">${x.images??''}</td><td>${!x.quality?'—':(x.quality.passed?'<span class="pill active">통과</span>':`<span class="pill abandoned" title="${esc(x.quality.first||'')}">오류 ${x.quality.errors}</span>`)}</td><td class="nw">${fileLink(x.preview,'미리보기')} ${fileLink(x.content,'본문')} <button class="rb folder" data-run="folder" data-path="${esc(x.path)}" title="탐색기">📁</button></td></tr>`).join('')||'<tr><td colspan="5" class="note">비어 있음</td></tr>'}</tbody></table>`;
  else if(p.type==='scripts') body=`<table class="pt"><thead><tr><th>스크립트</th><th>설명</th><th>수정</th><th></th></tr></thead><tbody>${items.map(x=>`<tr><td class="mono"><a href="#" class="code" data-open="${esc(x.path)}" title="클릭 = 코드 확인 (편집기로 바로 열기)">${esc(x.name)}</a></td><td class="wrap">${esc(x.doc||'')}</td><td class="mono">${esc((x.mtime||'').slice(5,16))}</td><td class="nw"><button class="rb ${x.confirm?'conf':''}" data-script="${esc(x.name)}" data-confirm="${x.confirm?1:0}" title="${x.confirm?'확인 후 실행 (발행·예약 계열)':'실행'}">▶</button> ${pgStepStatus('script:'+x.name)}</td></tr>`).join('')||'<tr><td colspan="4" class="note">비어 있음</td></tr>'}</tbody></table>`;
  else body=`<table class="pt"><thead><tr><th>이름</th><th>수정</th><th class="num">크기</th></tr></thead><tbody>${items.map(x=>`<tr class="pr" data-path="${esc(x.path)}" title="클릭 = PC에서 열기 (폴더는 탐색기, 파일은 기본 프로그램)"><td class="mono">${x.dir?'📁 ':''}${esc(x.name)}</td><td class="mono">${esc((x.mtime||'').slice(5,16))}</td><td class="num">${x.dir?'':fmtSize(x.size)}</td></tr>`).join('')||'<tr><td colspan="3" class="note">비어 있음</td></tr>'}</tbody></table>`;
  return `<div class="pnl"><div class="pnh"><b>${esc(p.title)}</b><span class="n">${n}${data.fails?` · 품질오류 ${data.fails}`:''}</span><button class="rb folder" data-run="folder" data-path="${esc(data.path||p.path||'')}" title="탐색기">📁</button></div>${body}</div>`;
}
function renderProgram(){
  if(!PG) return; const d=PG.def||{}, s=PG.snap||{}; const panels=s.panels||{}; const v=PG.verify||{}; const brokenMap={}; (v.checks||[]).forEach(c=>{ if(!c.ok||c.warn) brokenMap[c.what]=c; });
  const vr=d.verify?pgRuns().find(x=>x.step===d.verify&&x.status==='done'):null; const lastVerify=d.verify?`<span class="pill ${vr?'active':'dormant'}" title="자체검사 단계(${esc(d.verify)})의 마지막 성공">검증 ${vr?'✓ '+esc((vr.ended||vr.started||'').slice(5,16)):'기록 없음'}</span> `:'';
  const rep=pgReport(d); const rbadge=rep?`<span class="pill ${rep.ok===false?'abandoned':'active'}" title="프로그램이 스스로 보낸 결과 신호 (${esc(rep.id)} · ${esc(rep.ts||'')})">보고 ${rep.ok===false?'✗':'✓'} ${esc((rep.ts||'').slice(5,16))} ${esc((rep.detail||'').slice(0,60))}</span> `:((d.hb_ids||[]).length?'<span class="pill unknown" title="아직 프로그램이 결과를 보고한 적 없음">보고 없음</span> ':'');
  const vbadge=v.ts?`<span class="pill ${v.broken?'abandoned':(v.warn?'dormant':'active')}" title="모든 버튼·링크가 실제 파일·주소·실행기와 이어져 있는지 점검한 결과 (${esc(v.ts)})">연결 ${v.broken?'✗ '+v.broken+' 끊김':'✓ 정상'}${v.warn?' · 안 떠 있음 '+v.warn:''}</span> `:'<span class="pill unknown">연결 미점검</span> ';
  const vals={}; (d.inputs||[]).forEach(i=>{ const e=$('#pi-'+i.k); if(e) vals[i.k]=e.value; });
  const pgMeta=allPrograms().find(x=>x.id===PG.id)||{};
  const hBtn=(pgMeta.handoff_path||(pgMeta.handoff_count>0))?`<button class="chip code" data-handoff="${esc(PG.id)}" title="지난 작업·앞으로 할 일 인계 보기">📝 작업 인계${pgMeta.handoff_count?' ('+pgMeta.handoff_count+')':''}</button>`:'';
  const links=hBtn+(d.code?`<button class="chip code" data-open="${esc(d.code)}" title="${esc(d.code)} — 노트북은 주피터, 파일·폴더는 편집기로">📓 코드 확인</button>`:'')+(d.links||[]).map(l=>l.url?`<a class="chip" href="${esc(l.url)}" target="_blank" rel="noopener">🔗 ${esc(l.name)}</a>`:`<button class="chip" data-run="folder" data-path="${esc(l.path)}" title="${esc(l.path)}">📁 ${esc(l.name)}</button>`).join('');
  const inputs=(d.inputs||[]).map(inp=>{ const v=vals[inp.k]!==undefined?vals[inp.k]:(inp.default??''); let ctl=''; if(inp.type==='select'){ const items=((panels[inp.from]||{}).items||[]).map(x=>x.name); ctl=`<select id="pi-${esc(inp.k)}">${items.map(x=>`<option ${x===v?'selected':''}>${esc(x)}</option>`).join('')}</select>`; } else if(inp.type==='textarea'){ ctl=`<textarea id="pi-${esc(inp.k)}" maxlength="4000" placeholder="${esc(inp.placeholder||'')}">${esc(v)}</textarea>`; } else ctl=`<input id="pi-${esc(inp.k)}" type="${inp.type==='number'?'number':'text'}" value="${esc(v)}" placeholder="${esc(inp.placeholder||'')}">`; return `<label class="pin"><span>${esc(inp.label)}</span>${ctl}</label>`; }).join('');
  const steps=(d.steps||[]).map((st,i)=>{ const bk=brokenMap['단계 '+st.name]||brokenMap['단계 '+st.name+' (파이썬)']||brokenMap['단계 '+st.name+' (venv)']||brokenMap['단계 '+st.name+' (jupyter)']; return `<div class="stp"><button class="sb ${st.confirm?'conf':''} ${bk?(bk.ok?'warn':'broken'):''}" data-step="${esc(st.id)}" title="${esc(bk?((bk.ok?'지금 안 떠 있음: ':'연결 끊김: ')+bk.why+' — '+bk.target):(st.desc||''))}"><span class="sn">${bk&&!bk.ok?'✗':i+1}</span><span class="st">${esc(st.name)}</span>${st.confirm?'<span class="cf" title="실행 전 확인창">확인</span>':''}</button><div class="sd">${esc(st.desc||'')} ${st.code?`<a href="#" class="code" data-open="${esc(st.code)}" title="코드 확인: ${esc(st.code)}">코드</a> `:''}${pgStepStatus(st.id)}</div></div>`; }).join('');
  const vlist=(v.checks||[]).filter(c=>!c.ok||c.warn); const vpanel=vlist.length?`<div class="pnl warnp"><div class="pnh"><b>연결 점검</b><span class="n">끊김 ${v.broken||0} · 안 떠 있음 ${v.warn||0} · ${ago(v.ts)}</span></div><table class="pt"><thead><tr><th>연결점</th><th>대상</th><th>문제</th></tr></thead><tbody>${vlist.map(c=>`<tr><td>${esc(c.what)}</td><td class="mono wrap">${esc(c.target)}</td><td class="${c.ok?'':'bad'}">${esc(c.why)}</td></tr>`).join('')}</tbody></table></div>`:'';
  const pnls=vpanel+(d.panels||[]).map(p=>renderPanel(p, panels[p.id]||{})).join('');
  const runs=pgRuns().slice(0,15); if(!PG.rid&&runs.length) PG.rid=runs[0].run_id;
  const cur=runs.find(r=>r.run_id===PG.rid)||{};
  $('#m-left').innerHTML=`<div class="pg">
    <div class="pgh"><p>${esc(d.desc||'')}${d.error?` <span class="pill abandoned">정의 오류: ${esc(d.error)}</span>`:''}</p><div class="pgl">${links}</div><div class="note">${vbadge}${rbadge}${lastVerify}${!isCloud&&mode!=='none'?'<button class="chip" id="pg-verify" title="이 화면의 모든 단계·링크·패널이 실제 대상과 이어져 있는지 지금 실측">연결 점검</button> ':''}${s.ts?`폴더 상태 ${ago(s.ts)}${isCloud?' — PC가 매일 04:00·실행 후 올림':''}`:(mode==='none'?'서버 연결 없음 — 정의만 표시':'폴더 상태 없음 (PC가 아직 올리지 않음)')} <button class="chip" id="pg-refresh">새로고침</button>${isCloud?' <span>클라우드: 버튼을 누르면 PC가 20초 안에 실행합니다</span>':''}</div></div>
    <div class="pgb">
      <div class="pgs"><div class="eyebrow">단계 (순서대로 클릭)</div>${inputs?`<div class="pgi">${inputs}</div>`:''}${steps||'<div class="note">단계 없음</div>'}</div>
      <div class="pgp">${pnls||'<div class="note">패널 없음</div>'}</div>
    </div>
    <div class="pglog"><div class="pglh"><span class="eyebrow">실행 로그</span><select id="pg-runs">${runs.map(r=>`<option value="${esc(r.run_id)}" ${r.run_id===PG.rid?'selected':''}>${esc((r.started||'').slice(5,16))} ${esc(r.name)} · ${esc(r.status)}${r.code!=null?' exit '+r.code:''}${r.by?' · '+esc(r.by):''}</option>`).join('')||'<option value="">실행 기록 없음</option>'}</select>${cur.status==='running'&&!isCloud?`<button class="chip" id="pg-stop">중지</button>`:''}${cur.log&&!isCloud?`<a class="chip" href="/api/runs/log?rid=${esc(cur.run_id)}&n=200000" target="_blank">전체 로그</a>`:''}</div><pre id="pg-log"></pre></div>
  </div>`;
  $('#m-right').innerHTML='';
  $('#m-left').querySelectorAll('[data-step]').forEach(b=>b.addEventListener('click', ()=>runStep(b.getAttribute('data-step'))));
  $('#m-left').querySelectorAll('[data-script]').forEach(b=>b.addEventListener('click', ()=>runScript(b.getAttribute('data-script'), b.getAttribute('data-confirm')==='1')));
  $('#m-left').querySelectorAll('tr.pr[data-path]').forEach(tr=>tr.addEventListener('click', e=>{ if(e.target.closest('a,button')) return; runLauncher('folder', {path:tr.getAttribute('data-path')}); }));
  $('#m-left').querySelectorAll('[data-open]').forEach(b=>b.addEventListener('click', e=>{ e.preventDefault(); e.stopPropagation(); const p=b.getAttribute('data-open'); runProgram({program:PG.id, open:p}, '코드 열기: '+p.split(/[\\/]/).pop()); }));
  $('#pg-refresh').addEventListener('click', ()=>reloadProgram(true));
  const vb=$('#pg-verify'); if(vb) vb.addEventListener('click', async()=>{ vb.textContent='점검 중…'; const id=PG.id; try{ const r=await fetch('/api/verify?id='+encodeURIComponent(id),{cache:'no-store'}); const j=await r.json(); if(j.ok&&PG&&PG.id===id){ PG.verify=j.verify; toast(`연결 점검: ${j.verify.broken?'끊김 '+j.verify.broken+'개':'전부 정상'}${j.verify.warn?' · 안 떠 있음 '+j.verify.warn:''}`, j.verify.broken?'err':'ok'); } }catch(e){ toast('점검 실패: '+e.message,'err'); } if(PG&&PG.id===id) renderProgram(); });
  $('#pg-runs').addEventListener('change', e=>{ PG.rid=e.target.value; pollLog(true); });
  const stp=$('#pg-stop'); if(stp) stp.addEventListener('click', async()=>{ if(!confirm('실행 중인 프로세스를 강제 종료할까요?')) return; try{ await api('/api/stop',{run_id:PG.rid}); toast('중지 요청 보냄'); }catch(e){ toast('중지 실패: '+e.message,'err'); } });
  pollLog(true);
}
async function runStep(stepId){
  const st=(PG.def.steps||[]).find(x=>x.id===stepId); if(!st) return;
  if(st.confirm && !confirm(`"${st.name}" 을(를) 실행할까요?${st.desc?'\n'+st.desc:''}`)) return;
  const params={}; (PG.def.inputs||[]).forEach(i=>{ const e=$('#pi-'+i.k); if(e) params[i.k]=e.value; });
  await runProgram({program:PG.id, step:stepId, params}, st.name);
}
async function runScript(name, conf){ if(conf && !confirm(`"${name}" 을(를) 실행할까요?\n발행·예약 계열 스크립트는 크롬을 점유합니다.`)) return; await runProgram({program:PG.id, script:name}, name); }
async function runProgram(extra, name){
  if(mode==='none'){ toast('서버 연결이 없어 실행할 수 없습니다 (로컬 서버 또는 클라우드 주소로 여세요)','err'); return; }
  const pid=PG&&PG.id;
  try{ const j=await api('/api/run', {launcher:'program', extra, by:'ui'});
    if(j.queued){ toast(`${name}: PC에 실행 요청을 보냈습니다 (20초 내 실행)`); watchCmd(j.cid, name, run=>{ if(PG&&PG.id===pid){ if(run&&run.run_id) PG.rid=run.run_id; reloadProgram(true); } }); }
    else { const r=j.run||{}; if(PG&&PG.id===pid) PG.rid=r.run_id; toast(`${name}: ${r.status==='done'?'실행됨':r.status==='running'?'실행 중 (PID '+r.pid+')':r.status}${r.error?' — '+r.error:''}`, r.status==='error'?'err':'ok'); await fetchRuns(); if(PG&&PG.id===pid) renderProgram(); }
  }catch(e){ toast(`${name}: 실패 — ${e.message}`,'err'); }
}
function pollLog(now){
  if(pgTimer){ clearInterval(pgTimer); pgTimer=null; } if(!PG) return;
  const tick=async()=>{ if(!PG) return 'gone'; const pre=$('#pg-log'); if(!pre) return 'gone'; const run=(ST.runs||[]).find(x=>x.run_id===PG.rid)||{}; let text='';
    if(PG.rid&&!isCloud){ try{ const r=await fetch('/api/runs/log?rid='+encodeURIComponent(PG.rid)+'&n=8000',{cache:'no-store'}); const j=await r.json(); text=j.log||''; }catch(_){} }
    if(!text) text=run.log_tail||run.note||run.error||(run.status==='running'?(isCloud?'실행 중… (끝나면 PC가 로그 꼬리를 올립니다)':'실행 중… (출력 대기)'):(PG.rid?'(로그 없음 — 새 창·파일 열기 종류)':'단계 버튼을 누르면 여기에 로그가 흐릅니다'));
    const atEnd=pre.scrollTop+pre.clientHeight>=pre.scrollHeight-8; pre.textContent=text; if(atEnd) pre.scrollTop=pre.scrollHeight; return run.status; };
  if(now) tick();
  const cur0=(ST.runs||[]).find(x=>x.run_id===PG.rid)||{};
  if(cur0.status==='running') pgTimer=setInterval(async()=>{ if(!PG){ clearInterval(pgTimer); pgTimer=null; return; } await fetchRuns(); const st=await tick(); if(st!=='running'){ clearInterval(pgTimer); pgTimer=null; if(st!=='gone'){ const keep=PG.rid; await reloadProgram(false); if(PG){ PG.rid=keep; renderProgram(); } } } }, isCloud?5000:2000);
}

// ---------- 행 매핑 (각 항목 → 공통 열) ----------
function rowProject(p, kindLabel){
  const s=effStatus(p); const o=overrides[p.id]||{}; const uc=p.url_checks||[]; const hb=hbFor(p);
  let signal='', signalCls='';
  if(hb){ signalCls = hb.ok===false?'dead':fresh(hb.ts); signal = `하트비트 ${ago(hb.ts)}`; }
  else if(uc.length){ signalCls = p.dead&&!p.live?'dead':p.dead?'stale':'live'; signal = `URL ${p.live}/${p.live+p.dead}`; }
  const acc=(p.path||'').startsWith('account:');
  return {id:p.id, kind:kindLabel||(acc?(p.path.includes('chrome-profile')?'프로필':'계정'):/^\[계정\]/.test(p.name)?'계정':'프로젝트'), name:p.name.replace(/^\[계정\]\s*/,''), status:STATUS_KO[s], statusCls:s, manual:!!o.status,
    prio:'', cat:p.category, area:p.area, last:p.last_activity, signal, signalCls, next:(p.next_actions||[])[0]||'', more:Math.max(0,(p.next_actions||[]).length-1),
    source:/코덱스|계정·프로필/.test(p.area||'')?'코덱스':'조사', loc:acc?'':p.path, note:o.note||'', num:p.git_uncommitted>0?p.git_uncommitted:(p.size_gb!=null?p.size_gb:null), numLabel:p.git_uncommitted>0?'미커밋':(p.size_gb!=null?'GB':''), p, open:()=>openProject(p.id)};
}
function rowsLines(){ return (S.business_lines||[]).map((b,i)=>({id:'line'+i, kind:'사업라인', name:b.name, status:HEALTH_KO[b.health]||b.health, statusCls:b.health, prio:b.health==='critical'?'위험':b.health==='warning'?'주의':b.health==='good'?'정상':'유휴', prioCls:b.health, cat:'사업 라인', area:'', last:'', signal:'', next:b.health_reason||'', source:'총괄', loc:'', note:b.revenue_status||'', num:(b.project_paths||[]).length, numLabel:'프로젝트', open:()=>openLine(i)})); }
function rowsProjects(){ return P.filter(p=>!(p.path||'').startsWith('account:')&&!/^\[계정\]/.test(p.name)).map(p=>rowProject(p)); }
function rowsAccounts(){ return accountRows().map(p=>rowProject(p)); }
function rowsSites(){ return siteRows().map(({u,p})=>({id:p.id, kind:'사이트', business:BUSINESS_BY_URL.get(websiteUrlKey(u.url))||'', name:u.title||u.url.replace(/^https?:\/\//,''), status:u.alive?'살아있음':'죽음', statusCls:u.alive?'active':'abandoned', prio:'', cat:p.category, area:p.area, last:p.last_activity, signal:`HTTP ${u.http_status||0}`, signalCls:u.alive?'live':'dead', next:u.note||(p.next_actions||[])[0]||'', source:'실측', loc:u.url, locUrl:u.url, note:(overrides[p.id]||{}).note||'', num:null, p, open:()=>openProject(p.id)})); }
function rowsAuto(){
  const col=ST.collected||{}; const out=autoRows().map(p=>rowProject(p,'자동화'));
  (col.tasks||[]).forEach(t=>out.push({kind:'예약작업', name:t.name, status:/Ready|준비/.test(t.state)?'켜짐':/Running|실행/.test(t.state)?'실행중':'꺼짐', statusCls:/Ready|준비|Running|실행/.test(t.state)?'active':'stale', prio:String(t.result)==='0'||t.result===''?'':'주의', prioCls:'warning', cat:'Windows', area:'자동실행·상주프로세스', last:t.last||'', lastRel:t.last?ago(t.last.replace(' ','T')+':00+09:00'):'—', signal:t.result!==''?`결과 ${t.result}`:'', signalCls:String(t.result)==='0'?'live':(t.result===''?'':'dead'), next:t.next?`다음 ${t.next}`:'', source:'수집기', loc:t.action||'', note:'', num:null, open:()=>openText('예약작업 '+t.name, t.action||'', `상태 ${t.state}\n마지막 실행 ${t.last||'—'} (결과 ${t.result})\n다음 실행 ${t.next||'—'}\n\n명령: ${t.action||''}`)}));
  (col.processes||[]).filter(p=>p.tag&&!['Claude','Codex'].includes(p.tag)).forEach(p=>out.push({kind:'프로세스', name:`${p.tag} (PID ${p.pid})`, status:'실행중', statusCls:'active', prio:'', cat:p.name, area:'자동실행·상주프로세스', last:p.started||'', lastRel:p.started?ago(p.started.replace(' ','T')+':00+09:00'):'', signal:'', next:'', source:'수집기', loc:p.cmd||'', note:'', num:p.pid, numLabel:'PID', open:()=>openText(`프로세스 ${p.tag}`, String(p.pid), p.cmd||'')}));
  (col.codex_automations||[]).forEach(c=>out.push({kind:'Codex자동화', name:c.name||c.id, status:/active/i.test(c.status)?'켜짐':'꺼짐', statusCls:/active/i.test(c.status)?'active':'stale', prio:'', cat:c.schedule||'', area:'자동실행·상주프로세스', last:c.mtime||'', signal:'', next:'', source:'수집기', loc:`~/.codex/automations/${c.id}`, note:'', num:null, open:()=>openText('Codex 자동화 '+(c.name||c.id), c.id, `상태 ${c.status}\n주기 ${c.schedule}\n수정 ${c.mtime}`)}));
  (ST.heartbeats||[]).forEach(h=>{ const f=h.ok===false?'dead':fresh(h.ts,...(DAILY_HB.has(h.id)?[1500,3000]:[60,720])); out.push({kind:'하트비트', name:h.id, status:h.ok===false?'실패':f==='live'?'정상':f==='stale'?'지연':'끊김', statusCls:h.ok===false?'abandoned':f==='live'?'active':f==='stale'?'dormant':'stale', prio:'', cat:h.source||'', area:'자동실행·상주프로세스', last:h.ts, lastRel:ago(h.ts), signal:h.detail||'', signalCls:f, next:'', source:'수집기', loc:`state/heartbeats/${h.id}.json`, note:'', num:null, open:()=>openText('하트비트 '+h.id, h.source||'', JSON.stringify(h,null,1))}); });
  return out;
}
function rowsActions(){ return (S.user_action_queue||[]).map(a=>{ const d=!!doneMap[a.id]; const pj=P.find(p=>a.project&&(p.path===a.project||p.name===a.project||(a.project.length>6&&p.path.toLowerCase().includes(a.project.toLowerCase())))); return {id:a.id, kind:'액션', name:a.action, status:d?'완료':'미완', statusCls:d?'done':(a.priority==='P0'?'abandoned':'dormant'), prio:a.priority, prioCls:a.priority, cat:pj?pj.category:'', area:pj?pj.area:'', last:'', signal:'', next:a.why||'', source:a.source||'조사', loc:a.project||'', note:'', num:null, action:a, open:()=>openAction(a)}; }); }
function rowsCleanup(){
  const out=(S.cleanup_candidates||[]).map((c,i)=>({id:'c'+i, kind:'정리', name:c.path.split(/[\\/]/).filter(Boolean).slice(-2).join('\\'), status:c.safe?'안전':'주의', statusCls:c.safe?'active':'abandoned', prio:c.safe?'':'주의', prioCls:'warning', cat:'공간 회수', area:'', last:'', signal:'', next:c.reason||'', source:'조사', loc:c.path, note:'', num:c.size_gb??null, numLabel:'GB', open:()=>openText('정리 대상', c.path, c.reason||'')}));
  (S.stalled_but_valuable||[]).forEach((s,i)=>out.push({id:'s'+i, kind:'자산', name:s.path.split(/[\\/]/).filter(Boolean).slice(-1)[0], status:'멈춤', statusCls:'dormant', prio:'', cat:'멈춘 자산', area:'', last:'', signal:'', next:(s.what_it_needs?`필요: ${s.what_it_needs} — `:'')+(s.why_valuable||''), source:'조사', loc:s.path, note:'', num:null, open:()=>openText('멈춰 있지만 가치 있는 것', s.path, `왜 가치 있나: ${s.why_valuable}\n\n필요한 것: ${s.what_it_needs||''}`)}));
  (S.risks||[]).forEach((r,i)=>out.push({id:'r'+i, kind:'리스크', name:r.slice(0,70), status:'위험', statusCls:'abandoned', prio:'위험', prioCls:'critical', cat:'리스크', area:'', last:'', signal:'', next:r, source:'조사', loc:'', note:'', num:null, open:()=>openText('리스크', '', r)}));
  (S.duplicates_map||[]).forEach((d,i)=>out.push({id:'d'+i, kind:'사본', name:d.canonical.split(/[\\/]/).filter(Boolean).slice(-1)[0], status:'중복', statusCls:'stale', prio:'', cat:'사본 관계', area:'', last:'', signal:'', next:(d.copies||[]).join(' · '), source:'조사', loc:d.canonical, note:'', num:(d.copies||[]).length, numLabel:'사본', open:()=>openText('사본 관계', d.canonical, (d.copies||[]).join('\n'))}));
  return out;
}
function rowsLive(){
  const col=ST.collected||{}; const out=[];
  (col.health||[]).forEach(h=>out.push({kind:'헬스', name:h.name, status:h.ok?'정상':'죽음', statusCls:h.ok?'active':'abandoned', prio:'', cat:'사이트', area:'', last:col.ts||'', lastRel:col.ts?ago(col.ts):'', signal:`HTTP ${h.status} ${h.ms}ms`, signalCls:h.ok?'live':'dead', next:h.note||'', source:'수집기', loc:h.url, locUrl:h.url, note:'', num:h.ms, numLabel:'ms', open:()=>openText('헬스 '+h.name, h.url, JSON.stringify(h,null,1))}));
  (col.blog||[]).forEach(b=>out.push({kind:'대기열', name:b.name, status:b.dirs==null?'없음':b.dirs>0?'대기중':'비어있음', statusCls:b.dirs==null?'unknown':b.dirs>0?'dormant':'stale', prio:'', cat:'블로그', area:'블로그-자동화', last:b.newest||'', lastRel:b.newest?ago(b.newest.replace(' ','T')+':00+09:00'):'', signal:'', next:'', source:'수집기', loc:b.path, note:'', num:b.dirs, numLabel:'폴더', open:()=>openText('대기열 '+b.name, b.path, JSON.stringify(b,null,1))}));
  (col.git||[]).forEach(g=>out.push({kind:'저장소', name:g.repo.split(/[\\/]/).filter(Boolean).slice(-1)[0], status:g.error?'오류':g.dirty>0?'미커밋':'깨끗', statusCls:g.error?'unknown':g.dirty>0?'dormant':'active', prio:g.has_remote?'':'주의', prioCls:'warning', cat:'git', area:'', last:g.last_commit||'', signal:g.has_remote?'원격 있음':'원격 없음', signalCls:g.has_remote?'live':'dead', next:g.has_remote?'':'원격 저장소 없음 — 백업 없음', source:'수집기', loc:g.repo, note:'', num:g.dirty, numLabel:'미커밋', open:()=>openText('저장소', g.repo, JSON.stringify(g,null,1))}));
  (col.activity||[]).forEach(a=>out.push({kind:'활동', name:a.name, status:'', prio:'', cat:'라인 루트', area:'', last:a.newest||'', lastRel:a.newest?ago(a.newest.replace(' ','T')+':00+09:00'):'—', signal:'', next:'', source:'수집기', loc:a.path, note:'', num:null, open:()=>openText('활동 '+a.name, a.path, `최신 변경 ${a.newest||'—'}`)}));
  (col.disks||[]).forEach(d=>out.push({kind:'디스크', name:d.drive+':', status:d.free_gb<60?'부족':'여유', statusCls:d.free_gb<60?'abandoned':'active', prio:d.free_gb<60?'위험':'', prioCls:'critical', cat:'디스크', area:'', last:col.ts||'', lastRel:col.ts?ago(col.ts):'', signal:`여유 ${d.free_gb} GB`, signalCls:d.free_gb<60?'dead':'live', next:'', source:'수집기', loc:d.drive+':\\', note:'', num:d.used_gb, numLabel:'GB 사용', open:()=>openText('디스크 '+d.drive, '', JSON.stringify(d,null,1))}));
  (ST.events||[]).forEach((e,i)=>out.push({kind:'이벤트', name:e.message, status:e.level==='error'?'오류':e.level==='warn'?'주의':'정보', statusCls:e.level==='error'?'abandoned':e.level==='warn'?'dormant':'done', prio:'', cat:e.kind||'', area:'', last:e.ts, lastRel:ago(e.ts), signal:'', next:'', source:e.source||'', loc:e.project||'', note:'', num:null, open:()=>openText('이벤트', e.project||'', JSON.stringify(e,null,1))}));
  return out;
}
function rowsMeta(){
  const out=(D.areas||[]).map((a,i)=>({id:'m'+i, kind:'조사영역', name:a.area, status:a.verifier_confidence==='high'?'확신 높음':a.verifier_confidence==='medium'?'확신 중간':'확신 낮음', statusCls:a.verifier_confidence==='high'?'active':a.verifier_confidence==='medium'?'dormant':'stale', prio:'', cat:'조사', area:a.area, last:D.generated, signal:'', next:(a.notes||''), source:'클로드', loc:'', note:a.verifier_notes||'', num:(a.corrections||[]).length, numLabel:'정정', open:()=>openText('조사 영역 '+a.area, '', (a.notes||'')+'\n\n[검증자 노트]\n'+(a.verifier_notes||''))}));
  (C.missing_areas||[]).forEach((g,i)=>out.push({id:'g'+i, kind:'지적', name:g.what, status:'빈틈', statusCls:'dormant', prio:'', cat:'비평', area:'', last:'', signal:'', next:g.why_it_matters||'', source:g.source==='codex'?'코덱스':'클로드', loc:g.where_to_look||'', note:'', num:null, open:()=>openText('빈틈', g.where_to_look||'', `${g.what}\n\n${g.why_it_matters||''}`)}));
  (C.suspicious_entries||[]).forEach((s,i)=>out.push({id:'x'+i, kind:'지적', name:s.problem, status:'의심', statusCls:'stale', prio:'', cat:'비평', area:'', last:'', signal:'', next:'', source:s.source==='codex'?'코덱스':'클로드', loc:s.path||'', note:'', num:null, open:()=>openText('의심 항목', s.path||'', s.problem)}));
  return out;
}
const BUSINESS_SITES = D.website_businesses || [];
function websiteUrlKey(address){
  try{
    const url = new URL(address);
    return url.host + url.pathname.replace(/\/$/, '');
  }catch(_){ return ''; }
}
const BUSINESS_BY_URL = new Map(BUSINESS_SITES.flatMap(site=>
  site.urls.map(url=>[websiteUrlKey(url), site.business])
));
const BUSINESS_COL = {k:'business',h:'사업 구분',w:110,val:r=>r.business||''};
const SITE_COLS = [...COMMON_COLS.slice(0, 3), BUSINESS_COL, ...COMMON_COLS.slice(3)];
const WEBSITE_COLS = [
  {k:'name',h:'홈페이지',w:300,val:r=>r.name,html:r=>`<div class="name">${esc(r.name)}</div>`},
  {k:'business',h:'사업 구분',w:110,val:r=>r.status,html:r=>`<span class="pill ${esc(r.statusCls)}">${esc(r.status)}</span>`},
  {k:'markers',h:'확인된 표시',w:165,val:r=>r.markers},
  {k:'review',h:'확인 상태',w:180,val:r=>r.review},
  COMMON_COLS.find(c=>c.k==='loc'),
];
function sheetColumns(tabId){
  if(tabId==='business-sites') return WEBSITE_COLS;
  if(tabId==='sites') return SITE_COLS;
  return COMMON_COLS;
}

function showBusinessWebsites(business){
  cur = 'business-sites';
  const f = prefs.filters[cur] || (prefs.filters[cur] = {});
  Object.assign(f, {q:'', kind:[], status:[business], cols:{}});
  const input = $('input', panel(cur));
  if(input) input.value = '';
  prefs.tab = cur;
  savePrefs();
  drawTabs();
  showPanel();
}

function rowsWebsiteBusinesses(){
  return BUSINESS_SITES.map((site, i)=>({
    id:`business-site-${i}`, kind:'홈페이지', name:site.name,
    status:site.business, statusCls:site.markers.length?'active':'dormant',
    markers:site.markers.join(' · ') || '—', review:site.review,
    loc:site.urls[0] || site.project, locUrl:site.urls[0], program:site.program,
    _search:[site.name, site.business, ...site.markers, site.review, ...site.urls, site.project, site.source].filter(Boolean).join(' ').toLowerCase(),
    open:()=>openBusinessWebsite(site),
  }));
}

function openBusinessWebsite(site){
  const links = site.urls.map(url=>`<div><a href="${esc(url)}" target="_blank" rel="noopener">${esc(url)}</a></div>`).join('');
  const source = /^https?:\/\//i.test(site.source)
    ? `<a href="${esc(site.source)}" target="_blank" rel="noopener">${esc(site.source)}</a>` : esc(site.source);
  const detail = `<div class="f"><div class="eyebrow">확인된 표시</div><p>${esc(site.markers.join(' · ') || '일치하는 표시 없음')}</p></div>`
    + `<div class="f"><div class="eyebrow">확인 상태 · 근거</div><p>${esc(site.review)}</p><div class="ev">${source || '확인 자료 없음'}${site.local_source?`<br>${esc(site.local_source)}`:''}</div></div>`
    + (links?`<div class="f"><div class="eyebrow">홈페이지 주소</div><div class="urls">${links}</div></div>`:'');
  openModal(site.name, esc(site.business), detail, `<div class="f"><div class="eyebrow">프로젝트 경로</div><div class="ev">${esc(site.project)}</div></div>`);
}

function rowsWebsiteBusinessLines(){
  if(!BUSINESS_SITES.length) return [];
  return ['우리 사업','다른 사업'].map((business, i)=>({
    id:`website-business-${i}`, kind:'사업라인', name:`${business} 홈페이지`, cat:'사업 라인',
    next:'클릭하면 홈페이지와 분류 근거를 확인할 수 있습니다.',
    num:BUSINESS_SITES.filter(site=>site.business===business).length, numLabel:'곳',
    open:()=>showBusinessWebsites(business),
  }));
}

function businessLines(){
  const historical = rowsLines().filter(row=>!BUSINESS_SITES.length || true);
  return rowsWebsiteBusinessLines().concat(historical);
}

function rowsOverview(){
  const col=ST.collected||{}; const out=businessLines();
  (col.disks||[]).forEach(d=>out.push({kind:'디스크', name:d.drive+': 여유', status:d.free_gb<60?'부족':'여유', statusCls:d.free_gb<60?'abandoned':'active', prio:d.free_gb<60?'위험':'', prioCls:'critical', cat:'지금 상태', area:'', last:col.ts||'', lastRel:col.ts?ago(col.ts):'', signal:`${d.free_gb} GB`, signalCls:d.free_gb<60?'dead':'live', next:'', source:'수집기', loc:d.drive+':\\', note:'', num:d.used_gb, numLabel:'GB 사용'}));
  const h=(col.health||[]); if(h.length) out.push({kind:'헬스', name:'사이트 헬스', status:h.every(x=>x.ok)?'정상':'일부 죽음', statusCls:h.every(x=>x.ok)?'active':'abandoned', prio:'', cat:'지금 상태', area:'', last:col.ts||'', lastRel:col.ts?ago(col.ts):'', signal:`${h.filter(x=>x.ok).length}/${h.length} 정상`, signalCls:h.every(x=>x.ok)?'live':'dead', next:h.filter(x=>!x.ok).map(x=>x.name).join(', '), source:'수집기', loc:'', note:'', num:h.length, numLabel:'곳', open:()=>{cur='live'; drawTabs(); showPanel();}});
  const t=(col.tasks||[]); if(t.length) out.push({kind:'예약작업', name:'Windows 예약작업', status:'', prio:'', cat:'지금 상태', area:'', last:col.ts||'', lastRel:col.ts?ago(col.ts):'', signal:`${t.filter(x=>/Ready|준비/.test(x.state)).length}/${t.length} 켜짐`, signalCls:'', next:t.filter(x=>/Ready|준비/.test(x.state)).map(x=>x.name).join(', '), source:'수집기', loc:'', note:'', num:t.length, numLabel:'개', open:()=>{cur='auto'; drawTabs(); showPanel();}});
  const pr=(col.processes||[]).filter(p=>p.tag&&!['Claude','Codex'].includes(p.tag)); out.push({kind:'프로세스', name:'상주 프로세스', status:pr.length?'실행중':'없음', statusCls:pr.length?'active':'stale', prio:'', cat:'지금 상태', area:'', last:col.ts||'', lastRel:col.ts?ago(col.ts):'', signal:`${pr.length}개`, signalCls:'', next:pr.map(p=>p.tag).join(', '), source:'수집기', loc:'', note:'', num:pr.length, numLabel:'개', open:()=>{cur='auto'; drawTabs(); showPanel();}});
  (S.user_action_queue||[]).filter(a=>a.priority==='P0'&&!doneMap[a.id]).forEach(a=>out.push(rowsActions().find(r=>r.id===a.id)));
  (ST.events||[]).slice(0,8).forEach(e=>out.push({kind:'이벤트', name:e.message, status:e.level==='error'?'오류':e.level==='warn'?'주의':'정보', statusCls:e.level==='error'?'abandoned':e.level==='warn'?'dormant':'done', prio:'', cat:e.kind||'', area:'', last:e.ts, lastRel:ago(e.ts), signal:'', next:'', source:e.source||'', loc:e.project||'', note:'', num:null, open:()=>openText('이벤트', e.project||'', JSON.stringify(e,null,1))}));
  return out.filter(Boolean);
}
function rowsAll(){ return [].concat(businessLines(), rowsPrograms(), rowsProjects(), rowsSites(), rowsAuto(), rowsActions(), rowsAccounts(), rowsCleanup(), rowsLive(), rowsMeta()); }

// ---------- 시트 렌더 (탭 공통) ----------
function renderSheet(el, tabId, rowsFn, hint, extraBar){
  const columns = sheetColumns(tabId);
  const F = prefs.filters[tabId] || (prefs.filters[tabId] = {q:'', kind:[], status:[], cols:{}});
  if(!el._built){ el.innerHTML=`<div class="bar"><input type="search" placeholder="검색 (이름·위치·할 일·메모)" value="${esc(F.q||'')}"><span class="chips"></span><span class="sp"></span><span class="extra"></span><button class="chip" data-x="tsv" title="보이는 행을 탭 구분 텍스트로 복사 — 엑셀에 바로 붙여넣기">CSV 복사</button><button class="chip" data-x="reset" title="이 탭의 필터·정렬 초기화">필터 초기화</button><span class="hint"></span></div>${tabId==='overview'?`<div class="headline" id="ov-head"></div>`:''}<div class="gridwrap" id="grid-${tabId}"></div>`; el._built=true;
    $('input',el).addEventListener('input', e=>{ F.q=e.target.value; savePrefs(); renderSheet(el, tabId, rowsFn, hint, extraBar); });
    $('.chips',el).addEventListener('click', e=>{ const c=e.target.closest('[data-f]'); if(!c) return; const [g,v]=c.getAttribute('data-f').split(':'); const arr=F[g]||(F[g]=[]); const i=arr.indexOf(v); i>=0?arr.splice(i,1):arr.push(v); savePrefs(); renderSheet(el, tabId, rowsFn, hint, extraBar); });
    el.addEventListener('click', e=>{ const x=e.target.getAttribute && e.target.getAttribute('data-x'); if(x==='tsv'){ const t=gridToTSV($('.gridwrap',el)); navigator.clipboard&&navigator.clipboard.writeText(t).then(()=>{ e.target.textContent='복사됨'; setTimeout(()=>e.target.textContent='CSV 복사',1200); }); } if(x==='reset'){ Object.assign(F, {q:'',kind:[],status:[],cols:{}}); delete prefs.sort[tabId]; savePrefs(); $('input',el).value=''; renderSheet(el, tabId, rowsFn, hint, extraBar); } });
  }
  if(tabId==='overview'){ const h=$('#ov-head',el); h.innerHTML=`<b>${esc(S.headline||'')}</b><span class="mono" style="color:var(--muted);font-size:11px;margin-left:8px">조사 ${esc(D.generated)} · 프로젝트 ${P.length} · 영역 ${(D.areas||[]).length}${ST.generated_state_at?' · 라이브 상태 '+ago(ST.generated_state_at):''}</span>`; h.onclick=()=>openText('전체 진단', '', S.headline||''); }
  const all = rowsFn();
  const kinds=[...new Set(all.map(r=>r.kind))]; const statuses=[...new Set(all.map(r=>r.status).filter(Boolean))];
  $('.chips',el).innerHTML = (kinds.length>1?kinds.map(k=>`<span class="chip ${F.kind.includes(k)?'on':''}" data-f="kind:${esc(k)}">${esc(k)} <span class="n">${all.filter(r=>r.kind===k).length}</span></span>`).join('')+'<span style="width:8px"></span>':'') + statuses.map(s=>`<span class="chip ${F.status.includes(s)?'on':''}" data-f="status:${esc(s)}">${esc(s)} <span class="n">${all.filter(r=>r.status===s).length}</span></span>`).join('');
  if(extraBar) $('.extra',el).innerHTML = extraBar();
  const q=(F.q||'').trim().toLowerCase();
  const qtoks=q?q.split(/\s+/).filter(Boolean):[];
  const rows=all.filter(r=>{ if(F.kind.length&&!F.kind.includes(r.kind)) return false; if(F.status.length&&!F.status.includes(r.status)) return false; if(!qtoks.length) return true; const hay=r._search||(r.name+' '+(r.loc||'')+' '+(r.next||'')+' '+(r.note||'')+' '+(r.area||'')+' '+(r.cat||'')+' '+(r.business||'')).toLowerCase(); return qtoks.every(t=>hay.includes(t)); });
  const host=$('.gridwrap',el);
  const n=renderGrid(host, columns, rows, {tabId, sortK: tabId==='overview'?'kind':'last', dir: tabId==='overview'?1:-1, rowId:r=>r.id||'', runnable:r=>{ const ls=launchersFor(r); const fs=/^[A-Za-z]:\\/.test(r.loc||''); const pgs=r.program?allPrograms().filter(x=>x.id===r.program):programsFor(r); const names=pgs.map(x=>'🖥 '+x.name).concat(ls.map(l=>l.name)); return {n:names.length, title: names.length?('클릭 = '+(r.program?'프로그램 화면':'실행')+': '+names.join(' · ')):(fs?'클릭 = 폴더 열기':'')}; }, onRun:(r,td)=>runMenu(r,td), onRow:(id,r)=>{ if(r&&r.open) r.open(); }, onEdit:(k,r,td)=>inlineEdit(k,r,td,()=>renderSheet(el, tabId, rowsFn, hint, extraBar)), onFilter:()=>{ $('.hint',el).textContent=`${host._rows.length} / ${all.length}행`; }});
  const nf=Object.keys(F.cols||{}).length; $('.hint',el).textContent = `${n} / ${all.length}행${nf?` · 열 필터 ${nf}개`:''} · ${hint||'열 제목 = 정렬 · ▾ = 열 필터 · 행 클릭 = 크게 · 더블클릭 = 편집'}`;
}
// 인라인 편집: 메모(프로젝트·사이트·계정), 상태(프로젝트), 상태(액션 = 완료 토글)
function inlineEdit(k, r, td, rerender){
  if(mode==='none'){ td.classList.add('flash'); setTimeout(()=>td.classList.remove('flash'),600); return; }
  if(r.action && k==='status'){ saveAction(r.action.id, !doneMap[r.action.id], {action:r.action.action,project:r.action.project,priority:r.action.priority,why:r.action.why||''}).then(()=>{ kpis(); drawTabs(); rerender(); }).catch(e=>alert('저장 실패: '+e.message)); return; }
  if(!r.p) return; const p=r.p;
  if(k==='note'){ const cur=(overrides[p.id]||{}).note||''; td.classList.add('editing'); td.innerHTML=`<input type="text" class="cellin" value="${esc(cur)}">`; const inp=td.querySelector('input'); inp.focus(); inp.select();
    const done=async(save)=>{ if(!td.classList.contains('editing')) return; td.classList.remove('editing'); if(save){ try{ await saveStatus(p, (overrides[p.id]||{}).status||null, inp.value); }catch(e){ alert('저장 실패: '+e.message); } } rerender(); };
    inp.addEventListener('keydown', e=>{ if(e.key==='Enter') done(true); if(e.key==='Escape') done(false); }); inp.addEventListener('blur', ()=>done(true)); }
  else if(k==='status'){ const cur=(overrides[p.id]||{}).status||''; td.classList.add('editing'); td.innerHTML=`<select class="cellin">${['',...STATUS_ORDER].map(s=>`<option value="${s}" ${cur===s?'selected':''}>${s?STATUS_KO[s]:'조사 결과대로'}</option>`).join('')}</select>`; const sel=td.querySelector('select'); sel.focus();
    const done=async(save)=>{ if(!td.classList.contains('editing')) return; td.classList.remove('editing'); if(save){ try{ await saveStatus(p, sel.value||null, (overrides[p.id]||{}).note||''); }catch(e){ alert('저장 실패: '+e.message); } } kpis(); drawTabs(); rerender(); };
    sel.addEventListener('change', ()=>done(true)); sel.addEventListener('keydown', e=>{ if(e.key==='Escape') done(false); }); sel.addEventListener('blur', ()=>done(false)); }
}

// ---------- 탭 정의 ----------
const TABS = [
  {id:'overview', label:'개요', n:()=>rowsOverview().length},
  {id:'resume', label:'작업 재개'},
  {id:'business-sites', label:'사업 홈페이지', n:()=>BUSINESS_SITES.length},
  {id:'categories', label:'카테고리', n:()=>allPrograms().length},
  {id:'all', label:'전체 시트', n:()=>rowsAll().length},
  {id:'programs', label:'프로그램', n:()=>rowsPrograms().length},
  {id:'projects', label:'프로젝트', n:()=>rowsProjects().length},
  {id:'sites', label:'사이트·배포', n:()=>siteRows().length},
  {id:'auto', label:'자동화', n:()=>rowsAuto().length},
  {id:'queue', label:'액션 큐', n:()=>(S.user_action_queue||[]).filter(a=>!doneMap[a.id]).length},
  {id:'accounts', label:'계정·프로필', n:()=>rowsAccounts().length},
  {id:'live', label:'라이브', n:()=>rowsLive().length},
  {id:'cleanup', label:'정리·리스크', n:()=>rowsCleanup().length},
  {id:'meta', label:'조사 기록', n:()=>rowsMeta().length},
];
let cur = TABS.some(t=>t.id===prefs.tab)?prefs.tab:'overview';
function drawTabs(){ $('#tabs').innerHTML = TABS.map(t=>{ const n=t.n?t.n():null; return `<button class="tab ${cur===t.id?'on':''}" data-tab="${t.id}">${t.label}${n!=null?`<span class="n">${n}</span>`:''}</button>`; }).join(''); }
$('#tabs').addEventListener('click', e=>{ const b=e.target.closest('.tab'); if(!b) return; cur=b.getAttribute('data-tab'); prefs.tab=cur; savePrefs(); drawTabs(); showPanel(); });

const panels = {};
function panel(id){ if(!panels[id]){ const el=document.createElement('section'); el.className='panel'; el.id='panel-'+id; $('#panels').appendChild(el); panels[id]=el; } return panels[id]; }
function showPanel(){ Object.values(panels).forEach(p=>p.classList.remove('on')); const el=panel(cur); el.classList.add('on'); RENDER[cur] && RENDER[cur](el); }

// ---------- 상단 보기 컨트롤 ----------
function drawViewControls(){
  const v=$('#view'); v.innerHTML=`<label title="행 높이">행 <input type="range" id="rowh" min="20" max="56" step="2" value="${prefs.rowH}"></label><label title="글자 크기">가 <input type="range" id="fs" min="10" max="16" step="0.5" value="${prefs.fontPx}"></label><button class="chip" id="cols">열 선택</button><button class="chip" id="vreset" title="행 높이·글자·열 너비·숨김을 기본값으로">보기 초기화</button>`;
  $('#rowh').addEventListener('input', e=>{ prefs.rowH=+e.target.value; applyPrefsCss(); savePrefs(); });
  $('#fs').addEventListener('input', e=>{ prefs.fontPx=+e.target.value; applyPrefsCss(); savePrefs(); });
  $('#vreset').addEventListener('click', ()=>{ prefs.rowH=30; prefs.fontPx=12.5; prefs.colW={}; prefs.hidden={}; applyPrefsCss(); savePrefs(); drawViewControls(); showPanel(); });
  $('#cols').addEventListener('click', e=>{ e.stopPropagation(); openPops(); const pop=el(`<div class="pop"><div class="pt">보이는 열</div><div class="pl">${sheetColumns(cur).map(c=>`<label><input type="checkbox" data-col="${c.k}" ${prefs.hidden[c.k]?'':'checked'}> <span>${esc(c.h)}</span></label>`).join('')}</div></div>`); document.body.appendChild(pop); const r=e.target.getBoundingClientRect(); pop.style.left=Math.min(r.left, innerWidth-260)+'px'; pop.style.top=(r.bottom+4)+'px'; pop.addEventListener('change', ev=>{ const k=ev.target.getAttribute('data-col'); if(!k) return; prefs.hidden[k]=!ev.target.checked; savePrefs(); showPanel(); }); });
}

// ---------- KPI ----------
function kpis(){
  const cnt={}; STATUS_ORDER.forEach(s=>cnt[s]=0); P.forEach(p=>cnt[effStatus(p)]++);
  const seen=new Set(); let live=0, dead=0; P.forEach(p=>(p.url_checks||[]).forEach(u=>{const k=u.url.toLowerCase().replace(/\/$/,''); if(seen.has(k))return; seen.add(k); u.alive?live++:dead++;}));
  const dirty=P.filter(p=>p.git_uncommitted>0).length;
  const open=(S.user_action_queue||[]).filter(a=>!doneMap[a.id]); const p0=open.filter(a=>a.priority==='P0').length;
  const hb=(ST.heartbeats||[]); const hbDead=hb.filter(h=>h.ok===false||fresh(h.ts,...(DAILY_HB.has(h.id)?[1500,3000]:[60,720]))==='dead').length; const pgBroken=allPrograms().reduce((n,p)=>n+((p.verify&&p.verify.broken)||0),0);
  const items=[['프로젝트',P.length,''],['활성',cnt.active,'good'],['휴면·정체',cnt.dormant+cnt.stale,''],['살아있는 URL',live,'good'],['죽은 URL',dead,dead?'crit':''],['미커밋',dirty,dirty?'warn':''],['액션',open.length,p0?'crit':(open.length?'warn':'')],['P0',p0,p0?'crit':''],['하트비트 이상',hbDead,hbDead?'warn':'good'],['연결 끊김',pgBroken,pgBroken?'crit':'good']];
  $('#kpis').innerHTML = items.map(([l,v,c])=>`<div class="kpi ${c}"><span class="v">${v}</span><span class="l">${l}</span></div>`).join('');
  $('#gen').textContent = D.generated + (ST.generated_state_at?' · 상태 '+ago(ST.generated_state_at):'');
}

// ---------- 행 데이터 (원천) ----------
function siteRows(){ const rows=[], seen=new Set(); P.forEach(p=>(p.url_checks||[]).forEach(u=>{const k=u.url.toLowerCase().replace(/\/$/,''); if(seen.has(k))return; seen.add(k); rows.push({u,p});})); return rows; }
const AUTO_RE = /크론|cron|스케줄|schtasks|워치독|watchdog|자동\s?실행|자동\s?발행|예약\s?발행|일일 파이프라인|daily pipeline|startup|시작프로그램|heartbeat|상주/i;
function autoRows(){ return P.filter(p => /자동실행|상주/.test(p.area||'') || AUTO_RE.test((p.name||'')+' '+(p.purpose||''))); }
function accountRows(){ return P.filter(p => /계정|프로필/.test(p.area||'') || /^\[계정\]/.test(p.name||'') || (p.path||'').startsWith('account:')); }
function hbFor(p){ const hb=ST.heartbeats||[]; const n=(p.name||'').toLowerCase(); const path=(p.path||'').toLowerCase(); return hb.find(h=>{ const id=(h.id||'').toLowerCase(); return (id==='ops-center-server'&&path.includes('operations-center')) || (id==='photo-review-server'&&path.includes('photo_review')) || (id==='tower-collector'&&path.includes('tower.py')) || (id.startsWith('site:')&&n.includes(id.slice(5).toLowerCase())); }); }

// ---------- 렌더러 (전부 시트) ----------

// ---------- 카테고리별 대시보드 (10대 표준 분야 · build-dashboard + IA) ----------
const CAT_STATE = {q:'', group:'', status:'', mcpOnly:false, view:'cards', showBoard:true};
function getGroups(){
  const base=(D.groups && D.groups.length)?D.groups.slice():[];
  const known=new Set(base.map(g=>g.id));
  const extras=[...new Set(allPrograms().map(p=>p.group).filter(g=>g && !known.has(g)))].sort();
  extras.forEach(id=>base.push({id, icon:'🆕', short:id.slice(0,10), hint:'자동 생성 신규 카테고리', dynamic:true}));
  return base;
}
function matchProgramQuery(pg, toks){
  if(!toks.length) return true;
  const hay=[pg.id, pg.name, pg.group, pg.cat, pg.area, pg.mcp, ...(pg.tags||[]), pg.desc, pg.project].filter(Boolean).join(' ').toLowerCase();
  return toks.every(t=>hay.includes(t));
}
function renderCategories(el){
  if(!el._catBuilt){
    el.innerHTML=`<div class="bar">
      <input type="search" id="cat-q" placeholder="검색 (이름 · ID · 분야 · 태그 · MCP · 경로)" value="${esc(CAT_STATE.q)}">
      <span class="chips" id="cat-chips"></span>
      <span class="sp"></span>
      <button class="chip" id="cat-board-toggle" title="상단 10대 분야 차트/카드 접기·펼치기">분포 차트</button>
      <button class="chip" id="cat-view-toggle" title="카드 보기 ↔ 엑셀 표 보기 전환">표 보기</button>
      <button class="chip" id="cat-reset">필터 초기화</button>
      <span class="hint" id="cat-hint"></span>
    </div>
    <div class="catwrap" id="cat-wrap"></div>`;
    el._catBuilt=true;
    $('#cat-q',el).addEventListener('input', e=>{ CAT_STATE.q=e.target.value; renderCategories(el); });
    $('#cat-board-toggle',el).addEventListener('click', ()=>{ CAT_STATE.showBoard=!CAT_STATE.showBoard; renderCategories(el); });
    $('#cat-view-toggle',el).addEventListener('click', ()=>{ CAT_STATE.view=CAT_STATE.view==='cards'?'table':'cards'; renderCategories(el); });
    $('#cat-reset',el).addEventListener('click', ()=>{ CAT_STATE.q=''; CAT_STATE.group=''; CAT_STATE.status=''; CAT_STATE.mcpOnly=false; $('#cat-q',el).value=''; renderCategories(el); });
    $('#cat-chips',el).addEventListener('click', e=>{
      const c=e.target.closest('[data-cf]'); if(!c) return;
      const v=c.getAttribute('data-cf');
      if(v==='mcp'){ CAT_STATE.mcpOnly=!CAT_STATE.mcpOnly; }
      else if(v==='all'){ CAT_STATE.status=''; CAT_STATE.mcpOnly=false; }
      else { CAT_STATE.status=(CAT_STATE.status===v?'':v); }
      renderCategories(el);
    });
    $('#cat-wrap',el).addEventListener('click', e=>{
      const act=e.target.closest('[data-cat-kpi]');
      if(act){
        const k=act.getAttribute('data-cat-kpi');
        if(k==='all'){ CAT_STATE.status=''; CAT_STATE.mcpOnly=false; CAT_STATE.group=''; }
        else if(k==='mcp'){ CAT_STATE.mcpOnly=!CAT_STATE.mcpOnly; }
        else { CAT_STATE.status=(CAT_STATE.status===k?'':k); }
        renderCategories(el); return;
      }
      const gbtn=e.target.closest('[data-cat-group]');
      if(gbtn){
        const g=gbtn.getAttribute('data-cat-group');
        CAT_STATE.group=(CAT_STATE.group===g?'':g);
        renderCategories(el); return;
      }
      const mcpb=e.target.closest('[data-cat-mcp]');
      if(mcpb){
        e.stopPropagation();
        const m=mcpb.getAttribute('data-cat-mcp');
        CAT_STATE.q=m; $('#cat-q',el).value=m;
        renderCategories(el); return;
      }
      if(e.target.closest('a,button,[data-run]')) return;
      const card=e.target.closest('[data-pg-open]');
      if(card){ openProgram(card.getAttribute('data-pg-open')); }
    });
  }

  const progs=allPrograms();
  const groups=getGroups();
  const toks=(CAT_STATE.q||'').trim().toLowerCase().split(/\s+/).filter(Boolean);

  // 전체 기준 집계 (KPI · 10대 분야 카드)
  const totalAll=progs.length;
  let actAll=0, wrnAll=0, arcAll=0, mcpAll=0;
  const gStats={};
  groups.forEach(g=>gStats[g.id]={total:0, active:0, warn:0, archived:0, mcp:0});
  progs.forEach(pg=>{
    const st=pgCatalogStatus(pg);
    if(st==='active') actAll++; else if(st==='warn') wrnAll++; else arcAll++;
    if(pg.mcp) mcpAll++;
    const g=pg.group||pg.cat||'Experiments & Archive';
    if(!gStats[g]) gStats[g]={total:0, active:0, warn:0, archived:0, mcp:0};
    gStats[g].total++; gStats[g][st]=(gStats[g][st]||0)+1;
    if(pg.mcp) gStats[g].mcp++;
  });

  // 현재 필터 적용
  const filtered=progs.filter(pg=>{
    const st=pgCatalogStatus(pg);
    if(CAT_STATE.group && (pg.group||pg.cat||'Experiments & Archive')!==CAT_STATE.group) return false;
    if(CAT_STATE.status && st!==CAT_STATE.status) return false;
    if(CAT_STATE.mcpOnly && !pg.mcp) return false;
    if(!matchProgramQuery(pg, toks)) return false;
    return true;
  });

  // 상단 칩 & 버튼 갱신
  $('#cat-chips',el).innerHTML=[
    `<span class="chip ${!CAT_STATE.status&&!CAT_STATE.mcpOnly?'on':''}" data-cf="all">전체 <span class="n">${totalAll}</span></span>`,
    `<span class="chip ${CAT_STATE.status==='active'?'on':''}" data-cf="active">정상 활성 <span class="n">${actAll}</span></span>`,
    `<span class="chip ${CAT_STATE.mcpOnly?'on':''}" data-cf="mcp">MCP 연동 <span class="n">${mcpAll}</span></span>`,
    wrnAll?`<span class="chip ${CAT_STATE.status==='warn'?'on':''}" data-cf="warn">점검 필요 <span class="n">${wrnAll}</span></span>`:'',
    arcAll?`<span class="chip ${CAT_STATE.status==='archived'?'on':''}" data-cf="archived">보관/이동 <span class="n">${arcAll}</span></span>`:'',
  ].join('');
  $('#cat-board-toggle',el).className='chip '+(CAT_STATE.showBoard?'on':'');
  $('#cat-view-toggle',el).textContent=CAT_STATE.view==='cards'?'엑셀 표 보기':'카드 보기';
  $('#cat-hint',el).textContent=`${filtered.length} / ${totalAll}개 프로그램${CAT_STATE.group?' · 분야: '+CAT_STATE.group:''}`;

  const maxGrp=Math.max(1, ...groups.map(g=>(gStats[g.id]||{}).total||0));

  // KPI 행
  const kpiHtml=`<div class="cat-kpis">
    <div class="ckpi ${!CAT_STATE.status&&!CAT_STATE.mcpOnly&&!CAT_STATE.group?'on':''}" data-cat-kpi="all">
      <div class="cl"><span>전체 등록 프로그램</span><span>${groups.length}개 분야</span></div>
      <div class="cv">${totalAll}</div>
      <div class="cs">programs/*.json 정본 · 클릭=전체 보기</div>
    </div>
    <div class="ckpi good ${CAT_STATE.status==='active'?'on':''}" data-cat-kpi="active">
      <div class="cl"><span>정상 활성</span><span>${totalAll?Math.round(actAll/totalAll*100):0}%</span></div>
      <div class="cv">${actAll}</div>
      <div class="cs">경로 존재 · 연결 정상</div>
    </div>
    <div class="ckpi accent ${CAT_STATE.mcpOnly?'on':''}" data-cat-kpi="mcp">
      <div class="cl"><span>MCP 서버 연동</span><span>에이전트 직결</span></div>
      <div class="cv">${mcpAll}</div>
      <div class="cs">클릭 = MCP 보유 프로그램만 필터</div>
    </div>
    <div class="ckpi warn ${CAT_STATE.status==='warn'?'on':''}" data-cat-kpi="warn">
      <div class="cl"><span>점검 필요 · 보관</span><span>${arcAll}개 보관</span></div>
      <div class="cv">${wrnAll}</div>
      <div class="cs">일부 링크/런처 점검 필요 (클릭)</div>
    </div>
  </div>`;

  // 10대 분야 카드 + 가로 분포 막대 차트
  const boardHtml=!CAT_STATE.showBoard?'':`<div class="cat-board">
    <div class="cat-panel">
      <div class="cat-panel-h"><b>전체 카테고리 ${groups.length}개 (클릭하여 즉시 필터)</b><span>${CAT_STATE.group?'선택됨: '+esc(CAT_STATE.group)+' (다시 클릭=해제)':'전체 표시 중'}</span></div>
      <div class="cat-grid">${groups.map(g=>{
        const s=gStats[g.id]||{total:0,active:0,warn:0,archived:0,mcp:0};
        const t=Math.max(1,s.total);
        return `<div class="gcard ${CAT_STATE.group===g.id?'on':''}" data-cat-group="${esc(g.id)}" title="${esc(g.hint||g.id)}">
          <div class="gcard-top"><span class="gcard-name">${esc(g.icon||'📦')} ${esc(g.id)}</span><span class="gcard-cnt">${s.total}</span></div>
          <div class="gcard-bar"><i class="b-act" style="width:${(s.active/t*100).toFixed(1)}%"></i><i class="b-wrn" style="width:${(s.warn/t*100).toFixed(1)}%"></i><i class="b-arc" style="width:${(s.archived/t*100).toFixed(1)}%"></i></div>
          <div class="gcard-meta"><span>활성 ${s.active}</span>${s.mcp?`<span class="m-mcp">MCP ${s.mcp}</span>`:''}${s.warn?`<span class="m-wrn">점검 ${s.warn}</span>`:''}${s.archived?`<span>보관 ${s.archived}</span>`:''}</div>
        </div>`;
      }).join('')}</div>
    </div>
    <div class="cat-panel">
      <div class="cat-panel-h"><b>분야별 분포 (활성 · 점검 · 보관)</b><span>비율 기준</span></div>
      <div class="cat-chart">${groups.map(g=>{
        const s=gStats[g.id]||{total:0,active:0,warn:0,archived:0,mcp:0};
        const pct=totalAll?Math.round(s.total/totalAll*100):0;
        const wAct=(s.active/maxGrp*100).toFixed(1);
        const wWrn=(s.warn/maxGrp*100).toFixed(1);
        const wArc=(s.archived/maxGrp*100).toFixed(1);
        return `<div class="cbar-row ${CAT_STATE.group===g.id?'on':''}" data-cat-group="${esc(g.id)}" title="${esc(g.id)}: 전체 ${s.total} (활성 ${s.active}, 점검 ${s.warn}, 보관 ${s.archived})">
          <span class="cbar-lbl">${esc(g.icon||'')} ${esc(g.short||g.id)}</span>
          <div class="cbar-track"><i class="b-act" style="width:${wAct}%"></i><i class="b-wrn" style="width:${wWrn}%"></i><i class="b-arc" style="width:${wArc}%"></i></div>
          <span class="cbar-num">${s.total} (${pct}%)</span>
        </div>`;
      }).join('')}</div>
    </div>
  </div>`;

  // 본문: 카드 보기 vs 표 보기
  let bodyHtml='';
  if(CAT_STATE.view==='table'){
    bodyHtml=`<div class="cat-table-host" id="cat-table-host"></div>`;
  } else if(!filtered.length){
    bodyHtml=`<div class="empty">조건에 맞는 프로그램이 없습니다. 검색어나 카테고리 필터를 초기화해 보세요.</div>`;
  } else {
    const byG=new Map();
    groups.forEach(g=>byG.set(g.id, []));
    filtered.forEach(pg=>{
      const g=pg.group||pg.cat||'Experiments & Archive';
      if(!byG.has(g)) byG.set(g, []);
      byG.get(g).push(pg);
    });
    const secs=[];
    byG.forEach((items, gid)=>{
      if(!items.length) return;
      const gm=groups.find(x=>x.id===gid)||{icon:'📦', hint:''};
      const cards=items.map(pg=>{
        const st=pgCatalogStatus(pg);
        const stTxt=st==='active'?'정상':st==='warn'?'점검':'보관';
        const stCls=st==='active'?'active':st==='warn'?'dormant':'stale';
        const tags=(pg.tags||[]).slice(0,4).map(t=>`<span class="tag">#${esc(t)}</span>`).join('');
        const isFs=/^[A-Za-z]:\\/.test(pg.project||'');
        const url0=(pg.urls||[])[0]||'';
        return `<article class="pgcard ${st}" data-pg-open="${esc(pg.id)}" title="클릭 = 프로그램 전용 화면 열기">
          <div class="pgcard-h">
            <div><div class="pgcard-title">${esc(pg.name)}</div><div class="pgcard-id">${esc(pg.id)}${pg.cat&&pg.cat!==gid?' · '+esc(pg.cat):''}</div></div>
            <div class="pgcard-badges">${pg.mcp?`<span class="mcp-badge" data-cat-mcp="${esc(pg.mcp)}" title="클릭 = 이 MCP 검색">MCP: ${esc(pg.mcp)}</span>`:''}<span class="pill ${stCls}">${stTxt}</span></div>
          </div>
          <div class="pgcard-desc">${esc(pg.desc||'설명 없음')}</div>
          ${tags?`<div class="pgcard-tags">${tags}</div>`:''}
          <div class="pgcard-foot">
            <span class="pgcard-path" title="${esc(pg.project||'')}">${esc(pg.project||'경로 없음')}</span>
            <span>${pg.steps||0}단계</span>
            ${(pg.handoff_path||(pg.handoff_count>0))?`<button class="rb" data-handoff="${esc(pg.id)}" title="지난 작업·앞으로 할 일 인계 보기">📝 인계${pg.handoff_count?' '+pg.handoff_count:''}</button>`:''}
            ${url0?`<a class="rb" href="${esc(url0)}" target="_blank" rel="noopener" title="웹 링크 열기">🔗</a>`:''}
            ${isFs?`<button class="rb folder" data-run="folder" data-path="${esc(pg.project)}" title="PC 탐색기로 열기">📁</button>`:''}
          </div>
        </article>`;
      }).join('');
      secs.push(`<section class="cat-sec">
        <div class="cat-sec-h">
          <h3>${esc(gm.icon||'📦')} ${esc(gid)} <span class="cnt">${items.length}</span></h3>
          <span class="hint">${esc(gm.hint||'')}</span>
          <button class="chip ${CAT_STATE.group===gid?'on':''}" data-cat-group="${esc(gid)}">${CAT_STATE.group===gid?'전체 분야 보기':'이 분야만 보기'}</button>
        </div>
        <div class="cat-cards">${cards}</div>
      </section>`);
    });
    bodyHtml=secs.join('');
  }

  const wrap=$('#cat-wrap',el);
  wrap.innerHTML=kpiHtml+boardHtml+bodyHtml;

  if(CAT_STATE.view==='table'){
    const host=$('#cat-table-host',wrap);
    renderGrid(host, COMMON_COLS, filtered.map(rowFromProgram), {
      tabId:'categories', sortK:'cat', dir:1, rowId:r=>r.id||'',
      runnable:r=>({n:1, title:'클릭 = 프로그램 전용 화면 열기'}),
      onRun:r=>r&&r.open&&r.open(),
      onRow:(id,r)=>r&&r.open&&r.open()
    });
  }
}

const RENDER = {};
function renderResume(panel){
  if(panel.dataset.ready) return;
  panel.dataset.ready='1';
  const index=D.resume||{};
  const seen=new Set();
  const normalize=text=>String(text||'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,'');
  const items=[];
  for(const group of ['projects','legacy']){
    for(const entry of index[group]||[]){
      const id=entry.path+'\n'+entry.title;
      if(seen.has(id)) continue;
      seen.add(id);
      items.push({entry, group, fields:[entry.title,...(entry.aliases||[])].map(normalize)});
    }
  }
  function openDocument(path,label){
    if(!path) return '';
    if(location.protocol==='file:'){
      const url='file:///'+path.replace(/\\/g,'/').split('/').map((p,i)=>i===0?p:encodeURIComponent(p)).join('/');
      return `<a class="rb" href="${esc(url)}" target="_blank" rel="noopener">${esc(label)}</a>`;
    }
    return `<button class="rb" data-run="folder" data-path="${esc(path)}">${esc(label)}</button>`;
  }
  panel.innerHTML=`<div class="bar"><input type="search" aria-label="작업명 또는 별칭" placeholder="작업명 또는 별칭">${openDocument(index.index_path,'작업별 재개 목록')}${openDocument(index.hold_path,'원본 채팅 보존 대상')}<span class="hint" aria-live="polite"></span></div><div class="resume-list"></div><button type="button" class="chip" data-more>더 보기</button>`;
  const input=$('input',panel),list=$('.resume-list',panel),more=$('[data-more]',panel);
  let limit=30;
  function draw(){
    const query=input.value.trim(),key=normalize(query),words=query.split(/\s+/).map(normalize).filter(Boolean);
    const hits=[];
    for(const item of items){
      const f=item.fields;
      let score=0;
      if(key){
        if(f.includes(key)) score=3;
        else if(f.some(v=>v.includes(key))) score=2;
        else if(words.every(w=>f.some(v=>v.includes(w)))) score=1;
        else continue;
      }else if(item.group==='legacy') continue;
      hits.push({item,score});
    }
    hits.sort((a,b)=>b.score-a.score || Number(b.item.group==='projects')-Number(a.item.group==='projects'));
    $('.hint',panel).textContent=hits.length+'건';
    list.innerHTML=hits.slice(0,limit).map(({item})=>{
      const r=item.entry;
      return `<div class="bar"><strong>${esc(r.title)}</strong>${openDocument(r.path,'인계 MD 열기')}<span class="path">${esc(r.path)}</span><button class="copy" data-copy="${esc(r.path)}">경로 복사</button></div>`;
    }).join('')||'<p class="note">일치하는 작업이 없습니다.</p>';
    more.hidden=hits.length<=limit;
  }
  input.addEventListener('input',()=>{limit=30;draw();});
  more.addEventListener('click',()=>{limit+=50;draw();});
  draw();
}
RENDER.resume=renderResume;
RENDER.overview = el=>renderSheet(el,'overview',rowsOverview,'사업 라인 → 지금 상태 → P0 액션 → 최근 이벤트. 종류 칩으로 좁히기');
RENDER['business-sites'] = el=>renderSheet(el,'business-sites',rowsWebsiteBusinesses,'지정한 표시 하나 이상 일치하면 우리 사업 · 행 클릭으로 근거 보기');
RENDER.categories = el=>renderCategories(el);
RENDER.all = el=>renderSheet(el,'all',rowsAll,'모든 항목이 같은 열 규격으로 한 시트에 — 종류 칩으로 좁히기');
RENDER.projects = el=>renderSheet(el,'projects',rowsProjects);
RENDER.programs = el=>renderSheet(el,'programs',rowsPrograms,'행 번호(또는 행) 클릭 = 프로그램 전용 화면: 단계 버튼 · 대기열 · 스크립트 · 로그. 정의 파일 programs/<id>.json');
RENDER.sites = el=>renderSheet(el,'sites',rowsSites,`${esc(D.generated)} 실측 · 주요 사이트는 라이브 탭에서 매일 04:00 재확인`);
RENDER.auto = el=>renderSheet(el,'auto',rowsAuto,'조사 항목 + 라이브 수집(예약작업·프로세스·Codex·하트비트)');
RENDER.queue = el=>renderSheet(el,'queue',rowsActions,'상태 셀 더블클릭 = 완료/미완 토글', ()=>`<button class="chip" id="qadd">+ 액션 추가</button>`);
RENDER.accounts = el=>renderSheet(el,'accounts',rowsAccounts,'플랫폼 계정 · 크롬 프로필 · 네이버 계정 (값·비밀번호 없음)');
RENDER.live = el=>renderSheet(el,'live',rowsLive, (ST.collected||{}).ts?`마지막 수집 ${ago(ST.collected.ts)} (${ST.collected.took_s}s) · Tower-Collect 매일 04:00`:'아직 수집 전 — python tower.py collect', ()=>mode==='local'?`<button class="chip" id="lcollect">지금 수집</button>`:'');
RENDER.cleanup = el=>renderSheet(el,'cleanup',rowsCleanup,'"안전"은 실측 대조에서 완전 중복으로 확인된 것만. 삭제는 항상 사용자 판단');
RENDER.meta = el=>renderSheet(el,'meta',rowsMeta,'15개 영역의 확신도·노트, 비평가(클로드+코덱스) 지적');
document.addEventListener('click', async e=>{ if(e.target.id==='qadd') addActionDialog(); if(e.target.id==='lcollect'){ const b=e.target; b.textContent='수집 중…'; try{ await fetch('/api/collect'); }catch(_){} setTimeout(()=>refreshState(true), 25000); } });

// ---------- 텍스트/액션 크게 보기 ----------
function openText(title, sub, body){ openModal(title, esc(sub||''), `<div class="f"><div class="ev">${esc(body||'')}</div></div>`, sub?`<div class="f"><div class="eyebrow">위치</div><p class="mono" style="font-size:11.5px;word-break:break-all">${esc(sub)} <button class="copy" data-copy="${esc(sub)}">복사</button></p></div>`:''); }
function openAction(a){
  const d=!!doneMap[a.id]; const canWrite=mode!=='none';
  openModal(a.action, esc(a.project||''), `<div class="f"><div class="eyebrow">우선순위</div><p><span class="pill ${esc(a.priority)}">${esc(a.priority)}</span> <span class="pill ${d?'done':'dormant'}">${d?'완료':'미완'}</span></p></div>${a.why?`<div class="f"><div class="eyebrow">왜</div><div class="ev">${esc(a.why)}</div></div>`:''}<div class="f"><div class="eyebrow">출처</div><p>${esc(a.source||'조사')}</p></div>`,
    `<div class="f"><div class="eyebrow">관리</div><div class="manage ${canWrite?'':'off'}"><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" class="cb" id="act-done" ${d?'checked':''} ${canWrite?'':'disabled'}> 완료로 표시</label>${canWrite?'':'<div class="note">저장소 없음(읽기 전용)</div>'}</div></div>`);
  if(canWrite) $('#act-done').addEventListener('change', async e=>{ try{ await saveAction(a.id, e.target.checked, {action:a.action,project:a.project,priority:a.priority,why:a.why||''}); kpis(); drawTabs(); RENDER[cur]&&RENDER[cur](panel(cur)); }catch(err){ e.target.checked=!e.target.checked; alert('저장 실패: '+err.message); } });
}

// ---------- 크게 보기 (모달) ----------
function openModal(title, path, leftHtml, rightHtml){ $('#m-title').textContent=title; $('#m-path').innerHTML=path; $('#m-left').innerHTML=leftHtml; $('#m-right').innerHTML=rightHtml; $('#scrim').classList.add('on'); }
function closeModal(){ $('#scrim').classList.remove('on'); $('.modal').classList.remove('prog'); if(pgTimer){ clearInterval(pgTimer); pgTimer=null; } if(pgSnapTimer){ clearInterval(pgSnapTimer); pgSnapTimer=null; } PG=null; }
$('#m-close').addEventListener('click', closeModal); $('#scrim').addEventListener('click', e=>{ if(e.target.id==='scrim') closeModal(); }); document.addEventListener('keydown', e=>{ if(e.key==='Escape') closeModal(); });
document.addEventListener('click', e=>{ const cp=e.target.closest('[data-copy]'); if(cp){ navigator.clipboard && navigator.clipboard.writeText(cp.getAttribute('data-copy')).then(()=>{cp.textContent='복사됨'; setTimeout(()=>cp.textContent='복사',1200);}); } const op=e.target.closest('[data-open]'); if(op){ openProject(op.getAttribute('data-open')); } });

function openProject(id){
  const p=byId[id]; if(!p) return; const o=overrides[id]||{}; const uc=p.url_checks||[]; const hb=hbFor(p);
  const evs=(ST.events||[]).filter(e=>e.project && (e.project===p.path || p.path.toLowerCase().startsWith(e.project.toLowerCase()) || e.project.toLowerCase().startsWith(p.path.toLowerCase()))).slice(0,12);
  const left=`
    <div class="f"><div class="eyebrow">상태 · 근거</div><p><span class="pill ${effStatus(p)}">${STATUS_KO[effStatus(p)]}</span> <span class="mono" style="color:var(--muted)">${esc(p.last_activity)} · ${esc(p.category)} · ${esc(p.area)}${hb?` · 하트비트 ${ago(hb.ts)} ${hb.ok?'정상':'실패'}`:''}</span></p><div class="ev" style="margin-top:8px">${esc(p.status_evidence)}</div></div>
    <div class="f"><div class="eyebrow">무엇인가</div><p>${esc(p.purpose)}</p>${p.tech_stack?`<p class="mono" style="color:var(--muted);margin-top:4px;font-size:11.5px">${esc(p.tech_stack)}</p>`:''}</div>
    ${p.next_actions.length?`<div class="f"><div class="eyebrow">다음 할 일</div><ul>${p.next_actions.map(a=>`<li>${esc(a)}</li>`).join('')}</ul></div>`:''}
    ${p.blockers.length?`<div class="f"><div class="eyebrow">막힌 것</div><ul>${p.blockers.map(a=>`<li>${esc(a)}</li>`).join('')}</ul></div>`:''}
    ${p.user_actions_needed.length?`<div class="f"><div class="eyebrow">사용자가 해야 할 것</div><ul>${p.user_actions_needed.map(a=>`<li>${esc(a)}</li>`).join('')}</ul></div>`:''}
    ${uc.length?`<div class="f"><div class="eyebrow">URL</div><div class="urls">${uc.map(u=>`<div><span class="dot ${u.alive?'live':'dead'}"></span><a href="${esc(u.url)}" target="_blank" rel="noopener">${esc(u.url)}</a> <span class="mono" style="color:var(--muted)">${u.http_status||''} ${esc(u.title||u.note||'')}</span></div>`).join('')}</div></div>`:''}
    <div class="f"><div class="eyebrow">저장소 · 배포 · 크기</div><p class="mono" style="font-size:12px">${p.git_uncommitted>=0?`git ${esc(p.git_remote||'(remote 없음)')} · 미커밋 ${p.git_uncommitted}`:'git 아님'}<br>배포: ${esc(p.deploy_target||'—')}${p.size_gb!=null?` · ${p.size_gb} GB`:''}</p></div>
    ${p.key_docs.length?`<div class="f"><div class="eyebrow">핵심 문서</div><ul class="mono" style="font-size:11.5px">${p.key_docs.map(a=>`<li>${esc(a)}</li>`).join('')}</ul></div>`:''}
    ${p.duplicates_of?`<div class="f"><div class="eyebrow">사본 관계</div><p class="mono" style="font-size:12px">이 폴더는 다음의 사본: ${esc(p.duplicates_of)}</p></div>`:''}
    ${p.risk_notes?`<div class="f"><div class="eyebrow">주의</div><p>${esc(p.risk_notes)}</p></div>`:''}
    ${evs.length?`<div class="f"><div class="eyebrow">이 프로젝트 이벤트</div><div class="evlist">${evs.map(e=>`<div class="${esc(e.level)}"><span class="t">${esc(e.ts).slice(5,16)} · ${esc(e.source)}</span> ${esc(e.message)}</div>`).join('')}</div></div>`:''}`;
  const canWrite = mode!=='none';
  const right=`
    <div class="f"><div class="eyebrow">관리 ${canWrite?`<span class="tag">${mode==='local'?'로컬 서버에 저장':'아티팩트 저장소에 저장'}</span>`:'<span class="tag">읽기 전용</span>'}</div>
    <div class="manage ${canWrite?'':'off'}">
      <div class="row2"><select id="ov-status" ${canWrite?'':'disabled'}>${['',...STATUS_ORDER].map(s=>`<option value="${s}" ${(o.status||'')===s?'selected':''}>${s?STATUS_KO[s]+(s===p.status?' (조사 결과)':''):'조사 결과대로 ('+STATUS_KO[p.status]+')'}</option>`).join('')}</select><span class="save" id="ov-save"></span></div>
      <textarea id="ov-note" placeholder="메모 — 다음 세션·에이전트가 읽습니다" ${canWrite?'':'disabled'}>${esc(o.note||'')}</textarea>
      <div class="eyebrow" style="margin-top:6px">이 프로젝트에 액션 추가</div>
      <input type="text" id="ov-act" placeholder="해야 할 일" ${canWrite?'':'disabled'}>
      <div class="row2"><select id="ov-pri" ${canWrite?'':'disabled'}><option>P1</option><option>P0</option><option>P2</option></select><button id="ov-addact" ${canWrite?'':'disabled'}>액션 큐에 넣기</button></div>
      ${canWrite?'':'<div class="note">로컬 서버(python tower.py serve)로 열거나 아티팩트에서 열면 저장할 수 있습니다.</div>'}
    </div></div>
    <div class="f"><div class="eyebrow">실행</div><div style="display:flex;flex-wrap:wrap;gap:4px">${programsFor({loc:p.path}).map(pg=>`<button class="rb prog" data-prog="${esc(pg.id)}">🖥 ${esc(pg.name)}</button>`).join('')}${runCell({loc:p.path})||'<span class="note">등록된 실행기 없음</span>'}</div>${(ST.runs||[]).filter(x=>x.project===p.path).slice(0,5).map(x=>`<div class="mono" style="font-size:11px;color:var(--muted);margin-top:4px">${esc(x.started).slice(5,16)} ${esc(x.name)} → ${esc(x.status)}${x.code!=null?' exit '+x.code:''}${x.log&&mode==='local'&&!isCloud?` <a href="/api/runs/log?rid=${x.run_id}" target="_blank">로그</a>`:''}</div>`).join('')}</div>
    <div class="f"><div class="eyebrow">경로</div><p class="mono" style="font-size:11.5px;word-break:break-all">${esc(p.path)} <button class="copy" data-copy="${esc(p.path)}">복사</button></p></div>
    ${o.updatedAt?`<div class="f"><div class="eyebrow">마지막 수정</div><p class="mono" style="font-size:11.5px">${esc(o.updatedAt)} · ${esc(o.by||'')}</p></div>`:''}`;
  openModal(p.name, `${esc(p.path)}`, left, right);
  if(canWrite){
    let timer=null; const save=async()=>{ $('#ov-save').textContent='저장 중…'; try{ await saveStatus(p, $('#ov-status').value||null, $('#ov-note').value||''); $('#ov-save').textContent='저장됨'; kpis(); drawTabs(); RENDER[cur]&&RENDER[cur](panel(cur)); }catch(e){ $('#ov-save').textContent='실패: '+e.message; } };
    $('#ov-status').addEventListener('change', save); $('#ov-note').addEventListener('input', ()=>{ clearTimeout(timer); timer=setTimeout(save, 800); });
    $('#ov-addact').addEventListener('click', async()=>{ const t=$('#ov-act').value.trim(); if(!t) return; try{ await addAction(t, p.path, $('#ov-pri').value, ''); $('#ov-act').value=''; $('#ov-save').textContent='액션 추가됨'; kpis(); drawTabs(); }catch(e){ alert('실패: '+e.message); } });
  }
}
function openLine(i){
  const b=(S.business_lines||[])[i]; if(!b) return;
  const norm=s=>(s||'').toLowerCase().replace(/\//g,'\\').replace(/\\+$/,'');
  const ps=(b.project_paths||[]).map(pp=>P.find(x=>norm(x.path)===norm(pp))).filter(Boolean);
  const left=`<div class="f"><div class="eyebrow">건강도</div><p><span class="pill ${esc(b.health)}">${HEALTH_KO[b.health]||esc(b.health)}</span></p><div class="ev" style="margin-top:8px">${esc(b.health_reason)}</div></div>
    <div class="f"><div class="eyebrow">설명</div><p>${esc(b.description)}</p></div>
    ${b.revenue_status?`<div class="f"><div class="eyebrow">매출</div><p>${esc(b.revenue_status)}</p></div>`:''}
    <div class="f"><div class="eyebrow">소속 프로젝트 — 클릭하면 크게</div><div class="gridwrap" id="linegrid" style="max-height:420px"></div></div>`;
  openModal(b.name, '사업 라인', left, `<div class="f"><div class="eyebrow">이 라인의 남은 액션</div>${(S.user_action_queue||[]).filter(a=>!doneMap[a.id]&&ps.some(p=>a.project&&(p.path.includes(a.project)||a.project.includes(p.name)))).map(a=>`<div style="padding:4px 0;border-bottom:1px solid var(--line2)"><span class="pill ${esc(a.priority)}">${esc(a.priority)}</span> ${esc(a.action)}</div>`).join('')||'<div class="note">매칭된 액션 없음 — 액션 큐 탭 참조</div>'}</div>`);
  renderGrid($('#linegrid'), [{k:'n',h:'프로젝트',val:p=>p.name,html:p=>`<b>${esc(p.name)}</b>`},{k:'s',h:'상태',val:p=>STATUS_ORDER.indexOf(effStatus(p)),html:p=>`<span class="pill ${effStatus(p)}">${STATUS_KO[effStatus(p)]}</span>`},{k:'l',h:'마지막',cls:'num',val:p=>p.last_activity,html:p=>rel(p.last_activity)},{k:'u',h:'URL',cls:'num',val:p=>p.live,html:p=>(p.url_checks||[]).length?`${p.live}/${p.live+p.dead}`:'—'},{k:'x',h:'다음 할 일',cls:'wrap',w:380,val:p=>(p.next_actions||[])[0]||''}], ps, {rowId:p=>p.id, onRow:id=>openProject(id)});
}
function addActionDialog(){
  const t=prompt('해야 할 일 (사람만 할 수 있는 것)'); if(!t) return; const pr=prompt('우선순위 P0/P1/P2','P1')||'P1'; const pj=prompt('프로젝트(경로 또는 이름)','')||'';
  addAction(t, pj, pr, '').then(()=>{ kpis(); drawTabs(); RENDER.queue(panel('queue')); }).catch(e=>alert('실패: '+e.message));
}

// ---------- 라이브 연결 ----------
async function refreshState(force){
  if(mode!=='local') return;
  try{ const r=await fetch('/api/state', {cache:'no-store'}); if(!r.ok) return; const s=await r.json(); ST=s; Object.assign(overrides, s.overrides||{}); Object.keys(doneMap).forEach(k=>delete doneMap[k]); Object.entries(s.actions||{}).forEach(([k,v])=>{ if(v.done) doneMap[k]=true; if(v.action && !(S.user_action_queue||[]).some(q=>q.id===k)) S.user_action_queue.push({id:k, action:v.action, project:v.project||'', priority:v.priority||'P1', why:v.why||'', source:'tower'}); }); kpis(); drawTabs(); if(force||['overview','categories','programs','live','auto','queue'].includes(cur)) RENDER[cur](panel(cur)); $('#livebadge').className='live on'; $('#livebadge span').textContent='로컬 라이브 · '+ago(s.generated_state_at); }catch(e){}
}
(async()=>{
  // 1) 로컬 서버?
  try{ const r=await fetch('/api/state', {cache:'no-store'}); if(r.ok){ mode='local'; ST=await r.json(); isCloud=!!ST.cloud; Object.assign(overrides, ST.overrides||{}); Object.entries(ST.actions||{}).forEach(([k,v])=>{ if(v.done) doneMap[k]=true; if(v.action && !(S.user_action_queue||[]).some(q=>q.id===k)) S.user_action_queue.push({id:k, action:v.action, project:v.project||'', priority:v.priority||'P1', why:v.why||'', source:'서버'}); }); mergePrefs(ST.prefs); drawViewControls(); $('#livebadge').className='live on'; $('#livebadge span').textContent=(isCloud?'클라우드 라이브 · ':'로컬 라이브 · ')+ago(ST.generated_state_at); const b=$('#btn-collect'); if(!isCloud){ b.hidden=false; b.addEventListener('click', async()=>{ b.textContent='수집 중…'; try{ await fetch('/api/collect'); }catch(e){} setTimeout(()=>{ refreshState(true); b.textContent='지금 수집'; }, 25000); }); } setInterval(()=>refreshState(false), 30000); kpis(); drawTabs(); showPanel(); return; } }catch(e){}
  // 2) 아티팩트 db?
  try{ if(window.claude && window.claude.use){ db = await window.claude.use('db'); } }catch(e){ db=null; }
  if(db){ mode='db'; $('#livebadge').className='live db'; $('#livebadge span').textContent='아티팩트 저장소 연결됨'; try{ const ps=await db.doc('ui/prefs').get(); if(ps.exists) mergePrefs((ps.data()||{}).prefs); }catch(_){}
    db.collection('overrides').onSnapshot(snap=>{ snap.docs.forEach(d=>{ if(d.exists) overrides[d.id]=d.data(); }); snap.docChanges().forEach(c=>{ if(c.type==='removed') delete overrides[c.doc.id]; }); kpis(); if(cur==='projects') RENDER.projects(panel('projects')); }, ()=>{});
    db.collection('actions').onSnapshot(snap=>{ snap.docs.forEach(d=>{ if(!d.exists) return; const v=d.data(); doneMap[d.id]=!!v.done; if(v.action && !(S.user_action_queue||[]).some(q=>q.id===d.id)) S.user_action_queue.push({id:d.id, action:v.action, project:v.project||'', priority:v.priority||'P1', why:v.why||'', source:'db'}); }); kpis(); drawTabs(); if(cur==='queue') RENDER.queue(panel('queue')); }, ()=>{});
    db.doc('live/state').onSnapshot(snap=>{ if(!snap.exists) return; const v=snap.data(); ST=Object.assign({}, ST, {collected:v.collected||ST.collected, heartbeats:v.heartbeats||ST.heartbeats, events:v.events||ST.events, generated_state_at:v.updatedAt||ST.generated_state_at}); kpis(); drawTabs(); if(['overview','live','auto'].includes(cur)) RENDER[cur](panel(cur)); }, ()=>{});
  } else { $('#livebadge').className='live'; $('#livebadge span').textContent='저장소 없음 (읽기 전용)'; }
  drawViewControls(); kpis(); drawTabs(); showPanel();
})();
})();
</script>
'''
page = page.replace('__DATA__', data_json).replace('__CATS__', json.dumps(CATEGORIES, ensure_ascii=False))
Path(args.out).write_text(page, encoding='utf-8')
print(f'wrote {args.out} ({len(page)//1024} KB, {len(projects)} projects, state={"yes" if state else "no"})')
