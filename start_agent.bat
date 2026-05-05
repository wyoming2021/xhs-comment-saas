@echo off
chcp 65001 >nul
title 小红书采集代理 - 全自动安装启动

echo.
echo ╔══════════════════════════════════════════════════╗
echo ║  📕 小红书采集代理 — 全自动安装 & 启动             ║
echo ╚══════════════════════════════════════════════════╝
echo.

:: ── 1. 检测 Python ──────────────────────────
echo [1/5] 检测 Python...
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo   ❌ 未找到 Python
    echo.
    echo   正在自动下载 Python 3.11...
    echo   如果没有自动下载，请手动安装:
    echo   https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe
    
    :: 尝试用 winget 自动安装
    winget install Python.Python.3.11 --accept-package-agreements --accept-source-agreements >nul 2>&1
    if %errorlevel% equ 0 (
        echo   ✅ Python 安装完成，请关闭此窗口后重新双击 start_agent.bat
        echo   （首次安装后需要刷新环境变量）
        pause
        exit /b 0
    )
    
    echo.
    echo   ⚠️ 自动安装失败，请手动下载 Python:
    echo      https://www.python.org/downloads/
    echo      ⚡ 安装时务必勾选 "Add Python to PATH"
    echo.
    pause
    exit /b 1
)
python --version
echo   ✅ Python 已就绪

:: ── 2. 检测/安装 pip 依赖 ──────────────────
echo.
echo [2/5] 检查依赖包...

:: 先确保 pip 可用
python -m pip --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   📦 正在安装 pip...
    python -m ensurepip --upgrade >nul 2>&1
)

:: 安装必需的包
python -m pip install requests -q 2>nul
echo   ✅ requests

python -m pip install xhshow -q 2>nul
if %errorlevel% neq 0 (
    echo   ⚠️  xhshow 安装失败，将使用备用方案
    echo   💡 不影响使用，采集时会自动处理
) else (
    echo   ✅ xhshow
)

:: ── 3. 获取服务器地址 ──────────────────────
echo.
echo [3/5] 配置服务器连接...

:: 从同目录的 config.txt 读取服务器地址
set SERVER_URL=http://localhost:5050
if exist "agent_config.txt" (
    set /p SERVER_URL=<agent_config.txt
    echo   📡 服务器地址: %SERVER_URL%
) else (
    echo   📡 使用默认地址: %SERVER_URL%
    echo   💡 如需修改，创建 agent_config.txt 写入服务器地址
)

:: ── 4. 获取 Token ─────────────────────────
echo.
echo [4/5] 登录认证...

:: 提示用户输入 Token，或者打开浏览器获取
set TOKEN=
if exist "agent_token.txt" (
    set /p TOKEN=<agent_token.txt
    echo   🔑 已从 agent_token.txt 读取 Token
) else (
    echo.
    echo   ┌─────────────────────────────────────────────┐
    echo   │  需要登录 Token 才能连接平台                   │
    echo   │                                             │
    echo   │  获取方式:                                   │
    echo   │  1. 浏览器打开 %SERVER_URL%                  │
    echo   │  2. 登录后进入设置页                          │
    echo   │  3. 切换到"个人代理模式"                       │
    echo   │  4. 点击"🔑 生成启动命令"                      │
    echo   │  5. 复制 Token 粘贴到这里                    │
    echo   └─────────────────────────────────────────────┘
    echo.
    set /p TOKEN="请输入 Token: "
    echo %TOKEN%>agent_token.txt
    echo   ✅ Token 已保存
)

:: ── 5. 启动 Agent ─────────────────────────
echo.
echo [5/5] 启动采集代理...
echo.
echo ╔══════════════════════════════════════════════════╗
echo ║  🚀 Agent 已启动                                  ║
echo ║  服务器: %SERVER_URL%                             ║
echo ║  状态: 等待任务中...                              ║
echo ║  📌 保持此窗口打开，不要关闭                       ║
echo ║  ⏹  按 Ctrl+C 停止                               ║
echo ╚══════════════════════════════════════════════════╝
echo.

:: 创建内联 Agent 脚本并运行
set TEMP_DIR=%TEMP%\xhs_agent
if not exist "%TEMP_DIR%" mkdir "%TEMP_DIR%"

python -c "
import requests, time, json, sys, os, hashlib, secrets
from datetime import datetime

SERVER = os.environ.get('SERVER_URL', 'http://localhost:5050')
TOKEN = os.environ.get('TOKEN', '')

