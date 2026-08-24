# 推送到远程仓库。运行前请先在 GitHub 创建对应私有仓库：
#   dzming-git/dbox-git-manager
$ErrorActionPreference = 'Stop'
$repo = 'dzming-git/dbox-git-manager'
if (-not (git remote | Select-String -Quiet 'origin')) {
    git remote add origin "https://github.com/$repo"
}
git push -u origin master
