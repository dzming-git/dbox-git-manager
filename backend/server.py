"""Git 仓库管理器插件后端（独立于 dbox 主服务，运行于 extensions_host 进程）。

扫描 dbox 本体仓库与各 extensions/* 插件仓库，汇总 git 状态：
分支、ahead/behind（相对上游）、未跟踪文件数、修改文件数、最近提交。
通过 git 子进程实现，不依赖主服务业务模块。鉴权复用 host.admin_required。
"""
import os
import sys
import json
import subprocess
import logging

from flask import Blueprint, jsonify

logger = logging.getLogger('plugin.git-manager')

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))  # extensions/git-manager/backend -> dbox
_EXT_DIR = os.path.join(_ROOT, 'extensions')


def _git(repo, args):
    try:
        r = subprocess.run(['git', '-C', repo] + args,
                           capture_output=True, text=True, timeout=15)
        return r.returncode == 0, r.stdout.strip(), r.stderr.strip()
    except Exception as e:
        return False, '', str(e)


def _is_repo(path):
    return os.path.isdir(os.path.join(path, '.git'))


def _repo_status(repo, name):
    info = {'name': name, 'path': repo, 'is_repo': _is_repo(repo),
            'branch': None, 'ahead': 0, 'behind': 0, 'tracking': None,
            'modified': 0, 'untracked': 0, 'staged': 0,
            'last_commit': None, 'last_author': None, 'last_date': None,
            'dirty': False, 'error': None}

    if not info['is_repo']:
        return info

    ok, out, err = _git(repo, ['rev-parse', '--abbrev-ref', 'HEAD'])
    if ok:
        info['branch'] = out or None

    ok, out, err = _git(repo, ['status', '-sb', '--porcelain'])
    if ok:
        lines = out.splitlines()
        for ln in lines:
            if ln.startswith('##'):
                # ## branch...origin/branch [ahead 1, behind 2]
                m = ln
                if '[' in m:
                    meta = m[m.index('['):]
                    a = meta.find('ahead')
                    if a >= 0:
                        info['ahead'] = int(meta[a:].split(']')[0].split()[1])
                    b = meta.find('behind')
                    if b >= 0:
                        info['behind'] = int(meta[b:].split(']')[0].split()[1])
                    tr = meta[meta.index('.')+1:meta.index(' ')] if '.' in meta[:meta.index('[')] else None
                    info['tracking'] = tr
                continue
            if ln.startswith('??'):
                info['untracked'] += 1
            elif ln[:2] in (' M', 'M ', 'MM', 'AM', ' A', ' A', ' D', 'D ', ' R', ' C'):
                info['modified'] += 1
            if ln[:1] in ('M', 'A', 'D', 'R', 'C') or ln[1:2] in ('M', 'D'):
                info['staged'] += 1
        info['dirty'] = info['modified'] + info['untracked'] > 0

    ok, out, err = _git(repo, ['log', '-1', '--format=%h|%an|%cd'])
    if ok and out:
        parts = out.split('|')
        info['last_commit'] = parts[0] if len(parts) > 0 else None
        info['last_author'] = parts[1] if len(parts) > 1 else None
        info['last_date'] = parts[2] if len(parts) > 2 else None

    if err and not ok:
        info['error'] = err
    return info


def _collect():
    repos = []
    # 本体
    repos.append(_repo_status(_ROOT, 'dbox (本体)'))
    # 各扩展
    if os.path.isdir(_EXT_DIR):
        for name in sorted(os.listdir(_EXT_DIR)):
            p = os.path.join(_EXT_DIR, name)
            if os.path.isdir(p):
                repos.append(_repo_status(p, 'ext:' + name))
    return repos


def create_blueprint(host):
    bp = Blueprint('git_manager', __name__)

    @bp.route('/repos', methods=['GET'])
    @host.admin_required
    def repos():
        return jsonify({'success': True, 'repos': _collect()})

    @bp.route('/remotes', methods=['GET'])
    @host.admin_required
    def remotes():
        """汇总各仓库已配置的远程。"""
        out = []
        for r in _collect():
            if not r['is_repo']:
                continue
            ok, o, _ = _git(r['path'], ['remote', '-v'])
            remotes = {}
            if ok:
                for ln in o.splitlines():
                    parts = ln.split()
                    if len(parts) >= 3:
                        remotes.setdefault(parts[0], {})[parts[2]] = parts[1]
            out.append({'name': r['name'], 'remotes': remotes})
        return jsonify({'success': True, 'remotes': out})

    return bp