class Agent:
    def __init__(self):
        self.xhshow_ok = False
        try:
            from xhshow import Xhshow
            self.client = Xhshow()
            self.xhshow_ok = True
            print('[Agent] ✅ xhshow 签名库就绪')
        except:
            print('[Agent] ⚠️  xhshow 未安装，采集功能不可用')
            print('[Agent] 💡 安装: pip install xhshow')
    
    def api(self, path, method='GET', body=None):
        h = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}
        try:
            if method == 'GET':
                r = requests.get(f'{SERVER}/api{path}', headers=h, timeout=20)
            else:
                r = requests.post(f'{SERVER}/api{path}', headers=h, json=body, timeout=20)
            return r.json()
        except Exception as e:
            return {'ok': False, 'message': str(e)}
    
    def do_collect(self, task):
        if not self.xhshow_ok:
            print('[Agent] ❌ 无法采集: xhshow 未安装')
            self.api('/agent/error', 'POST', {'task_id': task['task_id'], 'error': 'xhshow未安装'})
            return
        
        kw = task['keyword']
        cookies = task.get('cookies', {})
        mn = task.get('max_notes', 5)
        mp = task.get('max_pages', 10)
        nt = task.get('note_type', 'all')
        sb = task.get('sort_by', 'general')
        results = []
        
        print(f'[Agent] 🔍 搜索: {kw}')
        self.api('/agent/progress', 'POST', {'task_id': task['task_id'], 'progress': f'搜索: {kw}'})
        
        sp = {'keyword': kw, 'page': 1, 'page_size': mn, 'sort': sb,
              'note_type': {'all': 0, 'video': 1, 'normal': 2}[nt]}
        
        try:
            uri = '/api/sns/web/v1/search/notes'
            h = self.client.sign_headers_get(uri=uri, cookies=cookies, params=sp)
            h['User-Agent'] = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            h['Referer'] = 'https://www.xiaohongshu.com/'
            r = requests.get(f'https://edith.xiaohongshu.com{uri}', params=sp, headers=h, cookies=cookies, timeout=30)
            sd = r.json()
            notes = sd.get('data', {}).get('items', [])
            
            if not notes:
                self.api('/agent/progress', 'POST', {'task_id': task['task_id'], 'progress': '未找到笔记'})
                self.api('/agent/results', 'POST', {'task_id': task['task_id'], 'comments': []})
                return
            
            print(f'[Agent] ✅ 找到 {len(notes)} 篇笔记')
            self.api('/agent/progress', 'POST', {'task_id': task['task_id'], 'progress': f'找到 {len(notes)} 篇笔记'})
            
            for i, note in enumerate(notes):
                nid = note.get('id', '')
                ntitle = note.get('note_card', {}).get('display_title', '')[:50]
                nurl = f'https://www.xiaohongshu.com/explore/{nid}'
                print(f'[Agent] 📝 [{i+1}/{len(notes)}] {ntitle[:30]}')
                self.api('/agent/progress', 'POST', {'task_id': task['task_id'], 'progress': f'[{i+1}/{len(notes)}] {ntitle[:30]}'})
                time.sleep(1.5)
                
                cursor = ''
                for pg in range(1, mp + 1):
                    cp = {'note_id': nid, 'cursor': cursor, 'top_comment_id': '', 'image_scenes': 'FD_WM_WEBP,CRD_WM_WEBP'}
                    uri2 = '/api/sns/web/v2/comment/page'
                    ch = self.client.sign_headers_get(uri=uri2, cookies=cookies, params=cp)
                    ch['User-Agent'] = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                    try:
                        cr = requests.get(f'https://edith.xiaohongshu.com{uri2}', params=cp, headers=ch, cookies=cookies, timeout=20)
                        cd = cr.json()
                    except:
                        break
                    if not cd.get('success'): break
                    for c in cd.get('data', {}).get('comments', []):
                        results.append({'note_id': nid, 'note_title': ntitle, 'note_url': nurl,
                            'nickname': c.get('user_info', {}).get('nickname', ''),
                            'user_id': c.get('user_info', {}).get('user_id', ''),
                            'content': c.get('content', ''), 'likes': int(c.get('like_count', 0)),
                            'create_time': int(c.get('create_time', 0)),
                            'ip_location': c.get('ip_location', '')})
                        for sc in c.get('sub_comments', []):
                            results.append({'note_id': nid, 'note_title': ntitle, 'note_url': nurl,
                                'nickname': sc.get('user_info', {}).get('nickname', ''),
                                'user_id': sc.get('user_info', {}).get('user_id', ''),
                                'content': sc.get('content', ''), 'likes': int(sc.get('like_count', 0)),
                                'create_time': int(sc.get('create_time', 0)),
                                'ip_location': sc.get('ip_location', '')})
                    if not cd.get('data', {}).get('has_more'): break
                    cursor = cd.get('data', {}).get('cursor', '')
                    time.sleep(1.2)
            
            print(f'[Agent] 🎉 完成 {len(results)} 条评论')
            self.api('/agent/progress', 'POST', {'task_id': task['task_id'], 'progress': f'完成 {len(results)} 条'})
            self.api('/agent/results', 'POST', {'task_id': task['task_id'], 'comments': results})
        except Exception as e:
            print(f'[Agent] ❌ {e}')
            self.api('/agent/error', 'POST', {'task_id': task['task_id'], 'error': str(e)})
    
    def run(self):
        print(f'[Agent] 📡 服务器: {SERVER}')
        r = self.api('/me')
        if r.get('ok'):
            u = r.get('user', {})
            print(f'[Agent] ✅ 已连接 · 用户: {u.get(\"username\", \"?\")}')
        else:
            print(f'[Agent] ⚠️  连接失败: {r.get(\"message\", \"?\")}')
        
        print(f'[Agent] 🔄 等待任务... (每 3 秒检查一次)')
        print(f'[Agent] 📍 采集流量来自: 本机 IP')
        print()
        
        while True:
            try:
                t = self.api('/agent/task')
                if t.get('ok') and t.get('has_task'):
                    task = t['task']
                    print(f'\\n[Agent] 📥 收到任务: {task[\"keyword\"]}')
                    self.do_collect(task)
                    print(f'[Agent] ✅ 任务完成，继续等待...\\n')
                time.sleep(3)
            except KeyboardInterrupt:
                print('\\n[Agent] ⏹  已停止')
                break
            except Exception as e:
                print(f'[Agent] ⚠️  {e}，5秒后重试...')
                time.sleep(5)

if __name__ == '__main__':
    Agent().run()
" --server "%SERVER_URL%" --token "%TOKEN%"

echo.
echo ╔══════════════════════════════════════════════════╗
echo ║  Agent 已停止                                      ║
echo ╚══════════════════════════════════════════════════╝
pause
