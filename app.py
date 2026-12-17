"""星笺 · 公众号转发工作流 | python app.py --help"""
import argparse, sys, json, traceback, os, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser(description="星笺 · 公众号转发工作流。无参数打开桌面窗口。")
    parser.add_argument('sources',nargs='*',help='文件路径或公共网页链接；多个输入分别成稿')
    parser.add_argument('--job',type=Path,help='UTF-8 JSON 任务文件')
    parser.add_argument('--out',type=Path,help='导出根目录，默认项目下 out')
    run=parser.add_mutually_exclusive_group()
    run.add_argument('--gui',action='store_true',help='弹窗后立即交还控制权，适合 agent')
    run.add_argument('--headless',action='store_true',help='批量导出并返回 JSON，不打开窗口')
    run.add_argument('--prepare',action='store_true',help='为 Agent 提取仅含标题与正文的导读任务')
    run.add_argument('--reply',help='向已确认的导读请求写回结果：--reply ID --text "..."')
    run.add_argument('--serve',action='store_true',help='前台运行，输出仅供本人使用的临时本机入口')
    run.add_argument('--check',action='store_true',help='只检查本机环境')
    parser.add_argument('--text',help='供 --reply 使用')
    parser.add_argument('--open-wechat',action='store_true',help='仅在 --headless 全部导出成功后打开公众号后台')
    parser.add_argument('--proxy-dns',action='store_true',help='虚拟 DNS 环境允许本机 HTTPS 代理（仅指定的域名，不继承登录）')
    parser.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
    run.add_argument('--watch-service',action='store_true',help='前台值守，关闭界面也继续巡检；Ctrl+C 停止')
    run.add_argument('--watch-due',action='store_true',help='只在保存的计划到期时检查一轮（供本机计划任务调用）')
    run.add_argument('--watch-run',action='store_true',help='现在按已保存的设置巡检一轮')
    run.add_argument('--watch-status',action='store_true',help='查看已存关键词、巡检状态和线索')
    run.add_argument('--watch-suggest',type=Path,help='将 UTF-8 JSON 字符串数组加入待审关键词，不直接启用')
    run.add_argument('--watch-search-task',action='store_true',help='输出本地 Agent 搜索任务文本；不搜索、不外发')
    run.add_argument('--watch-add-results',type=Path,help='导入 Agent 回传的公开线索 JSON，应用当前排序、发布时间和篇数设置')
    parser.add_argument('--watch-agent',choices=('generic','workbuddy','codex','antigravity','deepseek'),default='generic',help='搜索提示词中的目标 Agent')
    parser.add_argument('--watch-handoff',choices=('instant','local-daily','cloud-daily'),default='instant',help='WorkBuddy 提示词用途：立即、定时本地或定时云端')
    args=parser.parse_args()
    if sys.stdout:sys.stdout.reconfigure(encoding='utf-8')
    if sys.stderr:sys.stderr.reconfigure(encoding='utf-8')
    from starletter import server,workflow,style,intro,network
    network.PROXY_DEFAULT=args.proxy_dns
    if args.watch_service or args.watch_due or args.watch_run or args.watch_status or args.watch_suggest or args.watch_search_task or args.watch_add_results:
        from starletter import watch
        e=watch.Engine()
        if args.watch_service:
            from threading import Event
            print('星笺正在值守；请保留此窗口。已开启定时的监测才会运行。按 Ctrl+C 停止。',flush=True)
            stopping=Event()
            try:e.serve(stopping)
            except KeyboardInterrupt:stopping.set()
            return 0
        if args.watch_suggest:
            if args.watch_suggest.stat().st_size>17_000:raise ValueError('关键词建议文件太大。')
            result=e.suggest(json.loads(args.watch_suggest.read_text('utf-8-sig')),'Agent 建议')
            print(json.dumps({'version':watch.VERSION,'suggestions':result['suggestions']},ensure_ascii=False));return 0
        if args.watch_search_task:
            print(e.handoff(agent=args.watch_agent,mode=args.watch_handoff));return 0
        if args.watch_add_results:
            if args.watch_add_results.stat().st_size>400000:raise ValueError('线索 JSON 请控制在 400 KB 内。')
            print(json.dumps(e.add_search_results(args.watch_add_results.read_text('utf-8-sig')),ensure_ascii=False));return 0
        if args.watch_due:
            result=e.tick()
            print(json.dumps(result if result is not None else {'ran':False,'reason':'未到期、未启用或正在检查'},ensure_ascii=False));return 0
        if args.watch_run:
            print(json.dumps(e.execute(e.claim(True)),ensure_ascii=False));return 0
        print(json.dumps(e.snapshot(),ensure_ascii=False));return 0
    if args.check:
        import pymupdf,docx,bs4,PIL,olefile
        print(json.dumps({'ok':True,'version':server.watch.VERSION,'jobSchema':1,'python':sys.version.split()[0],'presets':list(style.THEMES)}));return 0
    if args.reply:
        intro.reply_task(args.reply,args.text or sys.stdin.read())
        print('{"ok":true}');return 0
    if args.open_wechat and not args.headless:parser.error('--open-wechat 仅配合 --headless')
    rows=workflow.job_items(args.job,args.sources)
    if args.headless or args.prepare:
        m=workflow.headless(rows,args.out or ROOT/'out',args.prepare)
        ok=all(item['ok'] for item in m['results'])
        if ok and args.open_wechat:m['opened']=bool(server.open_mp())
        print(json.dumps(m,ensure_ascii=False));return 0 if ok else 2
    if args.gui and not args.worker:
        exe=Path(sys.executable).with_name('pythonw.exe')
        p=subprocess.Popen([str(exe) if exe.exists() else sys.executable,str(ROOT/'app.py'),'--worker',*sys.argv[1:]],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        print(json.dumps({'started':True,'pid':p.pid,'sources':len(rows)},ensure_ascii=False));return 0
    server.run(rows,args.out,args.serve);return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as ex:
        if sys.stderr:print(json.dumps({'error':str(ex)},ensure_ascii=False),file=sys.stderr)
        else:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(ex)+'\n请运行“检查环境.cmd”。','星笺 · 启动失败',16)
        sys.exit(1)
